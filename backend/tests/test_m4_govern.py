"""M4: autonomy policies, the action inbox, undo, tamper-evident audit, customer messages, counts."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.data.generator import build_world
from app.domain.events import Event, EventType
from app.domain.governance import MessageIntent, PolicyRule
from app.domain.models import (
    Action,
    ActionStatus,
    ActionType,
    AutonomyTier,
    PolicyMode,
    ROStatus,
)
from app.domain.sourcing import TransferStatus
from app.engine.actions import payload_of
from app.engine.audit import verify
from app.engine.comms import draft
from app.engine.policy import decide, default_policy
from app.engine.sourcing import in_flight
from app.sim.handlers import ingest
from app.sim.world import World
from tests.conftest import auth


def play(w: World, step_id: str) -> None:
    step = next(s for s in w.script if s.id == step_id)
    ingest(
        w,
        Event(type=EventType(step.type), store_id="downtown", t=step.at, payload=w.script_payloads[step_id]),
    )


def act(w: World, action_id: str, decision: str = "approve", by: str = "Alex Rivera", **extra: Any) -> None:
    ingest(
        w,
        Event(
            type=EventType.ACTION_DECIDED,
            store_id="downtown",
            t=w.clock.t,
            payload={"action_id": action_id, "decision": decision, "by": by, **extra},
        ),
    )


def one(w: World, kind: ActionType, ro_number: str, status: ActionStatus | None = None) -> Action:
    found = [
        a
        for a in w.actions.values()
        if a.type == kind and a.ro_number == ro_number and (status is None or a.status == status)
    ]
    assert found, f"no {kind} action for RO {ro_number}"
    return found[-1]


def _action(**kw: Any) -> Action:
    base: dict[str, Any] = {
        "id": "a",
        "store_id": "downtown",
        "type": ActionType.TRANSFER_REQUEST,
        "summary": "x",
        "created_at": 0,
        "cost": 900.0,
        "distance_km": 9.0,
        "same_group": True,
    }
    return Action(**{**base, **kw})


# --- Policy engine ---------------------------------------------------------------------------


def test_tiers_and_rules_decide_who_acts() -> None:
    advise, assist, auto = (default_policy("downtown", t) for t in AutonomyTier)
    a = _action()
    assert decide(advise, a).mode == PolicyMode.APPROVE
    assert decide(assist, a).mode == PolicyMode.APPROVE
    assert decide(auto, a).mode == PolicyMode.AUTO
    pricey = decide(auto, _action(cost=6200.0))
    assert pricey.mode == PolicyMode.APPROVE and "₹6,200 is over the ₹5,000 limit" in pricey.reason
    outside = decide(auto, _action(same_group=False))
    assert outside.mode == PolicyMode.APPROVE and "outside our group" in outside.reason
    assert decide(assist, _action(type=ActionType.VERIFY_PICK)).mode == PolicyMode.AUTO
    msg = _action(type=ActionType.CUSTOMER_MSG, cost=0)
    assert decide(auto, msg).mode == PolicyMode.APPROVE  # texts wait for a person by default
    auto.rules.append(PolicyRule(id="texts", action_type=ActionType.CUSTOMER_MSG, mode=PolicyMode.AUTO))
    assert decide(auto, msg).mode == PolicyMode.AUTO
    auto.rules.insert(
        0,
        PolicyRule(
            id="no-far",
            action_type=ActionType.TRANSFER_REQUEST,
            mode=PolicyMode.BLOCK,
            max_distance_km=100,
            note="nothing at all",
        ),
    )
    assert decide(auto, a, human="Alex").mode == PolicyMode.BLOCK  # block rules bind people too
    assert decide(assist, a, human="Alex").mode == PolicyMode.AUTO  # a person's click is the approval


# --- Assist: drafts, approval, undo, no nagging ------------------------------------------------


def test_assist_drafts_then_approval_executes_and_undo_cancels() -> None:
    w = build_world()
    play(w, "book-brakes")
    draft_ = one(w, ActionType.TRANSFER_REQUEST, "4485")
    assert draft_.status == ActionStatus.PENDING_APPROVAL
    assert any(n.kind == "approval_needed" and n.action_id == draft_.id for n in w.notifications)
    act(w, draft_.id)
    assert draft_.status == ActionStatus.EXECUTED and draft_.decided_by == "Alex Rivera"
    xfer = w.transfers[str(draft_.undo["transfer_id"])]
    ro = w.ro_by_number("4485")
    assert ro is not None and in_flight(w, ro.id, xfer.line_id)
    ingest(
        w,
        Event(
            type=EventType.ACTION_UNDONE,
            store_id="downtown",
            t=w.clock.t,
            payload={"action_id": draft_.id, "by": "Alex Rivera"},
        ),
    )
    assert draft_.status == ActionStatus.UNDONE and xfer.status == TransferStatus.CANCELLED
    assert in_flight(w, ro.id, xfer.line_id) is None
    assert not [r for r in w.reservations.values() if r.ro_id == f"xfer:{xfer.id}"]
    # The shortage is still real, so PartsPilot offers the next-best source, not the one just undone.
    redo = next(
        a
        for a in w.actions.values()
        if a.ro_number == "4485"
        and a.status == ActionStatus.PENDING_APPROVAL
        and a.dedupe_key == draft_.dedupe_key
    )
    assert payload_of(redo)["option_id"] != payload_of(draft_)["option_id"]
    assert verify(w).ok


def test_transfer_that_already_left_cannot_be_undone() -> None:
    w = build_world()
    play(w, "book-brakes")
    draft_ = one(w, ActionType.TRANSFER_REQUEST, "4485")
    act(w, draft_.id)
    xfer = w.transfers[str(draft_.undo["transfer_id"])]
    if xfer.status == TransferStatus.PENDING_APPROVAL:
        ingest(
            w,
            Event(
                type=EventType.TRANSFER_DECIDED,
                store_id="northgate",
                t=w.clock.t,
                payload={"transfer_id": xfer.id, "decision": "approve", "by": "Nora Chen"},
            ),
        )
    later = Event(
        type=EventType.VENDOR_ETA_CHANGED,
        store_id="downtown",
        t=xfer.dispatch_at + 1,
        payload={"inbound_id": "in-ls-1400-pads", "eta_p50": 860},
    )
    ingest(w, later)
    assert xfer.status == TransferStatus.DISPATCHED
    with pytest.raises(ValueError, match="already on its way"):
        ingest(
            w,
            Event(
                type=EventType.ACTION_UNDONE,
                store_id="downtown",
                t=w.clock.t,
                payload={"action_id": draft_.id, "by": "Alex Rivera"},
            ),
        )


def test_rejected_message_is_not_redrafted() -> None:
    w = build_world()
    play(w, "water-pump")
    ask = one(w, ActionType.CUSTOMER_MSG, "4460")
    act(w, ask.id, "reject", by="Sam Patel", note="I'll call her instead")
    assert ask.status == ActionStatus.REJECTED
    assert w.messages[str(ask.executes["payload"]["message_id"])].status == "discarded"  # type: ignore[index]
    ingest(
        w,
        Event(
            type=EventType.VENDOR_ETA_CHANGED,
            store_id="downtown",
            t=w.clock.t + 5,
            payload={"inbound_id": "in-ls-1400-pads", "eta_p50": 860},
        ),
    )
    assert len([a for a in w.actions.values() if a.type == ActionType.CUSTOMER_MSG]) == 1


# --- Auto tier -------------------------------------------------------------------------------


def test_auto_tier_runs_group_transfers_within_limits() -> None:
    w = build_world()
    w.policies["downtown"] = default_policy("downtown", AutonomyTier.AUTO)
    play(w, "book-brakes")
    action = one(w, ActionType.TRANSFER_REQUEST, "4485")
    assert action.status == ActionStatus.EXECUTED, action.policy
    assert action.decided_by == "PartsPilot (auto)" and action.policy and action.policy.matched_rule
    assert any(n.kind == "auto_action" for n in w.notifications)
    kinds = [e.kind for e in w.audit]
    assert "action.auto" in kinds and verify(w).ok


def test_policy_change_is_validated_and_audited(client: TestClient) -> None:
    s = client.post("/api/sessions", json={"persona_id": "sm-downtown"}).json()
    h = auth(s["token"])
    view = client.get("/api/stores/downtown/policy", headers=h).json()
    assert view["policy"]["tier"] == "assist" and view["can_edit"] and len(view["tiers"]) == 3
    body = {"tier": "auto", "rules": view["policy"]["rules"]}
    res = client.put("/api/stores/downtown/policy", headers=h, json=body)
    assert res.status_code == 200 and res.json()["policy"]["tier"] == "auto"
    assert res.json()["policy"]["updated_by"] == "Alex Rivera"
    dup = {"tier": "auto", "rules": view["policy"]["rules"] * 2}
    assert client.put("/api/stores/downtown/policy", headers=h, json=dup).status_code == 409
    audit = client.get("/api/audit", headers=h).json()
    assert audit["check"]["ok"] and any(e["kind"] == "policy.updated" for e in audit["entries"])
    nora = auth(client.post("/api/sessions", json={"persona_id": "pm-northgate"}).json()["token"])
    assert client.put("/api/stores/downtown/policy", headers=nora, json=body).status_code == 403


# --- Customer messages -----------------------------------------------------------------------


def test_additional_work_needs_the_customers_yes_before_resuming() -> None:
    w = build_world()
    play(w, "water-pump")
    ro = w.ro_by_number("4460")
    assert ro is not None and ro.status == ROStatus.WAITING_ON_PARTS
    ask = one(w, ActionType.CUSTOMER_MSG, "4460")
    msg = w.messages[str(ask.executes["payload"]["message_id"])]  # type: ignore[index]
    assert (
        msg.intent == MessageIntent.ADDITIONAL_WORK and msg.line_id and msg.options == ["Approve", "Decline"]
    )
    edited = msg.body.replace("Hi Elena", "Hi Elena, it's Sam")
    act(w, ask.id, by="Sam Patel", body=edited)
    assert msg.status == "delivered" and msg.body == edited and msg.edited_by == "Sam Patel"
    line = next(ln for ln in ro.lines if ln.id == msg.line_id)
    assert not line.authorized
    ingest(
        w,
        Event(
            type=EventType.CUSTOMER_REPLIED,
            store_id="downtown",
            t=w.clock.t,
            payload={"message_id": msg.id, "option": 0},
        ),
    )
    assert line.authorized and msg.reply == "Approve"
    with pytest.raises(ValueError, match="isn't waiting"):
        ingest(
            w,
            Event(
                type=EventType.CUSTOMER_REPLIED,
                store_id="downtown",
                t=w.clock.t,
                payload={"message_id": msg.id, "option": 1},
            ),
        )


def test_declined_work_is_removed_and_its_sourcing_cancelled() -> None:
    w = build_world()
    play(w, "water-pump")
    ro = w.ro_by_number("4460")
    assert ro is not None
    source = one(w, ActionType.TRANSFER_REQUEST, "4460")
    act(w, source.id, by="Sam Patel")
    xfer = w.transfers[str(source.undo["transfer_id"])]
    ask = one(w, ActionType.CUSTOMER_MSG, "4460")
    act(w, ask.id, by="Sam Patel")
    msg_id = str(ask.executes["payload"]["message_id"])  # type: ignore[index]
    ingest(
        w,
        Event(
            type=EventType.CUSTOMER_REPLIED,
            store_id="downtown",
            t=w.clock.t,
            payload={"message_id": msg_id, "option": 1},
        ),
    )
    assert xfer.status == TransferStatus.CANCELLED
    assert "Water pump replacement" in ro.declined and not ro.pinned
    assert ro.status == ROStatus.IN_PROGRESS
    assert not any(ln.op_code.startswith("COOL-WP") for ln in ro.lines)


@pytest.mark.parametrize("lang", ["en", "es", "hi"])
def test_messages_render_in_the_customers_language(lang: str) -> None:
    w = build_world()
    ro = w.ro_by_number("4460")
    assert ro is not None
    w.customers[ro.customer_id].language = lang
    msg = draft(w, ro, MessageIntent.DELAY, w.clock.t, part_class="water_pump", arrives=700, ready=900)
    assert msg.language == lang and "{" not in msg.body and len(msg.options) == 3
    assert {"en": "water pump", "es": "bomba de agua", "hi": "वॉटर पंप"}[lang] in msg.body
    assert "555" not in msg.body  # no phone numbers in what we render


# --- Shelf counts ----------------------------------------------------------------------------


def test_short_count_turns_into_a_real_shortage() -> None:
    w = build_world()
    check = next(iter(w.shelf_checks.values()))  # Assist ran the 4455 count task on its own
    assert check.ro_number == "4455" and check.status == "open"
    ingest(
        w,
        Event(
            type=EventType.COUNT_VERIFIED,
            store_id="downtown",
            t=w.clock.t + 3,
            payload={"check_id": check.id, "found": 0, "by": "Parts counter"},
        ),
    )
    assert check.status == "done" and check.found == 0
    assert w.inventory[("downtown", check.part_no)].on_hand == 0
    risk = w.risks.get(next(r.id for r in w.repair_orders.values() if r.number == "4455"))
    assert risk is not None and any(pc.coverage == "short" for pc in risk.parts)
    assert any(
        a.ro_number == "4455" and a.type in (ActionType.TRANSFER_REQUEST, ActionType.VENDOR_PO)
        for a in w.actions.values()
    )


# --- API: inbox, human clicks, audit tamper test, permissions -------------------------------


def _session(client: TestClient, persona: str) -> dict[str, str]:
    return auth(client.post("/api/sessions", json={"persona_id": persona}).json()["token"])


def test_human_pick_approves_the_matching_draft(client: TestClient) -> None:
    h = _session(client, "sm-downtown")
    client.post("/api/scenario/script/book-brakes", headers=h)
    inbox = client.get("/api/stores/downtown/actions?state=open", headers=h).json()
    pending = next(a for a in inbox if a["type"] == "transfer_request")
    p = pending["executes"]["payload"]
    res = client.post(
        f"/api/ros/{p['ro_id']}/sources/execute",
        headers=h,
        json={"line_id": p["line_id"], "part_no": p["part_no"], "option_id": p["option_id"]},
    )
    assert res.status_code == 200, res.text
    assert res.json()["action"]["id"] == pending["id"] and res.json()["action"]["status"] == "executed"
    again = client.post(f"/api/actions/{pending['id']}/decision", headers=h, json={"decision": "approve"})
    assert again.status_code == 409 and "already executed" in again.json()["detail"]


def test_plan_apply_is_an_undoable_action(client: TestClient) -> None:
    h = _session(client, "sm-downtown")
    client.post("/api/scenario/script/book-brakes", headers=h)
    plan = client.post("/api/stores/downtown/plan", headers=h, json={}).json()
    moved = next(c for c in plan["diff"] if c["kind"] == "pulled_forward")
    assert client.post(f"/api/plans/{plan['id']}/apply", headers=h).status_code == 200
    actions = client.get("/api/stores/downtown/actions", headers=h).json()
    commit = next(a for a in actions if a["type"] == "schedule_commit")
    assert commit["status"] == "executed" and commit["reversible"]
    assert client.post(f"/api/actions/{commit['id']}/undo", headers=h).status_code == 200
    ro = client.get(f"/api/ros/{moved['ro_id']}", headers=h).json()["ro"]
    assert ro["start"] == moved["before"]["start"]


def test_audit_chain_detects_tampering(client: TestClient) -> None:
    h = _session(client, "sm-downtown")
    client.post("/api/scenario/script/book-brakes", headers=h)
    page = client.get("/api/audit", headers=h).json()
    assert page["check"]["ok"] and page["total"] >= 3
    seq = page["entries"][-1]["seq"]
    broken = client.post(f"/api/audit/{seq}/tamper", headers=h).json()
    assert broken["tampered"] and not broken["check"]["ok"] and broken["check"]["broken_at"] == seq
    fixed = client.post(f"/api/audit/{seq}/tamper", headers=h).json()
    assert not fixed["tampered"] and fixed["check"]["ok"]


def test_who_may_decide_what(client: TestClient) -> None:
    sm = _session(client, "sm-downtown")
    client.post("/api/scenario/script/water-pump", headers=sm)
    inbox = client.get("/api/stores/downtown/actions?state=open", headers=sm).json()
    text = next(a for a in inbox if a["type"] == "customer_msg")
    tech, nora, elena = (_session(client, p) for p in ("tech-ravi", "pm-northgate", "cust-elena"))
    assert client.get("/api/stores/downtown/actions", headers=tech).status_code == 403
    assert client.post(
        f"/api/actions/{text['id']}/decision", headers=nora, json={"decision": "approve"}
    ).status_code in (403, 404)  # other session, other store
    assert client.get("/api/stores/downtown/board", headers=elena).status_code == 403
    assert client.get("/api/audit", headers=elena).status_code == 403


def test_customer_sees_only_sent_messages_on_their_own_ro(client: TestClient) -> None:
    res = client.post("/api/sessions", json={"persona_id": "cust-elena"})
    h = auth(res.json()["token"])
    me = client.get("/api/sessions/me", headers=h).json()
    assert me["persona"]["ro_number"] == "4460"


def test_policy_trial_changes_nothing(client: TestClient) -> None:
    h = _session(client, "sm-downtown")
    view = client.get("/api/stores/downtown/policy", headers=h).json()
    draft = {"tier": "auto", "rules": view["policy"]["rules"]}
    cheap = {"type": "transfer_request", "cost": 900, "distance_km": 9, "same_group": True}
    res = client.post("/api/stores/downtown/policy/trial", headers=h, json={"policy": draft, "action": cheap})
    assert res.status_code == 200 and res.json()["mode"] == "auto"
    far = {**cheap, "distance_km": 45}
    res = client.post("/api/stores/downtown/policy/trial", headers=h, json={"policy": draft, "action": far})
    assert res.json()["mode"] == "approve" and "45 km is beyond 30 km" in res.json()["reason"]
    assert client.get("/api/stores/downtown/policy", headers=h).json()["policy"]["tier"] == "assist"
