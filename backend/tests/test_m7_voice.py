"""M7: voice. The spoken-confirm grammar and gate, the button-path executor (both directions of every
permission), the Gemini Live relay against a scripted fake session, the socket's auth, and the
browser-speech fallback through the chat agent."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from functools import partial
from typing import Any

import pytest
from fastapi.testclient import TestClient
from google.genai import errors, types
from starlette.websockets import WebSocketDisconnect

from app.agent import voice
from app.agent.confirm import ARM_TTL_S, NO_ANSWER, NO_READ_BACK, Armed, Utterance, arm_from, check, classify
from app.agent.provider import StepOutput
from app.agent.runtime import Conversation, run_turn
from app.agent.tools import ToolContext, call
from app.agent.voice import VoiceRelay, VoiceUnavailable, live_config
from app.api import routes_voice
from app.api.deps import SessionContext
from app.api.spoken import execute
from app.data.adapter import MockArc
from app.data.generator import build_world
from app.domain.agent import ArmedNotice, Decided, Heard, PlanCard, TurnDone, VoiceReady
from app.domain.base import ApiModel
from app.domain.models import ActionStatus
from app.security import PERSONAS, issue_token, verify_token
from app.sessions import Session
from tests.test_m6_agent import world_with_story

# --- the grammar -------------------------------------------------------------------------------

CASES = [
    ("Yes, confirm.", "confirm"),
    ("Confirm the transfer", "confirm"),
    ("go ahead", "confirm"),
    ("No, wait.", "cancel"),
    ("Cancel it", "cancel"),
    ("Sí, confirmo.", "confirm"),
    ("Si", "confirm"),
    ("De acuerdo", "confirm"),
    ("No, cancela.", "cancel"),
    ("हां, कंफर्म करो।", "confirm"),
    ("हाँ, कन्फर्म करो।", "confirm"),
    ("ठीक है, भेज दो", "confirm"),
    ("नहीं, रद्द करो।", "cancel"),
    ("मत करो", "cancel"),
    # not answers: ambiguous, a question, too long, a bare acknowledgement, a Spanish "if"
    ("No problem, go ahead", None),
    ("Confirm. Don't text the customer", None),
    ("What's at risk today?", None),
    ("okay", None),
    ("si quieres, luego", None),
    ("Prepare the transfer for RO 4471 from Northgate today please, yes confirm.", None),
    ("", None),
    # a confirm word inside a question or a change of plan is not a yes
    ("Is it approved yet?", None),
    ("Did you confirm it?", None),
    ("Send it to Westside instead", None),
    ("Do it after lunch", None),
    ("Can you send it later?", None),
    ("yes 4485", None),
    ("and confirm it", None),
    # ... while filler and the item's name are fine
    ("Okay, send the transfer please", "confirm"),
    ("Yes PartsPilot, go ahead", "confirm"),
    ("Sí, confírmalo por favor", "confirm"),
    ("हाँ जी, कर दीजिए", "confirm"),
]


@pytest.mark.parametrize(("said", "expected"), CASES)
def test_spoken_answers_in_three_languages(said: str, expected: str | None) -> None:
    assert classify(said) == expected


def _armed(at: float | None = None, read_back: bool = True) -> Armed:
    card = PlanCard(plan_id="p", store_id="downtown", headline="Re-plan", changes=1)
    armed = Armed("plan", "p", "Re-plan", "downtown", card, at or time.monotonic(), armed_in=1)
    if read_back:
        armed.spoken(reply=2, utterance=1)  # PartsPilot read it back in reply 2, after utterance 1
    return armed


def _said(text: str, seq: int = 2, spoken: bool = True, ago: float = 0.5) -> Utterance:
    return Utterance(seq, text, spoken, time.monotonic() - ago)


def test_gate_rules() -> None:
    now = time.monotonic()
    ok = check(_armed(), _said("yes confirm"), "confirm", 3, now)
    assert ok.answer == "confirm"
    assert check(None, _said("yes confirm"), "confirm", 3, now).error  # nothing waiting
    stale = _armed(at=now - ARM_TTL_S - 1)
    assert "few minutes" in (check(stale, _said("yes confirm"), "confirm", 3, now).error or "")
    # 1: never read back, or relayed in the very reply that read it back
    assert check(_armed(read_back=False), _said("yes"), "confirm", 3, now).error == NO_READ_BACK
    assert check(_armed(), _said("yes"), "confirm", 2, now).error == NO_READ_BACK
    # 2: the yes came before the read-back (one breath), or no new utterance at all
    assert check(_armed(), _said("yes", seq=1), "confirm", 3, now).error == NO_ANSWER
    assert check(_armed(), None, "confirm", 3, now).error == NO_ANSWER
    # 3: the reply that relays it began before the person said it
    assert check(_armed(), _said("yes", ago=-1), "confirm", 3, now).error == NO_ANSWER
    # 4: typed, unclear, or a no from either side
    assert "Typed" in (check(_armed(), _said("yes", spoken=False), "confirm", 3, now).error or "")
    assert check(_armed(), _said("what's at risk?"), "confirm", 3, now).error
    assert check(_armed(), _said("no, cancel"), "confirm", 3, now).answer == "cancel"
    assert check(_armed(), _said("yes confirm"), "cancel", 3, now).answer == "cancel"
    # live sessions: the mic must have carried speech after the read-back began
    read_back = _armed()
    assert read_back.read_back_at is not None
    before, after = read_back.read_back_at - 0.1, read_back.read_back_at + 0.1
    assert check(read_back, _said("yes", ago=-0.2), "confirm", 3, now + 1, before).error == NO_ANSWER
    assert check(read_back, _said("yes", ago=-0.2), "confirm", 3, now + 1, after).answer == "confirm"


# --- the executor: the button's own checks ------------------------------------------------------


def seat(persona: str, w: Any = None) -> tuple[SessionContext, ToolContext]:
    w = w or world_with_story()
    session = Session(id="s_voice", world=w, arc=MockArc(w))
    p = PERSONAS[persona]
    token, _ = issue_token(session.id, p, 60)
    return (
        SessionContext(session=session, claims=verify_token(token), persona=p),
        ToolContext(world=w, persona=p, session=session),
    )


async def prepared_transfer(tctx: ToolContext) -> Armed:
    result = await call(tctx, "propose_sourcing", {"ro_number": "4485"})
    armed = arm_from(result.cards, 1)
    assert armed is not None and armed.kind == "action"
    return armed


@pytest.mark.anyio
async def test_voice_confirm_runs_the_button_path_and_is_audited_as_voice() -> None:
    sctx, tctx = seat("sm-downtown")
    armed = await prepared_transfer(tctx)
    ok, message = await execute(sctx, armed)
    action = sctx.session.world.actions[armed.ref]
    assert ok and action.status in (ActionStatus.EXECUTED, ActionStatus.APPROVED), message
    assert message.startswith("Request sent.")
    assert action.decided_by == "Alex Rivera (by voice)"
    assert any(
        e.actor == "Alex Rivera (by voice)" and e.kind == "action.approved" for e in sctx.session.world.audit
    )
    again, why = await execute(sctx, armed)  # a second "confirm" can't run it twice
    assert not again and "already" in why


@pytest.mark.anyio
async def test_voice_confirm_respects_roles_both_ways() -> None:
    w = world_with_story()
    _, manager = seat("sm-downtown", w)
    armed = await prepared_transfer(manager)
    # A technician's "confirm" can't approve a transfer, even if one were armed in their seat.
    tech, _ = seat("tech-ravi", w)
    ok, why = await execute(tech, armed)
    assert not ok and "can't decide" in why
    assert w.actions[armed.ref].status == ActionStatus.PENDING_APPROVAL
    # Another store's parts manager can't either.
    other, _ = seat("pm-northgate", w)
    ok, why = await execute(other, armed)
    assert not ok and w.actions[armed.ref].status == ActionStatus.PENDING_APPROVAL
    # The advisor at the store can.
    adv, _ = seat("adv-downtown", w)
    ok, _why = await execute(adv, armed)
    assert ok and w.actions[armed.ref].decided_by == "Sam Patel (by voice)"


@pytest.mark.anyio
async def test_voice_plan_and_new_work() -> None:
    sctx, tctx = seat("sm-downtown")
    plan = await call(tctx, "propose_plan", {})
    armed = arm_from(plan.cards, 1)
    assert armed is not None and armed.kind == "plan"
    ok, msg = await execute(sctx, armed)
    assert ok and sctx.session.world.plans[armed.ref].status == "applied", msg
    # A technician adds a finding on their own job by voice; the line lands like the card's button.
    tech, ttech = seat("tech-ravi", build_world())
    found = await call(ttech, "report_issue", {"ro_number": "4453", "description": "cabin filter is clogged"})
    line = arm_from(found.cards, 1)
    assert line is not None and line.kind == "line"
    ok, msg = await execute(tech, line)
    ro = ttech.world.ro_by_number("4453")
    assert ok and ro is not None and any(ln.op_code == "CAB-FLT" for ln in ro.lines), msg
    again, why = await execute(tech, line)  # e.g. the card's button was clicked too
    assert not again and "already has" in why
    assert sum(ln.op_code == "CAB-FLT" for ln in ro.lines) == 1


# --- the relay, against a scripted Live session --------------------------------------------------


class FakeLive:
    """Stands in for google.genai's AsyncSession: the test pushes server messages, the relay's
    sends are recorded."""

    def __init__(self) -> None:
        self.inbox: asyncio.Queue[types.LiveServerMessage | None] = asyncio.Queue()
        self.realtime: list[dict[str, Any]] = []
        self.responses: list[list[types.FunctionResponse]] = []

    async def push(self, *messages: types.LiveServerMessage) -> None:
        for m in messages:
            await self.inbox.put(m)

    async def send_realtime_input(self, **kwargs: Any) -> None:
        self.realtime.append(kwargs)

    async def send_tool_response(self, *, function_responses: Any) -> None:
        self.responses.append(list(function_responses))

    async def send_context_update(self, **_kwargs: Any) -> None:
        return None

    async def receive(self) -> AsyncIterator[types.LiveServerMessage]:
        while True:
            m = await self.inbox.get()
            if m is None:
                raise errors.APIError(1000, {"error": {"message": "closed"}})
            yield m
            if m.server_content is not None and m.server_content.turn_complete:
                return


def heard(text: str) -> types.LiveServerMessage:
    return types.LiveServerMessage(
        server_content=types.LiveServerContent(input_transcription=types.Transcription(text=text))
    )


def tool(cid: str, name: str, args: dict[str, Any]) -> types.LiveServerMessage:
    return types.LiveServerMessage(
        tool_call=types.LiveServerToolCall(function_calls=[types.FunctionCall(id=cid, name=name, args=args)])
    )


def says(text: str) -> types.LiveServerMessage:
    part = types.Part(inline_data=types.Blob(data=b"\x01\x00" * 240, mime_type="audio/pcm;rate=24000"))
    return types.LiveServerMessage(
        server_content=types.LiveServerContent(
            model_turn=types.Content(role="model", parts=[part]),
            output_transcription=types.Transcription(text=text),
        )
    )


DONE = types.LiveServerMessage(server_content=types.LiveServerContent(turn_complete=True))


class Out:
    """Collects what the relay sends to the browser."""

    def __init__(self) -> None:
        self.events: list[ApiModel] = []
        self.audio_bytes = 0

    async def json(self, event: ApiModel) -> None:
        self.events.append(event)

    async def audio(self, data: bytes) -> None:
        self.audio_bytes += len(data)

    def of(self, kind: type[ApiModel]) -> list[Any]:
        return [e for e in self.events if isinstance(e, kind)]


async def until(pred: Callable[[], bool], timeout: float = 5.0) -> None:
    deadline = time.monotonic() + timeout
    while not pred():
        if time.monotonic() > deadline:
            raise AssertionError("timed out waiting")
        await asyncio.sleep(0.01)


def relay_for(
    persona: str, fakes: list[FakeLive], calls: list[types.LiveConnectConfig]
) -> tuple[VoiceRelay, Out]:
    sctx, tctx = seat(persona)
    out = Out()

    @asynccontextmanager
    async def connect(_model: str, cfg: types.LiveConnectConfig) -> AsyncIterator[FakeLive]:
        calls.append(cfg)
        yield fakes[len(calls) - 1]

    relay = VoiceRelay(
        ctx=tctx,
        convo=Conversation(),
        out=out,
        connect=connect,
        model="gemini-3.8-live",
        execute=partial(execute, sctx),
    )
    return relay, out


async def _forever(stop: asyncio.Event) -> AsyncIterator[bytes | str]:
    await stop.wait()
    return
    yield b""  # pragma: no cover


@pytest.mark.anyio
async def test_relay_read_back_then_spoken_confirm() -> None:
    fake, calls = FakeLive(), list[types.LiveConnectConfig]()
    relay, out = relay_for("sm-downtown", [fake], calls)
    stop = asyncio.Event()
    task = asyncio.create_task(relay.run(_forever(stop)))
    await until(lambda: bool(out.of(VoiceReady)))

    await fake.push(heard("Get the brake pads for RO 4485 from the best source."))
    await fake.push(tool("c1", "propose_sourcing", {"ro_number": "4485"}))
    await until(lambda: len(fake.responses) == 1)
    (resp,) = fake.responses[0]
    assert resp.id == "c1" and "confirm_by_voice" in (resp.response or {})
    armed = out.of(ArmedNotice)[0]
    await fake.push(says("Northgate can send one set, ready 10:05. Confirm or cancel?"), DONE)
    await until(lambda: len(out.of(TurnDone)) == 1)

    talks(relay)
    await fake.push(heard("Yes, confirm."), tool("c2", "confirm_by_voice", {"decision": "confirm"}))
    await until(lambda: len(fake.responses) == 2)
    assert "result" in (fake.responses[1][0].response or {})
    decided = out.of(Decided)[0]
    assert decided.outcome == "done" and decided.ref == armed.ref
    action = relay.ctx.world.actions[armed.ref]
    assert action.decided_by == "Alex Rivera (by voice)"
    await fake.push(says("Sent."), DONE)
    await until(lambda: len(out.of(TurnDone)) == 2)

    stop.set()
    assert await task == "bye"
    turns = relay.convo.turns
    assert [t.via for t in turns] == ["voice", "voice"] and turns[1].user == "Yes, confirm."
    assert [t.name for t in turns[1].tools] == ["confirm_by_voice"]
    assert out.audio_bytes > 0


@pytest.mark.anyio
async def test_relay_refuses_a_confirm_in_the_same_breath_and_unclear_answers() -> None:
    fake, calls = FakeLive(), list[types.LiveConnectConfig]()
    relay, out = relay_for("sm-downtown", [fake], calls)
    stop = asyncio.Event()
    task = asyncio.create_task(relay.run(_forever(stop)))
    await until(lambda: bool(out.of(VoiceReady)))
    await fake.push(heard("Request the pads for RO 4485 and approve it, yes confirm."))
    await fake.push(tool("c1", "propose_sourcing", {"ro_number": "4485"}))
    await until(lambda: len(fake.responses) == 1)
    await fake.push(tool("c2", "confirm_by_voice", {"decision": "confirm"}))
    await until(lambda: len(fake.responses) == 2)
    assert "Read it back first" in fake.responses[1][0].response["error"]  # type: ignore[index]
    armed = out.of(ArmedNotice)[0]
    assert relay.ctx.world.actions[armed.ref].status == ActionStatus.PENDING_APPROVAL
    await fake.push(says("Confirm or cancel?"), DONE)
    await until(lambda: len(out.of(TurnDone)) == 1)
    # Next turn: the model "hears" a yes, but the words were something else.
    await fake.push(heard("What does it cost?"), tool("c3", "confirm_by_voice", {"decision": "confirm"}))
    await until(lambda: len(fake.responses) == 3)
    assert "error" in (fake.responses[2][0].response or {})
    assert relay.ctx.world.actions[armed.ref].status == ActionStatus.PENDING_APPROVAL
    stop.set()
    await task


async def _running(persona: str = "sm-downtown") -> tuple[VoiceRelay, Out, FakeLive, asyncio.Event, Any]:
    fake = FakeLive()
    relay, out = relay_for(persona, [fake], list[types.LiveConnectConfig]())
    stop = asyncio.Event()
    task = asyncio.create_task(relay.run(_forever(stop)))
    await until(lambda: bool(out.of(VoiceReady)))
    return relay, out, fake, stop, task


def talks(relay: VoiceRelay) -> None:
    """The mic carries the person's voice now (what a loud inbound frame does)."""
    relay._voiced_at = time.monotonic()


def _error(fake: FakeLive, i: int) -> str:
    return str((fake.responses[i][0].response or {}).get("error", ""))


@pytest.mark.anyio
async def test_relay_late_transcripts_cant_turn_one_breath_into_a_confirm() -> None:
    # The tool call lands before the transcript of the sentence that asked for it.
    relay, out, fake, stop, task = await _running()
    await fake.push(tool("c1", "propose_sourcing", {"ro_number": "4485"}))
    await until(lambda: len(fake.responses) == 1)
    await fake.push(heard("Order the pads for RO 4485, yes confirm."))
    await fake.push(tool("c2", "confirm_by_voice", {"decision": "confirm"}))
    await until(lambda: len(fake.responses) == 2)
    armed = out.of(ArmedNotice)[0]
    assert _error(fake, 1) == NO_READ_BACK
    # The read-back starts while the tail of that same sentence is still being transcribed.
    await fake.push(says("Northgate can send one set. Confirm or cancel?"))
    await fake.push(heard(" and confirm it"), tool("c3", "confirm_by_voice", {"decision": "confirm"}))
    await until(lambda: len(fake.responses) == 3)
    assert _error(fake, 2) == NO_READ_BACK  # relayed inside the read-back's own reply
    # A lagging tail, then a reply the model starts by itself: the transcript order alone can't tell
    # this from a fresh "yes", but the mic can: nobody has spoken since the read-back began.
    await fake.push(DONE, heard(" yes confirm"))
    await fake.push(tool("c4", "confirm_by_voice", {"decision": "confirm"}))
    await until(lambda: len(fake.responses) == 4)
    assert _error(fake, 3) == NO_ANSWER
    assert relay.ctx.world.actions[armed.ref].status == ActionStatus.PENDING_APPROVAL
    # A real answer: the reply ends, the person speaks, and the model relays it in its next reply.
    await fake.push(says("Please say confirm or cancel."), DONE)
    await until(lambda: relay.vt is None or not relay._reply_open)
    talks(relay)
    await fake.push(heard("Yes, confirm."), tool("c5", "confirm_by_voice", {"decision": "confirm"}))
    await until(lambda: len(fake.responses) == 5)
    assert relay.ctx.world.actions[armed.ref].status != ActionStatus.PENDING_APPROVAL
    stop.set()
    await task


@pytest.mark.anyio
async def test_relay_typed_yes_doesnt_count_and_tool_errors_dont_stall() -> None:
    relay, out, fake, stop, task = await _running()
    await fake.push(heard("Get the pads for RO 4485."), tool("c1", "propose_sourcing", {"ro_number": "4485"}))
    await until(lambda: len(fake.responses) == 1)
    await fake.push(says("Confirm or cancel?"), DONE)
    await until(lambda: len(out.of(TurnDone)) == 1)
    relay._utterance("yes", spoken=False)  # what the uplink does with typed text
    await fake.push(tool("c2", "confirm_by_voice", {"decision": "confirm"}))
    await until(lambda: len(fake.responses) == 2)
    assert "Typed" in _error(fake, 1)
    armed = out.of(ArmedNotice)[0]
    assert relay.ctx.world.actions[armed.ref].status == ActionStatus.PENDING_APPROVAL

    async def broken(*_a: Any, **_k: Any) -> Any:
        raise RuntimeError("boom")

    relay.execute = broken
    await fake.push(says("Say confirm."), DONE)
    await until(lambda: len(out.of(TurnDone)) == 2)
    talks(relay)
    await fake.push(heard("Yes, confirm."))
    await fake.push(tool("c3", "confirm_by_voice", {"decision": "confirm"}))
    await until(lambda: len(fake.responses) == 3)  # still answered, as an error
    assert "our side" in _error(fake, 2) and relay.vt is not None and relay.vt.tools_pending == 0
    stop.set()
    await task


@pytest.mark.anyio
async def test_relay_scrubs_customer_names_from_what_it_tells_the_model() -> None:
    relay, out, fake, stop, task = await _running()
    await fake.push(heard("Text the customer of RO 4485 about the delay."))
    await fake.push(tool("c1", "draft_customer_message", {"ro_number": "4485", "intent": "delay"}))
    await until(lambda: len(fake.responses) == 1)
    await fake.push(says("The text is ready. Confirm or cancel?"), DONE)
    await until(lambda: len(out.of(TurnDone)) == 1)
    talks(relay)
    await fake.push(heard("Send it."))
    await fake.push(tool("c2", "confirm_by_voice", {"decision": "confirm"}))
    await until(lambda: len(fake.responses) == 2)
    told = json.dumps(fake.responses[1][0].response)
    assert "Text sent" in told and "Marco" not in told
    assert "Marco" not in out.of(Decided)[0].message
    stop.set()
    await task


@pytest.mark.anyio
async def test_relay_survives_a_failed_send_and_resumes() -> None:
    first, second, calls = FakeLive(), FakeLive(), list[types.LiveConnectConfig]()
    relay, out = relay_for("sm-downtown", [first, second], calls)

    async def closing(**_kwargs: Any) -> None:
        raise ConnectionError("socket is closing")

    first.send_realtime_input = closing  # type: ignore[method-assign]
    frames: asyncio.Queue[bytes | None] = asyncio.Queue()

    async def inbound() -> AsyncIterator[bytes | str]:
        while (frame := await frames.get()) is not None:
            yield frame

    task = asyncio.create_task(relay.run(inbound()))
    await until(lambda: bool(out.of(VoiceReady)))
    await first.push(
        types.LiveServerMessage(
            session_resumption_update=types.LiveServerSessionResumptionUpdate(
                new_handle="h-9", resumable=True
            )
        )
    )
    await frames.put(b"\x00\x00" * 800)  # the send fails mid-rotation: dropped, not fatal
    await asyncio.sleep(0.05)
    assert not task.done()
    await first.inbox.put(None)  # then Google closes the connection
    await until(lambda: len(calls) == 2)
    await frames.put(b"\x00\x00" * 800)
    await until(lambda: bool(second.realtime))
    await frames.put(None)
    assert await task == "bye"


@pytest.mark.anyio
async def test_relay_resumes_when_google_rotates_the_connection() -> None:
    first, second, calls = FakeLive(), FakeLive(), list[types.LiveConnectConfig]()
    relay, out = relay_for("sm-downtown", [first, second], calls)
    stop = asyncio.Event()
    task = asyncio.create_task(relay.run(_forever(stop)))
    await until(lambda: bool(out.of(VoiceReady)))
    await first.push(
        types.LiveServerMessage(
            session_resumption_update=types.LiveServerSessionResumptionUpdate(
                new_handle="h-1", resumable=True
            )
        ),
        types.LiveServerMessage(go_away=types.LiveServerGoAway(time_left="10s")),
        DONE,
    )
    await until(lambda: len(calls) == 2)
    assert calls[1].session_resumption is not None and calls[1].session_resumption.handle == "h-1"
    await second.push(heard("What's at risk today?"))
    await until(lambda: bool(out.of(Heard)))
    assert len(out.of(VoiceReady)) == 1  # the browser never noticed
    stop.set()
    await task


@pytest.mark.anyio
async def test_live_failure_falls_back_and_cools_down(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(voice, "_failures", [])
    relay, _out = relay_for("sm-downtown", [], [])

    @asynccontextmanager
    async def refuse(_m: str, _c: types.LiveConnectConfig) -> AsyncIterator[FakeLive]:
        raise errors.APIError(429, {"error": {"message": "Quota exceeded"}})
        yield FakeLive()  # pragma: no cover

    relay.connect = refuse
    for _ in range(2):
        with pytest.raises(VoiceUnavailable, match="out of quota"):
            await relay.run(_forever(asyncio.Event()))
    monkeypatch.setattr(voice, "get_settings", lambda: type("S", (), {"llm_enabled": True})())
    assert not voice.live_available()  # two failures in a minute: skip Live for a while


def test_live_session_declares_only_the_persona_tools_plus_confirm() -> None:
    _, tctx = seat("tech-ravi")
    cfg = live_config(tctx, "tech", None)
    names = {d.name for d in (cfg.tools or [])[0].function_declarations or []}  # type: ignore[union-attr]
    assert "confirm_by_voice" in names and "report_issue" in names
    assert "propose_plan" not in names and "propose_sourcing" not in names
    assert cfg.input_audio_transcription is not None and cfg.session_resumption is not None


# --- the socket -----------------------------------------------------------------------------------


def _token(client: TestClient, persona: str) -> str:
    res = client.post("/api/sessions", json={"persona_id": persona})
    return str(res.json()["token"])


def _closed_code(client: TestClient, protocols: list[str], **kw: Any) -> int:
    with (
        client.websocket_connect("/api/voice/ws", subprotocols=protocols, **kw) as ws,
        pytest.raises(WebSocketDisconnect) as exc,
    ):
        ws.receive_text()
    return exc.value.code


def test_socket_needs_a_staff_session_and_our_origin(client: TestClient) -> None:
    assert _closed_code(client, ["partspilot"]) == 1008
    assert _closed_code(client, ["partspilot", "auth.not-a-token"]) == 1008
    customer = _token(client, "cust-elena")
    assert _closed_code(client, ["partspilot", f"auth.{customer}"]) == 1008
    staff = _token(client, "sm-downtown")
    evil = {"headers": {"origin": "https://evil.example"}}
    assert _closed_code(client, ["partspilot", f"auth.{staff}"], **evil) == 1008


def test_socket_says_when_live_is_unavailable(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(routes_voice, "live_available", lambda: False)
    staff = _token(client, "sm-downtown")
    with client.websocket_connect("/api/voice/ws", subprotocols=["partspilot", f"auth.{staff}"]) as ws:
        event = ws.receive_json()
    assert event["type"] == "voice_closed" and event["reason"] == "unavailable"


def test_socket_relays_audio_and_turns(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    fake = FakeLive()

    async def script(**kwargs: Any) -> None:
        fake.realtime.append(kwargs)
        if kwargs.get("audio_stream_end"):
            await fake.push(heard("What's at risk today?"), tool("c1", "list_at_risk_ros", {}))
        if "audio" not in kwargs and "audio_stream_end" not in kwargs:
            return

    async def answered(*, function_responses: Any) -> None:
        fake.responses.append(list(function_responses))
        await fake.push(says("Two jobs are at risk."), DONE)

    fake.send_realtime_input = script  # type: ignore[method-assign]
    fake.send_tool_response = answered  # type: ignore[method-assign]

    @asynccontextmanager
    async def connect(_m: str, _c: types.LiveConnectConfig) -> AsyncIterator[FakeLive]:
        yield fake

    monkeypatch.setattr(routes_voice, "live_available", lambda: True)
    monkeypatch.setattr(routes_voice, "gemini_connect", connect)
    staff = _token(client, "sm-downtown")
    seen: list[str] = []
    audio = 0
    with client.websocket_connect("/api/voice/ws", subprotocols=["partspilot", f"auth.{staff}"]) as ws:
        assert ws.receive_json()["type"] == "voice_ready"
        ws.send_bytes(b"\x00\x00" * 1600)
        ws.send_text('{"type": "end"}')
        while "done" not in seen:
            msg = ws.receive()
            if msg.get("bytes"):
                audio += len(msg["bytes"])
            elif msg.get("text"):
                seen.append(json.loads(msg["text"])["type"])
        ws.send_text('{"type": "stop"}')
    assert seen[:3] == ["turn_start", "heard", "tool_start"] and "text" in seen
    assert audio > 0 and any("audio" in r for r in fake.realtime)
    turns = client.get("/api/agent/turns", headers={"Authorization": f"Bearer {staff}"}).json()
    assert turns[-1]["via"] == "voice" and turns[-1]["user"] == "What's at risk today?"


# --- the fallback: browser speech → chat agent ----------------------------------------------------


class NoModel:
    """A provider that must not be asked: spoken answers are checked without a model."""

    def available(self) -> list[str]:
        return []

    def step(self, *_a: Any, **_k: Any) -> AsyncIterator[str | StepOutput]:
        raise AssertionError("no model should run")


async def _fallback_turn(
    tctx: ToolContext, sctx: SessionContext, convo: Conversation, said: str
) -> list[Any]:
    return [
        e
        async for e in run_turn(
            tctx,
            convo,
            NoModel(),
            said,
            None,
            f"t-{convo.utt_seq}",
            via="voice",
            execute=partial(execute, sctx),
        )
    ]


def _arm_spoken(convo: Conversation, armed: Armed) -> Armed:
    """As the fallback does after a spoken turn whose reply (read aloud) prepared it."""
    convo.utt_seq += 1
    convo.reply_seq += 1
    armed.armed_in = convo.reply_seq
    armed.spoken(convo.reply_seq, convo.utt_seq)
    convo.armed = armed
    return armed


@pytest.mark.anyio
async def test_fallback_spoken_confirm_runs_without_a_model_and_typed_turns_disarm() -> None:
    sctx, tctx = seat("sm-downtown")
    convo = Conversation()
    armed = _arm_spoken(convo, await prepared_transfer(tctx))
    for said in ("Is it approved yet?", "Send it to Westside instead"):
        await _fallback_turn(tctx, sctx, convo, said)  # questions and changes go to the agent
        assert tctx.world.actions[armed.ref].status == ActionStatus.PENDING_APPROVAL
    events = await _fallback_turn(tctx, sctx, convo, "Sí, confirmo")
    assert tctx.world.actions[armed.ref].decided_by == "Alex Rivera (by voice)"
    done = next(e for e in events if isinstance(e, TurnDone))
    assert done.model is None and not done.offline and "no model" in done.notice
    assert convo.turns[-1].reply.startswith("Listo.") and convo.armed is None

    # Typing moves the conversation on: a later spoken yes can't reach back to an older card.
    sctx2, tctx2 = seat("sm-downtown")
    convo2 = Conversation()
    armed2 = _arm_spoken(convo2, await prepared_transfer(tctx2))
    [e async for e in run_turn(tctx2, convo2, NoModel(), "Draft a delay text for RO 4485", None, "t-x")]
    assert convo2.armed is None
    await _fallback_turn(tctx2, sctx2, convo2, "Send it")
    assert tctx2.world.actions[armed2.ref].status == ActionStatus.PENDING_APPROVAL


@pytest.mark.anyio
async def test_fallback_reply_is_scrubbed_before_it_reaches_history() -> None:
    sctx, tctx = seat("sm-downtown")
    convo = Conversation()
    drafted = await call(tctx, "draft_customer_message", {"ro_number": "4485", "intent": "delay"})
    armed = arm_from(drafted.cards, 0)
    assert armed is not None
    _arm_spoken(convo, armed)
    await _fallback_turn(tctx, sctx, convo, "yes, send it")
    assert "Text sent" in convo.turns[-1].reply and "Marco" not in convo.turns[-1].reply
    assert "Marco" not in json.dumps([c.model_dump() for c in convo.history()])
