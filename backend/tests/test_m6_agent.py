"""M6: the agent loop, its tools' authorization and privacy, failover, offline mode, and the eval."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from google.genai import types

from app.agent import eval as agent_eval
from app.agent import fallback
from app.agent.provider import ModelFailed, StepOutput
from app.agent.runtime import Conversation, run_turn
from app.agent.tools import TOOLS, ToolContext, ToolError, call
from app.api import routes_agent
from app.data.adapter import MockArc
from app.data.generator import build_world
from app.domain.events import Event, EventType
from app.domain.models import ActionStatus, AutonomyTier
from app.engine.policy import default_policy
from app.security import PERSONAS
from app.sessions import Session
from app.sim.handlers import ingest
from app.sim.world import World
from tests.conftest import auth


def world_with_story() -> World:
    w = build_world()
    for sid in ("book-brakes", "water-pump"):
        step = next(s for s in w.script if s.id == sid)
        ingest(
            w,
            Event(type=EventType(step.type), store_id="downtown", t=step.at, payload=w.script_payloads[sid]),
        )
    return w


def ctx_for(w: World, persona: str) -> ToolContext:
    return ToolContext(
        world=w, persona=PERSONAS[persona], session=Session(id="s_test", world=w, arc=MockArc(w))
    )


async def run(ctx: ToolContext, name: str, args: dict[str, Any]) -> Any:
    return await call(ctx, name, args)


# --- tools: authorization, privacy, nothing executes ---------------------------------------------


@pytest.mark.anyio
async def test_tools_answer_with_real_data_and_no_customer_identity() -> None:
    w = world_with_story()
    ctx = ctx_for(w, "sm-downtown")
    risks = await run(ctx, "list_at_risk_ros", {})
    assert any(r["ro"] == "4485" for r in risks.data["at_risk"])
    detail = await run(ctx, "explain_ro", {"ro_number": "RO 4460"})
    sources = await run(ctx, "find_sources", {"ro_number": "4485"})
    assert detail.data["on_the_lift"] and sources.data["options"]
    blob = json.dumps([risks.data, detail.data, sources.data])
    staff = {n for p in PERSONAS.values() for n in p.name.split()} | {
        n for t in w.technicians.values() for n in t.name.split()
    }
    for c in w.customers.values():
        if c.first_name not in staff:
            assert not re.search(rf"\b{re.escape(c.first_name)}\b", blob), c.first_name
    for contact in w.contacts.values():
        assert contact.phone not in blob and (not contact.last_name or contact.last_name not in blob)


@pytest.mark.anyio
async def test_who_can_use_which_tool() -> None:
    w = world_with_story()
    with pytest.raises(ToolError, match="can't use propose_plan"):
        await run(ctx_for(w, "tech-ravi"), "propose_plan", {})
    with pytest.raises(ToolError, match="can't use propose_plan"):
        await run(ctx_for(w, "pm-northgate"), "propose_plan", {})
    with pytest.raises(ToolError, match="own staff"):
        await run(ctx_for(w, "pm-northgate"), "propose_sourcing", {"ro_number": "4485"})
    with pytest.raises(ToolError, match="invalid arguments"):  # partner stores aren't even nameable
        await run(ctx_for(w, "sm-downtown"), "get_kpis", {"store_id": "roundrock"})
    with pytest.raises(ToolError, match="invalid arguments"):
        await run(ctx_for(w, "sm-downtown"), "get_kpis", {"store_id": "STORE-001"})
    with pytest.raises(ToolError, match="isn't one of your jobs"):
        await run(
            ctx_for(w, "tech-ravi"),
            "report_issue",
            {"ro_number": "4460", "description": "leaking water pump"},
        )


@pytest.mark.anyio
async def test_prepared_actions_never_run_by_themselves() -> None:
    w = world_with_story()
    w.policies["downtown"] = default_policy("downtown", AutonomyTier.AUTO)
    ctx = ctx_for(w, "sm-downtown")
    for a in [
        a for a in w.actions.values() if a.ro_number == "4460" and a.status == ActionStatus.PENDING_APPROVAL
    ]:
        a.status = ActionStatus.REJECTED  # clear the autopilot's own draft so the chat makes a fresh one
    result = await run(ctx, "propose_sourcing", {"ro_number": "4460"})
    action = result.cards[0].action
    assert action.status == ActionStatus.PENDING_APPROVAL and "Prepared in chat" in (
        action.policy.reason or ""
    )
    assert not [x for x in w.transfers.values() if x.ro_number == "4460" and x.status.value != "cancelled"]
    line_count = len(w.ro_by_number("4460").lines)  # type: ignore[union-attr]
    issue = await run(ctx, "report_issue", {"ro_number": "4460", "description": "thermostat stuck open"})
    assert issue.cards[0].kind == "confirm_line" and len(w.ro_by_number("4460").lines) == line_count  # type: ignore[union-attr]
    text = await run(ctx, "draft_customer_message", {"ro_number": "4485", "intent": "delay"})
    assert "language" in text.data and "body" not in json.dumps(text.data)


@pytest.mark.anyio
async def test_navigation_is_an_allowlist() -> None:
    w = world_with_story()
    out = await run(ctx_for(w, "sm-downtown"), "navigate", {"view": "repair_order", "ro_number": "4485"})
    assert out.cards[0].to.startswith("/app/control-tower?ro=")
    with pytest.raises(ToolError, match="invalid arguments"):
        await run(ctx_for(w, "sm-downtown"), "navigate", {"view": "javascript:alert(1)"})


def test_tool_schemas_are_plain_json_schema() -> None:
    for tool in TOOLS.values():
        text = json.dumps(tool.schema())
        assert "anyOf" not in text and "$ref" not in text and "title" not in text


# --- the loop: streaming, failover, offline ------------------------------------------------------


class Scripted:
    """A fake provider: each step yields text deltas and/or tool calls; some models just fail."""

    def __init__(
        self, steps: list[list[str | tuple[str, dict[str, Any]]]], broken: set[str] | None = None
    ) -> None:
        self.steps, self.broken, self.calls = steps, broken or set(), 0

    def available(self) -> list[str]:
        return ["model-a", "model-b"]

    async def step(
        self, model: str, system: str, contents: list[types.Content], tools: list[dict[str, Any]]
    ) -> AsyncIterator[str | StepOutput]:
        if model in self.broken:
            raise ModelFailed(model, "is busy right now")
        plan = self.steps[min(self.calls, len(self.steps) - 1)]
        self.calls += 1
        parts: list[types.Part] = []
        calls = []
        for item in plan:
            if isinstance(item, str):
                parts.append(types.Part.from_text(text=item))
                yield item
            else:
                parts.append(types.Part.from_function_call(name=item[0], args=item[1]))
                calls.append(item)
        yield StepOutput(model=model, parts=parts, calls=calls, text="")


async def collect(gen: AsyncIterator[Any]) -> list[Any]:
    return [e async for e in gen]


@pytest.mark.anyio
async def test_a_turn_runs_tools_then_streams_the_answer() -> None:
    w = world_with_story()
    provider = Scripted([[("list_at_risk_ros", {})], ["RO 4485 ", "is at risk."]])
    events = await collect(
        run_turn(ctx_for(w, "sm-downtown"), Conversation(), provider, "What's at risk?", None, "t1")
    )
    kinds = [e.type for e in events]
    assert kinds[:2] == ["tool_start", "tool_end"] and kinds[-1] == "done"
    assert "".join(e.delta for e in events if e.type == "text") == "RO 4485 is at risk."
    assert events[-1].model == "model-a" and not events[-1].offline


@pytest.mark.anyio
async def test_a_busy_model_fails_over_and_bad_arguments_go_back_to_the_model() -> None:
    w = world_with_story()
    provider = Scripted([[("explain_ro", {"ro_number": "9999"})], ["Couldn't find it."]], broken={"model-a"})
    convo = Conversation()
    events = await collect(run_turn(ctx_for(w, "sm-downtown"), convo, provider, "RO 9999?", None, "t2"))
    done = events[-1]
    assert done.model == "model-b" and "model-a is busy" in done.notice
    trace = next(e.trace for e in events if e.type == "tool_end")
    assert not trace.ok and "no RO 9999" in trace.summary
    assert convo.turns[-1].tools[0].name == "explain_ro"


@pytest.mark.anyio
async def test_when_every_model_fails_the_offline_engine_answers() -> None:
    w = world_with_story()
    provider = Scripted([[]], broken={"model-a", "model-b"})
    events = await collect(
        run_turn(ctx_for(w, "sm-downtown"), Conversation(), provider, "¿Qué está en riesgo hoy?", None, "t3")
    )
    done = events[-1]
    text = "".join(e.delta for e in events if e.type == "text")
    assert done.offline and done.model is None and "riesgo" in text and "4485" in text


@pytest.mark.anyio
async def test_too_many_questions_switch_to_offline() -> None:
    w = world_with_story()
    convo = Conversation()
    for _ in range(20):
        convo.allow()
    events = await collect(
        run_turn(ctx_for(w, "sm-downtown"), convo, Scripted([["hi"]]), "How are we doing?", None, "t4")
    )
    assert events[-1].offline and "quota" in events[-1].notice


def test_offline_parser_reads_english_spanish_and_hindi() -> None:
    assert fallback.detect_lang("आज क्या जोखिम में है?") == "hi"
    assert fallback.detect_lang("¿Qué pasa con la 4460?") == "es"
    rows = agent_eval.offline(agent_eval.load())
    accuracy = sum(r["args_ok"] for r in rows) / len(rows)
    assert accuracy >= 0.95, [r for r in rows if not r["args_ok"]]


# --- the API -------------------------------------------------------------------------------------


def test_turn_endpoint_streams_ndjson(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(routes_agent, "provider", lambda: Scripted([[("get_kpis", {})], ["All good."]]))
    h = auth(client.post("/api/sessions", json={"persona_id": "sm-downtown"}).json()["token"])
    res = client.post(
        "/api/agent/turn", headers=h, json={"text": "How are we doing?", "view": "control_tower"}
    )
    assert res.status_code == 200 and res.headers["content-type"].startswith("application/x-ndjson")
    events = [json.loads(line) for line in res.text.splitlines()]
    assert events[-1]["type"] == "done" and any(e["type"] == "tool_end" for e in events)
    turns = client.get("/api/agent/turns", headers=h).json()
    assert turns[-1]["reply"] == "All good." and turns[-1]["tools"][0]["name"] == "get_kpis"
    brief = client.get("/api/agent/briefing", headers=h).json()
    assert brief["kind"] == "morning" and brief["items"]
    elena = auth(
        client.post("/api/sessions/persona", headers=h, json={"persona_id": "cust-elena"}).json()["token"]
    )
    assert client.post("/api/agent/turn", headers=elena, json={"text": "hi"}).status_code == 403
    assert client.delete("/api/agent/turns", headers=h).status_code == 204
    assert client.get("/api/agent/turns", headers=h).json() == []


def test_end_of_day_briefing_counts_the_day(client: TestClient) -> None:
    h = auth(client.post("/api/sessions", json={"persona_id": "sm-downtown"}).json()["token"])
    client.post("/api/sim/clock", headers=h, json={"action": "jump", "to": 17 * 60})
    brief = client.get("/api/agent/briefing?kind=end_of_day", headers=h).json()
    assert "jobs done" in brief["headline"] and len(brief["items"]) >= 3


def test_status_reports_models_and_suggestions(client: TestClient) -> None:
    h = auth(client.post("/api/sessions", json={"persona_id": "adv-downtown"}).json()["token"])
    s = client.get("/api/agent/status", headers=h).json()
    assert s["turns_left"] == 20 and s["suggestions"]


@pytest.mark.anyio
async def test_delay_texts_are_honest() -> None:
    w = world_with_story()
    ctx = ctx_for(w, "sm-downtown")
    with pytest.raises(ToolError, match="before its 4:00 PM promise"):
        await run(ctx, "draft_customer_message", {"ro_number": "4460", "intent": "delay"})
    with pytest.raises(ToolError, match="no RO 4999"):
        await run(ctx, "draft_customer_message", {"ro_number": "4999", "intent": "delay"})
    late = await run(ctx, "draft_customer_message", {"ro_number": "4485", "intent": "delay"})
    preview = late.cards[0].action.preview
    assert late.data["says_ready_by"] == "4:15 PM" and "4:15 p. m." in preview and ".." not in preview
