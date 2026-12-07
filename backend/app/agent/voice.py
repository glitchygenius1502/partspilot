"""Ask PartsPilot by voice: a relay between the browser and a Gemini Live session.

The browser streams 16 kHz PCM from the mic; the relay forwards it to Gemini Live and streams the
24 kHz spoken reply, both transcripts, tool activity and cards back. The API key never leaves the
server, and tools run here in-process with the signed-in persona's permissions, exactly as in chat
(same tools, same scrubbing). Gemini handles turn-taking and barge-in; a connection that Google
rotates is resumed with its handle so a long conversation survives.

What voice can change is narrow: a prepared item is read back and *armed*, and a later spoken
"confirm" runs it only if the server's own checks pass (`app.agent.confirm`).
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
from array import array
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager, AsyncExitStack, asynccontextmanager
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any, Literal, Protocol
from uuid import uuid4

from google import genai
from google.genai import errors, types

from app.agent.confirm import Armed, Utterance, arm_from, check
from app.agent.runtime import SYSTEM, Conversation, Executor, _run_tool, _Turn
from app.agent.tools import TOOLS, ToolContext, customer_names, scrub
from app.config import get_settings
from app.domain.agent import (
    AgentEvent,
    ArmedNotice,
    Decided,
    Disarmed,
    Heard,
    Interrupted,
    TextDelta,
    ToolFinished,
    ToolStarted,
    ToolTrace,
    TurnDone,
    TurnRecord,
    TurnStart,
    VoiceClosed,
    VoiceReady,
)
from app.domain.base import ApiModel

VOICE_NAME = "Kore"
IN_MIME = "audio/pcm;rate=16000"
CONNECT_S = 8.0
IDLE_S = 90.0  # no speech or typing for this long closes the Live session (the mic can reopen it)
MAX_SESSION_S = 15 * 60.0
MAX_RECONNECTS = 3
MAX_FRAME = 16_000  # bytes: half a second of 16 kHz PCM
AUDIO_RATE = 40_000  # bytes/s allowed in (real time is 32,000), with a two-second burst
MAX_CALLS = 4
VIEW_EVERY_S = 3.0  # context updates to Gemini, at most this often
SPEECH_RMS = 300  # 16-bit PCM loudness that counts as someone talking (about -40 dBFS)
MAX_LIVE = 6  # concurrent Live sessions across all demo sessions: protects the shared quota
COOLDOWN_S = 60.0
SCREENS = {"control_tower", "parts_desk", "impact", "policies", "audit", "repair_order", "tech", "other"}

VOICE_RULES = """
You are talking out loud, through the PartsPilot mic in Tekion ARC.
- Speak one to three short sentences, with no lists or markdown. Lead with what matters most: the RO, what's
  wrong, what's being done about it and by when. If there's more, give the count and offer to go on.
- Say RO numbers as digits ("RO 4471"), times like "10:30", money in rupees like "₹1,200".
- Use the tools for every fact, every time. The shop clock moves fast, so never reuse an earlier answer.
- When a tool prepared a transfer, order, customer text, plan or new work, read it back in one sentence
  (what, from where, when, cost) and ask the person to say "confirm" or "cancel". When they answer, call
  confirm_by_voice with their answer. Never say it's done unless confirm_by_voice says so; if it returns
  an error, say what it says in a few words.
- If you didn't catch an RO number or the audio is unclear, ask them to repeat it. Never guess numbers.
- Speak the person's language: English, Spanish or Hindi (Hinglish is fine)."""

CONFIRM_TOOL: dict[str, Any] = {
    "name": "confirm_by_voice",
    "description": (
        "Pass on the person's spoken answer to the item you just read back. Call it only right after they "
        "say to confirm or cancel it. PartsPilot checks their own words and their permissions before "
        "anything happens; this call does nothing by itself."
    ),
    "parameters_json_schema": {
        "type": "object",
        "properties": {"decision": {"type": "string", "enum": ["confirm", "cancel"]}},
        "required": ["decision"],
    },
}

CloseReason = Literal["bye", "idle", "time", "limit", "replaced", "unavailable", "error"]


class VoiceUnavailable(Exception):
    """Gemini Live couldn't be reached; the browser falls back to its own speech recognition."""


class Outbound(Protocol):
    async def json(self, event: ApiModel) -> None: ...

    async def audio(self, data: bytes) -> None: ...


class LiveSession(Protocol):
    """The parts of `google.genai.live.AsyncSession` the relay uses (a fake one runs the tests)."""

    async def send_realtime_input(self, **kwargs: Any) -> None: ...

    async def send_tool_response(self, *, function_responses: Any) -> None: ...

    async def send_context_update(self, *, system_instruction: Any = None) -> None: ...

    def receive(self) -> AsyncIterator[types.LiveServerMessage]: ...


Connector = Callable[[str, types.LiveConnectConfig], AbstractAsyncContextManager[LiveSession]]

log = logging.getLogger(__name__)
_failures: list[float] = []
_active: set[VoiceRelay] = set()


def live_available() -> bool:
    """Live is configured, not cooling down after failures, and has a free slot."""
    if not get_settings().llm_enabled:
        return False
    now = time.monotonic()
    _failures[:] = [t for t in _failures if now - t < COOLDOWN_S]
    return len(_failures) < 2 and len(_active) < MAX_LIVE


def _failed() -> None:
    _failures.append(time.monotonic())


@lru_cache
def _client() -> genai.Client:
    return genai.Client(
        api_key=get_settings().gemini_api_key.get_secret_value(),
        http_options=types.HttpOptions(api_version="v1beta"),
    )


@asynccontextmanager
async def gemini_connect(model: str, config: types.LiveConnectConfig) -> AsyncIterator[LiveSession]:
    async with _client().aio.live.connect(model=model, config=config) as session:
        yield session  # type: ignore[misc]


def voice_system(ctx: ToolContext, view: str | None) -> str:
    store = ctx.world.stores[ctx.persona.store_id].short_name
    where = f" They're looking at: {view.replace('_', ' ')}." if view else ""
    return f"{SYSTEM}\n{VOICE_RULES}\nYou're talking with the {ctx.persona.title} at {store}.{where}"


def live_config(ctx: ToolContext, view: str | None, handle: str | None) -> types.LiveConnectConfig:
    decls = [
        types.FunctionDeclaration(name=t.name, description=t.description, parameters_json_schema=t.schema())
        for t in TOOLS.values()
        if ctx.persona.role in t.roles
    ]
    decls.append(types.FunctionDeclaration(**CONFIRM_TOOL))
    return types.LiveConnectConfig(
        response_modalities=[types.Modality.AUDIO],
        system_instruction=voice_system(ctx, view),
        tools=[types.Tool(function_declarations=decls)],
        input_audio_transcription=types.AudioTranscriptionConfig(),
        output_audio_transcription=types.AudioTranscriptionConfig(),
        speech_config=types.SpeechConfig(
            voice_config=types.VoiceConfig(
                prebuilt_voice_config=types.PrebuiltVoiceConfig(voice_name=VOICE_NAME)
            )
        ),
        realtime_input_config=types.RealtimeInputConfig(
            automatic_activity_detection=types.AutomaticActivityDetection(
                prefix_padding_ms=200, silence_duration_ms=700
            )
        ),
        context_window_compression=types.ContextWindowCompressionConfig(sliding_window=types.SlidingWindow()),
        session_resumption=types.SessionResumptionConfig(handle=handle),
    )


@dataclass(frozen=True)
class _Reply:
    """The model reply a tool call belongs to, as it stood when the call arrived."""

    seq: int
    started: float
    voiced: float  # when the mic last carried speech before this reply began
    utterance: Utterance | None


def _loud(frame: bytes) -> bool:
    """Is someone talking in this 16-bit PCM frame? (every 4th sample is plenty)"""
    samples = array("h")
    samples.frombytes(frame[: len(frame) - len(frame) % 2])
    picked = samples[::4]
    if not picked:
        return False
    return sum(x * x for x in picked) / len(picked) > SPEECH_RMS * SPEECH_RMS


@dataclass
class _VoiceTurn:
    turn: _Turn
    responded: bool = False  # the model has produced anything (speech, transcript or a tool call)
    output_since_tools: bool = False
    tools_pending: int = 0
    interrupted: bool = False
    first_audio: float | None = None


@dataclass
class _Budget:
    """Token bucket for inbound audio, so a client can't stream faster than speech."""

    tokens: float = 2.0 * AUDIO_RATE
    at: float = field(default_factory=time.monotonic)

    def take(self, n: int) -> bool:
        now = time.monotonic()
        self.tokens = min(2.0 * AUDIO_RATE, self.tokens + (now - self.at) * AUDIO_RATE)
        self.at = now
        if n > self.tokens:
            return False
        self.tokens -= n
        return True


@dataclass(eq=False)
class VoiceRelay:
    ctx: ToolContext
    convo: Conversation
    out: Outbound
    connect: Connector
    model: str
    execute: Executor
    view: str | None = None
    closing: CloseReason | None = None
    live: LiveSession | None = None
    handle: str | None = None
    rotate: bool = False  # Google asked us to move to a new connection (resume with the handle)
    vt: _VoiceTurn | None = None
    started: float = field(default_factory=time.monotonic)
    active_at: float = field(default_factory=time.monotonic)
    budget: _Budget = field(default_factory=_Budget)
    _tool_lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    _cancelled: set[str] = field(default_factory=set)
    _tasks: set[asyncio.Task[None]] = field(default_factory=set)
    _main: asyncio.Task[Any] | None = None
    _seq: int = 0
    # Ordering for spoken confirms (see app.agent.confirm): model replies and utterances, numbered.
    _reply_open: bool = False
    _reply_started: float = 0.0
    _model_since_utterance: bool = True
    _view_at: float = 0.0
    _view_dirty: bool = False
    _voiced_at: float = 0.0  # the mic last carried speech
    _reply_voiced: float = 0.0  # ...as of when the current reply began

    # --- lifecycle -------------------------------------------------------------------------------

    async def run(self, inbound: AsyncIterator[bytes | str]) -> CloseReason:
        """Relay until the browser leaves, the session idles out, or Live gives up."""
        _active.add(self)
        sessions = asyncio.create_task(self._sessions())
        up = asyncio.create_task(self._uplink(inbound))
        dog = asyncio.create_task(self._watchdog())
        self._main = sessions
        try:
            await asyncio.wait({sessions, up, dog}, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in (sessions, up, dog, *self._tasks):
                task.cancel()
            for task in (up, dog, *self._tasks):
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
            _active.discard(self)
            with contextlib.suppress(Exception):
                await self._finish_turn("Voice ended.")
        if sessions.done() and not sessions.cancelled() and (exc := sessions.exception()) is not None:
            raise exc
        return self.closing or "bye"

    def stop(self, reason: CloseReason) -> None:
        self.closing = self.closing or reason
        if self._main is not None:
            self._main.cancel()

    async def _sessions(self) -> None:
        connected = False
        for attempt in range(MAX_RECONNECTS + 1):
            cfg = live_config(self.ctx, self.view, self.handle)
            try:
                async with AsyncExitStack() as stack:
                    async with asyncio.timeout(CONNECT_S):
                        live = await stack.enter_async_context(self.connect(self.model, cfg))
                    self.live, self.rotate = live, False
                    if not connected:
                        connected = True
                        await self.out.json(VoiceReady(model=self.model))
                    await self._downlink(live)
            except Exception as exc:  # any drop: resume with the handle if Google gave us one
                if not connected:
                    _failed()
                    raise VoiceUnavailable(_why(exc)) from exc
                log.info("Live connection dropped (%s); resuming", type(exc).__name__)
            finally:
                self.live = None
            if self.closing:
                return
            if not self.handle or attempt == MAX_RECONNECTS:
                break
        self.closing = "error"

    async def _watchdog(self) -> None:
        while True:
            await asyncio.sleep(1.0)
            now = time.monotonic()
            if now - self.started > MAX_SESSION_S:
                self.closing = self.closing or "time"
                return
            if now - self.active_at > IDLE_S:
                self.closing = self.closing or "idle"
                return

    # --- browser → Gemini -----------------------------------------------------------------------

    async def _send(self, **kwargs: Any) -> None:
        """To Gemini, if connected. A send that fails (the connection is closing or being rotated)
        is dropped: the downlink sees the drop and resumes, and the relay keeps running."""
        live = self.live
        if live is None:
            return
        try:
            await live.send_realtime_input(**kwargs)
        except Exception as exc:
            log.debug("dropped a send to Live: %s", type(exc).__name__)

    async def _uplink(self, inbound: AsyncIterator[bytes | str]) -> None:
        async for frame in inbound:
            if isinstance(frame, bytes):
                if 0 < len(frame) <= MAX_FRAME and self.budget.take(len(frame)):
                    if _loud(frame):
                        self._voiced_at = time.monotonic()
                    await self._send(audio=types.Blob(data=frame, mime_type=IN_MIME))
                continue
            try:
                msg = json.loads(frame) if len(frame) <= 2_000 else {}
            except ValueError:
                continue
            kind = msg.get("type") if isinstance(msg, dict) else None
            if kind == "stop":
                self.closing = self.closing or "bye"
                return
            if kind == "end":  # not activity by itself: speech shows up as a transcript
                await self._send(audio_stream_end=True)
            elif kind == "text" and isinstance(msg.get("text"), str) and msg["text"].strip():
                text = msg["text"].strip()[:500]
                if not await self._new_turn(typed=text):
                    return
                self._utterance(text, spoken=False)
                await self._send(text=text)
            elif kind == "view" and msg.get("view") in SCREENS and msg["view"] != self.view:
                self.view, self._view_dirty = msg["view"], True
                await self._push_view()
        self.closing = self.closing or "bye"

    async def _push_view(self) -> None:
        """Tell Gemini what's on screen, at most every few seconds (it re-reads its preamble)."""
        live = self.live
        if live is None or not self._view_dirty or time.monotonic() - self._view_at < VIEW_EVERY_S:
            return
        self._view_at, self._view_dirty = time.monotonic(), False
        with contextlib.suppress(Exception):
            await live.send_context_update(system_instruction=voice_system(self.ctx, self.view))

    def _utterance(self, text: str, spoken: bool) -> None:
        """The person started saying (or typed) something new."""
        self.convo.utt_seq += 1
        self.convo.last_utterance = Utterance(self.convo.utt_seq, text, spoken, time.monotonic())
        self._model_since_utterance = False

    def _model_output(self, speech: bool) -> None:
        """The model produced something: it opens a new reply if none is open, and the first
        speech after an item was armed is its read-back."""
        if not self._reply_open:
            self.convo.reply_seq += 1
            self._reply_open, self._reply_started = True, time.monotonic()
            self._reply_voiced = self._voiced_at
        self._model_since_utterance = True
        armed = self.convo.armed
        if speech and armed is not None:
            armed.spoken(self.convo.reply_seq, self.convo.utt_seq)

    # --- Gemini → browser -----------------------------------------------------------------------

    async def _downlink(self, live: LiveSession) -> None:
        while True:
            async for msg in live.receive():
                await self._on_message(live, msg)
            if self.closing or (self.rotate and self.vt is None):
                return

    async def _on_message(self, live: LiveSession, msg: types.LiveServerMessage) -> None:
        update = msg.session_resumption_update
        if update is not None and update.resumable and update.new_handle:
            self.handle = update.new_handle
        if msg.go_away is not None:
            self.rotate = True
        if msg.tool_call is not None and msg.tool_call.function_calls:
            vt = self.vt or await self._start(None)
            if vt is None:
                return
            self._model_output(speech=False)
            reply = _Reply(
                self.convo.reply_seq, self._reply_started, self._reply_voiced, self.convo.last_utterance
            )
            vt.responded, vt.output_since_tools = True, False
            vt.tools_pending += 1
            task = asyncio.create_task(self._tools(live, vt, list(msg.tool_call.function_calls), reply))
            self._tasks.add(task)
            task.add_done_callback(self._tasks.discard)
        if msg.tool_call_cancellation is not None:
            self._cancelled.update(msg.tool_call_cancellation.ids or [])
        sc = msg.server_content
        if sc is None:
            return
        if sc.input_transcription is not None and sc.input_transcription.text:
            await self._on_heard(sc.input_transcription.text)
        if sc.model_turn is not None:
            for part in sc.model_turn.parts or []:
                if part.inline_data is not None and part.inline_data.data:
                    vt = self.vt or await self._start(None)
                    if vt is None:
                        return
                    if vt.first_audio is None:
                        vt.first_audio = time.perf_counter()
                    vt.responded = vt.output_since_tools = True
                    self.active_at = time.monotonic()
                    self._model_output(speech=True)
                    await self.out.audio(part.inline_data.data)
        if sc.output_transcription is not None and sc.output_transcription.text:
            vt = self.vt or await self._start(None)
            if vt is None:
                return
            vt.responded = vt.output_since_tools = True
            self._model_output(speech=True)
            vt.turn.record.reply += sc.output_transcription.text
            await self.out.json(TextDelta(delta=sc.output_transcription.text))
        if sc.interrupted or sc.turn_complete:
            self._reply_open = False
        if sc.interrupted and self.vt is not None:
            self.vt.interrupted = True
            await self.out.json(Interrupted())
        if sc.turn_complete and self.vt is not None:
            vt = self.vt
            if vt.tools_pending == 0 and (vt.output_since_tools or vt.interrupted):
                await self._finish_turn("Interrupted." if vt.interrupted else "")

    async def _on_heard(self, text: str) -> None:
        self.active_at = time.monotonic()
        vt = self.vt
        if vt is None or vt.responded:  # the person is starting a new exchange
            vt = await self._new_turn()
            if vt is None:
                return
        if self._model_since_utterance or self.convo.last_utterance is None:
            self._utterance(text, spoken=True)
        else:
            self.convo.last_utterance.text += text
        vt.turn.record.user += text
        await self.out.json(Heard(delta=text))

    # --- turns ----------------------------------------------------------------------------------

    async def _new_turn(self, typed: str = "") -> _VoiceTurn | None:
        if self.vt is not None:
            await self._finish_turn("Interrupted." if self.vt.interrupted else "")
        return await self._start(typed)

    async def _start(self, typed: str | None) -> _VoiceTurn | None:
        """Open a turn (None = the model spoke first). Spoken turns share chat's rate limit."""
        self.active_at = time.monotonic()
        if typed is not None and not self.convo.allow():
            await self.out.json(VoiceClosed(reason="limit", message=close_message("limit")))
            self.stop("limit")
            return None
        self._seq += 1
        turn_id = f"voice-{uuid4().hex[:10]}"
        record = TurnRecord(
            id=turn_id, at=self.ctx.world.clock.t, user=typed or "", reply="", model=self.model, via="voice"
        )
        self.vt = _VoiceTurn(turn=_Turn(record=record, started=time.perf_counter()))
        await self.out.json(TurnStart(turn_id=turn_id, typed=typed or ""))
        await self._push_view()
        return self.vt

    async def _finish_turn(self, notice: str) -> None:
        vt, self.vt = self.vt, None
        if vt is None:
            return
        record = vt.turn.record
        end = vt.first_audio or time.perf_counter()
        record.ms = round((end - vt.turn.started) * 1000)
        record.notice = notice
        if record.user or record.reply or record.tools:
            self.convo.turns.append(record)
        await self.out.json(
            TurnDone(turn_id=record.id, model=self.model, offline=False, ms=record.ms, notice=notice)
        )

    # --- tools ----------------------------------------------------------------------------------

    async def _tools(
        self,
        live: LiveSession,
        vt: _VoiceTurn,
        calls: list[types.FunctionCall],
        reply: _Reply,
    ) -> None:
        """Run one tool-call message in order and answer it. Never leaves the model waiting: a
        failing tool becomes an error result, and the turn can always finish."""
        try:
            async with self._tool_lock:
                responses: list[types.FunctionResponse] = []
                for i, fc in enumerate(calls):
                    if fc.id in self._cancelled:
                        continue
                    name, args = fc.name or "", dict(fc.args or {})
                    try:
                        if i >= MAX_CALLS:
                            payload: dict[str, Any] = {"error": "too many calls at once"}
                        elif name == "confirm_by_voice":
                            payload = await self._confirm(vt, args, reply)
                        else:
                            payload = await self._tool(vt, name, args, reply.seq)
                    except Exception:
                        log.exception("voice tool %s failed", name)
                        payload = {"error": "that didn't work on our side; try again"}
                    responses.append(types.FunctionResponse(id=fc.id, name=name, response=payload))
                live_ids = [r for r in responses if r.id not in self._cancelled]
                if live_ids and self.live is live:
                    with contextlib.suppress(Exception):
                        await live.send_tool_response(function_responses=live_ids)
        finally:
            vt.tools_pending -= 1

    async def _tool(self, vt: _VoiceTurn, name: str, args: dict[str, Any], reply: int) -> dict[str, Any]:
        events: list[AgentEvent] = []
        before = len(vt.turn.record.cards)
        payload = await _run_tool(self.ctx, vt.turn, name, args, self.model, events)
        for event in events:
            await self.out.json(event)
        armed = arm_from(vt.turn.record.cards[before:], reply)
        if armed is not None and "result" in payload:
            self.convo.armed = armed
            payload["confirm_by_voice"] = (
                "available: read it back in one sentence and ask them to say confirm or cancel "
                "(they can also use the card on screen)"
            )
            notice = ArmedNotice(kind=armed.kind, ref=armed.ref, label=armed.label, store_id=armed.store_id)
            await self.out.json(notice)
        return payload

    async def _confirm(self, vt: _VoiceTurn, args: dict[str, Any], reply: _Reply) -> dict[str, Any]:
        relayed = args.get("decision")
        if relayed not in ("confirm", "cancel"):
            return {"error": "decision must be confirm or cancel"}
        armed: Armed | None = self.convo.armed
        utterance = reply.utterance
        record = (self.vt or vt).turn.record
        tid = f"{record.id}-t{len(record.tools) + 1}"
        await self.out.json(ToolStarted(id=tid, name="confirm_by_voice", label="Checking your answer"))
        t0 = time.perf_counter()
        gate = check(armed, utterance, relayed, reply.seq, reply.started, reply.voiced)
        heard = {"decision": relayed, "heard": utterance.text if utterance else ""}
        trace = ToolTrace(id=tid, name="confirm_by_voice", args=heard, model=self.model)
        payload: dict[str, Any]
        if gate.error is not None or armed is None:
            trace.ok, trace.summary = False, gate.error or "nothing armed"
            payload = {"error": trace.summary}
        elif gate.answer == "cancel":
            self.convo.armed = None
            trace.summary = f"cancelled: {armed.label}"
            payload = {"result": {"status": "cancelled; nothing changed. The card stays on screen."}}
            decided = Decided(kind=armed.kind, ref=armed.ref, outcome="cancelled", message=armed.label)
            await self.out.json(decided)
            await self.out.json(Disarmed())
        else:
            self.convo.armed = None
            ok, raw = await self.execute(armed)
            message = str(scrub(raw, customer_names(self.ctx.world)))  # results can name the customer
            trace.ok, trace.summary = ok, message
            payload = {"result": {"status": "done", "what": message}} if ok else {"error": message}
            await self.out.json(
                Decided(kind=armed.kind, ref=armed.ref, outcome="done" if ok else "failed", message=message)
            )
            await self.out.json(Disarmed())
        trace.ms = round((time.perf_counter() - t0) * 1000)
        record.tools.append(trace)
        await self.out.json(ToolFinished(trace=trace))
        return payload


def _why(exc: BaseException) -> str:
    if isinstance(exc, errors.APIError):
        code = exc.code or 0
        if code == 429 or "quota" in str(exc).lower():
            return "Gemini Live is out of quota right now"
        if code in (1008, 403):
            return "Gemini Live refused the session"
        return "Gemini Live is unavailable right now"
    if isinstance(exc, TimeoutError):
        return "Gemini Live didn't answer in time"
    return "Gemini Live couldn't be reached"


def close_message(reason: CloseReason) -> str:
    return {
        "bye": "",
        "idle": "Voice paused after a quiet minute and a half. Tap the mic to talk again.",
        "time": "Voice sessions last 15 minutes. Tap the mic to start a new one.",
        "limit": "That's a lot of questions in a few minutes. Try again shortly.",
        "replaced": "Voice moved to another tab.",
        "unavailable": "Gemini Live isn't available, so PartsPilot is using your browser's speech instead.",
        "error": "The voice connection dropped. Tap the mic to reconnect.",
    }[reason]
