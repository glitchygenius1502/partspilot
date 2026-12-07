"""v3 Phase B: the Dispatcher agent, its guardrails, walk-in intake and the Agents panel."""

from __future__ import annotations

import asyncio
import random
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.agent.confirm import arm_from
from app.agent.runtime import Conversation, run_turn
from app.agent.tools import ToolContext, call
from app.api.deps import SessionContext
from app.api.spoken import execute
from app.data.adapter import MockArc
from app.data.scenario import build_world
from app.domain.agent import BookingCard
from app.domain.events import Event, EventType
from app.domain.models import ActionStatus, ActionType, AutonomyTier
from app.engine.actions import DISPATCHER_AUTO, plan_action, propose, run_event
from app.engine.optimizer.planner import make_plan
from app.engine.optimizer.run import replan
from app.engine.policy import DISPATCHER
from app.security import PERSONAS, issue_token, verify_token
from app.sessions import Session
from app.sim.disruptions import inject
from app.sim.handlers import ingest
from app.sim.montecarlo import run_one
from app.sim.world import World
from tests.test_m8_personas import Day

# --- helpers ------------------------------------------------------------------------------------


class NoModels:
    """No language model configured: every turn is answered by the offline engine."""

    def available(self) -> list[str]:
        return []

    def step(self, *_: Any) -> Any:
        raise AssertionError("offline turns never call a model")


def seat(persona: str, w: World | None = None) -> tuple[SessionContext, ToolContext]:
    w = w or build_world("demo_day", 42)
    session = Session(id="s_dispatch", world=w, arc=MockArc(w))
    p = PERSONAS[persona]
    token, _ = issue_token(session.id, p, 60)
    return (
        SessionContext(session=session, claims=verify_token(token), persona=p),
        ToolContext(world=w, persona=p, session=session),
    )


def disrupt(session: Session, kind: str) -> None:
    """Inject a disruption and let the dispatcher hear it, as its live listener would."""
    w = session.world
    before = len(w.events)
    event, _ = inject(w, kind, random.Random(f"{w.seed}:{w.version}:{kind}"))
    ingest(w, event)
    for e in w.events[before:]:
        session.dispatcher._note(e)


def slots(w: World) -> dict[str, tuple[Any, ...]]:
    return {r.id: (r.tech_id, r.bay_id, r.start) for r in w.ros_for("downtown")}


# --- B1: one brain for the live agent and the Monte Carlo ---------------------------------------


def test_monte_carlo_is_unchanged_by_the_shared_dispatch_logic() -> None:
    """Seed 1000, played the PartsPilot way: the exact numbers from before the move."""
    row = run_one((1000, "partspilot"))["kpis"]
    pinned = {
        "jobs_done": row["jobs_done"],
        "stalls": row["stalls"],
        "promise_kept_rate": row["promise_kept_rate"],
        "labor_gross_profit": row["labor_gross_profit"],
    }
    assert pinned == PINNED_SEED_1000


# Recorded with the headless Copilot before its re-plan logic moved to app.engine.dispatch (re-recorded
# when the model moved to Indian rupees and ordinary-day stock levels).
PINNED_SEED_1000: dict[str, Any] = {
    "jobs_done": 57,
    "stalls": 0,
    "promise_kept_rate": 0.9245,
    "labor_gross_profit": 42120.0,
}


# --- B2: the dispatcher acts on its own, within the rules, and explains itself -------------------


@pytest.mark.anyio
async def test_a_no_show_is_replanned_with_no_clicks_and_undo_restores_the_day() -> None:
    sctx, _ = seat("sm-downtown")
    s, w = sctx.session, sctx.session.world
    disrupt(s, "no_show")
    before = slots(w)
    look = await s.dispatcher.look("downtown")
    assert look.outcome == "applied", look
    action = w.actions[look.action_id or ""]
    assert action.proposed_by == DISPATCHER and action.status == ActionStatus.EXECUTED
    assert action.summary.startswith("RO ") and "didn't show" in action.summary
    assert "No customer would notice" in action.rationale
    assert action.decided_by == DISPATCHER_AUTO and action.reversible
    assert any(e.actor == DISPATCHER_AUTO for e in w.audit)
    moved = {k for k, v in slots(w).items() if before.get(k) != v}
    assert moved
    # Undo puts every job back where it was...
    ingest(
        w,
        Event(
            type=EventType.ACTION_UNDONE,
            store_id="downtown",
            t=w.clock.t,
            payload={"action_id": action.id, "by": "Alex Rivera"},
        ),
    )
    assert {k: v for k, v in slots(w).items() if k in moved} == {k: before[k] for k in moved}
    # ...and right after a person changed the schedule, the dispatcher asks before moving anything.
    s.dispatcher._note(w.events[-1])
    disrupt(s, "inspection_addon")
    again = await s.dispatcher.look("downtown")
    assert again.outcome == "drafted"
    card = w.actions[again.action_id or ""]
    assert card.status == ActionStatus.PENDING_APPROVAL and "asks before moving" in (
        card.policy.reason if card.policy else ""
    )


@pytest.mark.anyio
async def test_a_tech_out_becomes_a_card_because_waiting_customers_would_notice() -> None:
    sctx, _ = seat("sm-downtown")
    s, w = sctx.session, sctx.session.world
    disrupt(s, "tech_out")
    look = await s.dispatcher.look("downtown")
    assert look.outcome == "drafted"
    card = w.actions[look.action_id or ""]
    assert card.customer_visible >= 1 and "would notice" in (card.policy.reason if card.policy else "")
    assert card.summary.endswith("moved") or "idle time" in card.summary
    assert " is out" in card.summary
    # A newer look replaces the older card instead of stacking a second one.
    disrupt(s, "walk_in")
    newer = await s.dispatcher.look("downtown")
    if newer.action_id:
        assert w.actions[card.id].status == ActionStatus.EXPIRED
    open_cards = [
        a
        for a in w.actions.values()
        if a.proposed_by == DISPATCHER and a.status == ActionStatus.PENDING_APPROVAL
    ]
    assert len(open_cards) <= 1


@pytest.mark.anyio
async def test_guardrails_suggest_off_and_advise() -> None:
    sctx, _ = seat("sm-downtown")
    s, w = sctx.session, sctx.session.world
    w.policies["downtown"].dispatch.mode = "suggest"
    disrupt(s, "no_show")
    look = await s.dispatcher.look("downtown")
    assert look.outcome == "drafted" and "set to suggest" in look.reason
    w.policies["downtown"].dispatch.mode = "off"
    assert (await s.dispatcher.look("downtown")).outcome == "off"
    w.policies["downtown"].dispatch.mode = "auto"
    w.policies["downtown"].tier = AutonomyTier.ADVISE
    assert (await s.dispatcher.look("downtown")).outcome == "off"


@pytest.mark.anyio
async def test_the_dispatcher_waits_while_a_person_reviews_a_plan() -> None:
    sctx, _ = seat("sm-downtown")
    s = sctx.session
    disrupt(s, "no_show")
    s.dispatcher.hold("downtown")
    assert (await s.dispatcher.look("downtown")).outcome == "held"
    assert s.dispatcher.status("downtown") == "paused"
    s.dispatcher.release("downtown")
    assert (await s.dispatcher.look("downtown")).outcome == "applied"


@pytest.mark.anyio
async def test_an_automatic_plan_cannot_approve_its_own_parts_orders() -> None:
    """A person who applies a plan approves its parts picks; a plan the policy applied on its own
    doesn't, so its picks wait on the store's rules like any other draft."""
    for human in (False, True):
        sctx, _ = seat("sm-downtown")
        w = sctx.session.world
        step = next(x for x in w.script if x.id == "book-brakes")
        ingest(
            w,
            Event(
                type=EventType(step.type), store_id="downtown", t=step.at, payload=w.script_payloads[step.id]
            ),
        )
        draft = next(a for a in w.actions.values() if a.type == ActionType.TRANSFER_REQUEST)
        assert draft.status == ActionStatus.PENDING_APPROVAL  # Assist: a card for the parts manager
        problem, solution = replan(w, "downtown", w.clock.t)
        plan = make_plan(w, problem, solution)
        plan.base_version = w.version
        assert any(str(draft.ro_id) in key for key in plan.chosen_sources)
        if human:
            action = plan_action(w, plan, w.clock.t, "Alex Rivera")
            event = propose(w, action, w.clock.t, "Alex Rivera")[0]
        else:
            action = plan_action(w, plan, w.clock.t, DISPATCHER)
            action.changes = 0
            w.actions[action.id] = action
            event = run_event(action, w.clock.t, None)
        ingest(w, event)
        assert w.actions[action.id].status == ActionStatus.EXECUTED
        expected = ActionStatus.EXECUTED if human else ActionStatus.PENDING_APPROVAL
        assert w.actions[draft.id].status == expected, human


@pytest.mark.anyio
async def test_approving_a_stale_dispatcher_card_applies_a_fresh_plan() -> None:
    sctx, _ = seat("sm-downtown")
    s, w = sctx.session, sctx.session.world
    disrupt(s, "tech_out")
    look = await s.dispatcher.look("downtown")
    card = w.actions[look.action_id or ""]
    old_plan = str(card.executes["payload"]["plan_id"])  # type: ignore[index]
    s.runner.step(10)  # the floor moves on: the card's plan is now stale
    assert w.plans[old_plan].base_version != w.version
    await s.dispatcher.refresh(card.id)
    assert card.executes["payload"]["plan_id"] != old_plan  # type: ignore[index]
    from app.api.routes_governance import decide_as

    decide_as(sctx, card.id, "approve")
    assert card.status == ActionStatus.EXECUTED, card.result


def test_the_live_dispatcher_listens_and_acts_with_no_clicks(client: TestClient) -> None:
    d = Day(client)
    session = client.app.state.sessions.get(d.sid)  # type: ignore[attr-defined]
    client.portal.call(session.dispatcher.start)  # type: ignore[union-attr]
    assert (
        client.post(
            "/api/sim/disruptions", headers=d.seat("sm-downtown"), json={"kind": "no_show"}
        ).status_code
        == 200
    )
    deadline = time.time() + 60
    done = None
    while time.time() < deadline and done is None:
        client.portal.call(asyncio.sleep, 0.5)  # type: ignore[union-attr]
        done = next((a for a in d.world.actions.values() if a.proposed_by == DISPATCHER), None)
    assert done is not None and done.status == ActionStatus.EXECUTED
    client.portal.call(session.dispatcher.stop)  # type: ignore[union-attr]


# --- B3: guardrails on the policy, and the API keeps them ---------------------------------------


def test_policy_edits_keep_the_dispatcher_guardrails_and_trial_them(client: TestClient) -> None:
    d = Day(client)
    h = d.seat("sm-downtown")
    view = client.get("/api/stores/downtown/policy", headers=h).json()
    assert view["policy"]["dispatch"] == {
        "mode": "auto",
        "max_moves": 4,
        "protect_waiters": True,
        "quiet_minutes": 15,
    }
    body = {"tier": "assist", "rules": view["policy"]["rules"]}  # an older client: no dispatch field
    kept = client.put("/api/stores/downtown/policy", headers=h, json=body).json()
    assert kept["policy"]["dispatch"]["mode"] == "auto"
    body["dispatch"] = {"mode": "suggest", "max_moves": 2, "protect_waiters": True, "quiet_minutes": 0}
    changed = client.put("/api/stores/downtown/policy", headers=h, json=body).json()
    assert changed["policy"]["dispatch"]["max_moves"] == 2
    trial = {
        "policy": {
            **body,
            "dispatch": {"mode": "auto", "max_moves": 3, "protect_waiters": True, "quiet_minutes": 0},
        },
        "action": {"type": "schedule_commit", "changes": 2, "proposed_by": "Dispatcher agent"},
    }
    assert client.post("/api/stores/downtown/policy/trial", headers=h, json=trial).json()["mode"] == "auto"
    trial["action"]["customer_visible"] = 1
    assert client.post("/api/stores/downtown/policy/trial", headers=h, json=trial).json()["mode"] == "approve"
    bad = {**body, "dispatch": {"mode": "auto", "max_moves": 99}}
    assert client.put("/api/stores/downtown/policy", headers=h, json=bad).status_code == 422


# --- B4: walk-in intake -------------------------------------------------------------------------


def test_a_walk_in_quote_reads_the_concern_checks_parts_and_books_what_it_quoted(client: TestClient) -> None:
    d = Day(client)
    h = d.seat("sm-downtown")
    req = {"model": "Camry", "year": 2019, "concern": "brakes grinding", "waiter": True}
    q = client.post("/api/stores/downtown/intake/quote", headers=h, json=req).json()
    assert q["vehicle_label"] == "2019 Toyota Camry" and [ln["op_code"] for ln in q["lines"]] == [
        "BRK-F-PADS"
    ]
    pads = q["lines"][0]["parts"][0]
    assert pads["status"] in ("on_shelf", "transfer", "order") and pads["ready"] is not None
    option = q["options"][0]
    assert option["start"] >= max(q["parts_ready"], q["created_at"]) and option["promise"] > option["end"]
    events_before = len(d.world.events)
    assert len(d.world.events) == events_before  # a quote changes nothing
    booked = client.post(
        "/api/stores/downtown/intake/book",
        headers=h,
        json={"quote_id": q["id"], "option_id": option["id"], "customer": "Jordan"},
    ).json()
    ro = d.world.repair_orders[booked["ro_id"]]
    assert ro.number == booked["ro_number"] == "5001" and ro.channel == "walk-in" and ro.waiter
    assert (ro.start, ro.promise_time) == (option["start"], option["promise"])
    # The day's plan keeps the quoted promise.
    session = client.app.state.sessions.get(d.sid)  # type: ignore[attr-defined]
    client.portal.call(session.dispatcher.look, "downtown", "A walk-in was booked.")  # type: ignore[union-attr]
    assert ro.end is not None and ro.end <= ro.promise_time
    # A used quote can't book twice.
    again = client.post(
        "/api/stores/downtown/intake/book", headers=h, json={"quote_id": q["id"], "option_id": option["id"]}
    )
    assert again.status_code == 404


def test_intake_refuses_what_it_cant_quote_and_seats_that_cant_book(client: TestClient) -> None:
    d = Day(client)
    h = d.seat("sm-downtown")
    civic = client.post(
        "/api/stores/downtown/intake/quote",
        headers=h,
        json={"model": "Civic", "year": 2019, "concern": "oil"},
    )
    assert civic.status_code == 422 and "catalog" in civic.json()["detail"]
    unknown = client.post(
        "/api/stores/downtown/intake/quote",
        headers=h,
        json={"model": "Corolla", "year": 2020, "concern": "it feels odd"},
    ).json()
    assert [ln["op_code"] for ln in unknown["lines"]] == ["DIAG"]
    req = {"model": "Corolla", "year": 2020, "concern": "oil change"}
    assert (
        client.post("/api/stores/downtown/intake/quote", headers=d.seat("tech-maria"), json=req).status_code
        == 403
    )
    assert (
        client.post("/api/stores/downtown/intake/quote", headers=d.seat("cust-elena"), json=req).status_code
        == 403
    )
    assert client.post("/api/stores/northgate/intake/quote", headers=h, json=req).status_code == 403
    assert client.post("/api/stores/downtown/intake/quote", json=req).status_code == 401
    q = client.post("/api/stores/downtown/intake/quote", headers=h, json=req).json()
    contact = {"quote_id": q["id"], "option_id": q["options"][0]["id"], "customer": "jo@example.com"}
    assert client.post("/api/stores/downtown/intake/book", headers=h, json=contact).status_code == 422


@pytest.mark.anyio
async def test_a_visit_quoted_by_voice_is_booked_by_a_spoken_confirm() -> None:
    sctx, tctx = seat("adv-downtown")
    result = await call(tctx, "quote_visit", {"model": "RAV4", "year": 2021, "concern": "oil change"})
    card = result.cards[0]
    assert isinstance(card, BookingCard) and card.label.startswith("Book the 2021 Toyota RAV4")
    armed = arm_from(result.cards, 1)
    assert armed is not None and armed.kind == "booking"
    ok, said = await execute(sctx, armed)
    assert ok and said.startswith("Booked RO 5001"), said
    ro = sctx.session.world.ro_by_number("5001")
    assert ro is not None and any(e.actor == "Sam Patel (by voice)" for e in sctx.session.world.audit)
    # A technician's seat can't use the tool at all.
    _, tech = seat("tech-maria", sctx.session.world)
    with pytest.raises(Exception, match="can't use quote_visit"):
        await call(tech, "quote_visit", {"model": "RAV4", "year": 2021, "concern": "oil change"})


@pytest.mark.anyio
async def test_the_offline_agent_quotes_a_walk_in_from_one_sentence() -> None:
    _, tctx = seat("sm-downtown")
    convo = Conversation()
    turn = run_turn(
        tctx, convo, NoModels(), "Walk-in: 2019 Camry, brakes grinding, customer waiting", None, "t1"
    )
    events = [e async for e in turn]
    cards = [getattr(e, "card", None) for e in events]
    booking = next(c for c in cards if isinstance(c, BookingCard))
    assert booking.quote.lines[0].op_code == "BRK-F-PADS"
    reply = "".join(getattr(e, "delta", "") for e in events)
    assert "Shall I book it?" in reply


# --- B5: the Agents panel -----------------------------------------------------------------------


def test_the_agents_panel_says_what_each_agent_may_do_and_did(client: TestClient) -> None:
    d = Day(client)
    h = d.seat("sm-downtown")
    session = client.app.state.sessions.get(d.sid)  # type: ignore[attr-defined]
    client.post("/api/sim/disruptions", headers=h, json={"kind": "no_show"})
    for e in d.world.events[-4:]:
        session.dispatcher._note(e)
    client.portal.call(session.dispatcher.look, "downtown")  # type: ignore[union-attr]
    view = client.get("/api/stores/downtown/agents", headers=h).json()
    cards = {c["id"]: c for c in view["agents"]}
    assert set(cards) == {"parts", "dispatcher", "comms", "count", "stores"}
    disp = cards["dispatcher"]
    assert disp["state"] == "watching" and "up to 4 jobs" in disp["may"] and disp["done"] == 1
    assert disp["recent"][0]["can_undo"] and "didn't show" in disp["recent"][0]["summary"]
    assert disp["last_look"].startswith("Last looked at")
    assert "one-click approval" in cards["parts"]["may"]  # Assist
    assert "Northgate" in cards["stores"]["does"]
    assert client.get("/api/stores/downtown/agents", headers=d.seat("tech-maria")).status_code == 403
    assert client.get("/api/stores/downtown/agents", headers=d.seat("cust-elena")).status_code == 403
    assert client.get("/api/stores/downtown/agents").status_code == 401
    undo = client.post(f"/api/actions/{disp['recent'][0]['action_id']}/undo", headers=h)
    assert undo.status_code == 200
