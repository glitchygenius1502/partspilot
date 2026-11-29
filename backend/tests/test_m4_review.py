"""Regression tests for the M4 governance review: each test is a scenario that used to go wrong."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.data.generator import build_world
from app.domain.events import Event, EventType
from app.domain.governance import PolicyRule
from app.domain.models import Action, ActionStatus, ActionType, PolicyMode, ROStatus
from app.domain.sourcing import TransferStatus
from app.engine.actions import payload_of, plan_action, propose
from app.engine.optimizer.planner import make_plan
from app.engine.optimizer.run import replan
from app.sim.handlers import ingest
from app.sim.world import World
from tests.conftest import auth


def play(w: World, step_id: str) -> None:
    step = next(s for s in w.script if s.id == step_id)
    ingest(
        w,
        Event(type=EventType(step.type), store_id="downtown", t=step.at, payload=w.script_payloads[step_id]),
    )


def ev(w: World, typ: EventType, t: int | None = None, store: str = "downtown", **payload: Any) -> None:
    ingest(w, Event(type=typ, store_id=store, t=w.clock.t if t is None else t, payload=payload))


def act(w: World, a: Action, decision: str = "approve", by: str = "Alex Rivera", **extra: Any) -> None:
    ev(w, EventType.ACTION_DECIDED, action_id=a.id, decision=decision, by=by, **extra)


def find(w: World, ro: str, kind: ActionType, status: ActionStatus | None = None) -> Action:
    found = [
        a
        for a in w.actions.values()
        if a.ro_number == ro and a.type == kind and (not status or a.status == status)
    ]
    assert found, f"no {kind} for RO {ro}"
    return found[-1]


def apply_plan(w: World) -> Action:
    problem, sol = replan(w, "downtown", w.clock.t)
    plan = make_plan(w, problem, sol)
    ingest(w, propose(w, plan_action(w, plan, w.clock.t, "Alex Rivera"), w.clock.t, "Alex Rivera")[0])
    return next(a for a in w.actions.values() if a.dedupe_key == f"plan:{plan.id}")


def block_transfers(w: World) -> None:
    w.policies["downtown"].rules.insert(
        0,
        PolicyRule(
            id="no-xfer", action_type=ActionType.TRANSFER_REQUEST, mode=PolicyMode.BLOCK, note="No transfers"
        ),
    )


# 1: a rejected authorization text must not leave the car on the lift forever
def test_answer_recorded_by_phone_unlocks_the_work() -> None:
    w = build_world()
    play(w, "water-pump")
    ro = w.ro_by_number("4460")
    assert ro is not None
    act(w, find(w, "4460", ActionType.CUSTOMER_MSG), "reject", note="I'll call her")
    assert any("another way" in n.title for n in w.notifications)
    line = next(ln for ln in ro.lines if not ln.authorized)
    ev(
        w,
        EventType.AUTHORIZATION_RECORDED,
        ro_id=ro.id,
        line_id=line.id,
        approved=True,
        how="by phone",
        by="Sam",
    )
    assert line.authorized


# 2: blocked or failed sources don't stall the autopilot
def test_blocked_source_falls_through_to_the_next_one() -> None:
    w = build_world()
    block_transfers(w)
    play(w, "book-brakes")
    assert find(w, "4485", ActionType.TRANSFER_REQUEST).status == ActionStatus.BLOCKED
    assert find(w, "4485", ActionType.VENDOR_PO).status == ActionStatus.PENDING_APPROVAL


def test_a_draft_whose_source_dried_up_is_replaced() -> None:
    w = build_world()
    play(w, "book-brakes")
    draft = find(w, "4485", ActionType.TRANSFER_REQUEST)
    ev(w, EventType.PICK_SHORT, store="northgate", part_no=str(payload_of(draft)["part_no"]), missing=9)
    assert draft.status == ActionStatus.EXPIRED
    assert find(w, "4485", ActionType.VENDOR_PO).status == ActionStatus.PENDING_APPROVAL


def test_new_never_rule_binds_drafts_already_in_the_inbox() -> None:
    w = build_world()
    play(w, "book-brakes")
    draft = find(w, "4485", ActionType.TRANSFER_REQUEST)
    rules = [r.model_dump() for r in w.policies["downtown"].rules]
    rules.insert(
        0, {"id": "no-xfer", "action_type": "transfer_request", "mode": "block", "note": "No transfers"}
    )
    ev(w, EventType.POLICY_UPDATED, policy={"tier": "assist", "rules": rules}, by="Alex Rivera")
    assert draft.status == ActionStatus.BLOCKED
    with pytest.raises(ValueError, match="already blocked"):
        act(w, draft)


# 3: a plan's sourcing goes through governance and is undone with the plan
def test_plan_sourcing_obeys_block_rules_and_undo() -> None:
    w = build_world()
    play(w, "book-brakes")
    blocked = build_world()
    block_transfers(blocked)
    play(blocked, "book-brakes")
    apply_plan(blocked)
    assert not [x for x in blocked.transfers.values() if x.ro_number == "4485"]
    commit = apply_plan(w)
    xfer = next(x for x in w.transfers.values() if x.ro_number == "4485")
    ev(w, EventType.ACTION_UNDONE, action_id=commit.id, by="Alex Rivera")
    assert xfer.status == TransferStatus.CANCELLED


# 4: plan undo is safe or refused
def test_only_the_latest_plan_can_be_undone() -> None:
    w = build_world()
    play(w, "book-brakes")
    first = apply_plan(w)
    ev(w, EventType.TECH_UNAVAILABLE, technician_id="t-daniel")
    apply_plan(w)
    assert not first.reversible
    with pytest.raises(ValueError, match="newer plan"):
        ev(w, EventType.ACTION_UNDONE, action_id=first.id, by="Alex Rivera")


def test_plan_undo_refuses_once_an_old_slot_has_passed() -> None:
    w = build_world()
    play(w, "book-brakes")
    commit = apply_plan(w)
    ev(w, EventType.VENDOR_ETA_CHANGED, t=610, inbound_id="in-ls-1400-pads", eta_p50=860)
    with pytest.raises(ValueError, match="too late to undo"):
        ev(w, EventType.ACTION_UNDONE, action_id=commit.id, by="Alex Rivera")
    assert commit.status == ActionStatus.EXECUTED


# 5: no customer-pay work without the customer's yes
def test_work_found_at_write_up_waits_for_approval() -> None:
    w = build_world()
    play(w, "book-brakes")
    ro = w.ro_by_number("4466")
    assert ro is not None and ro.start is not None
    ev(w, EventType.RO_LINE_ADDED, t=ro.arrival_time + 5, ro_no="4466", op="WIPER", note="found at write-up")
    line = ro.lines[-1]
    assert not line.authorized and any(a.dedupe_key.endswith(line.id) for a in w.actions.values())
    ev(w, EventType.VENDOR_ETA_CHANGED, t=ro.start + 5, inbound_id="in-ls-1400-pads", eta_p50=900)
    assert ro.status == ROStatus.IN_PROGRESS and not any(p.issued for p in line.parts)


def test_declined_line_ids_are_never_reused() -> None:
    w = build_world()
    play(w, "water-pump")
    ro = w.ro_by_number("4460")
    assert ro is not None
    pump = next(ln for ln in ro.lines if not ln.authorized)
    ev(w, EventType.AUTHORIZATION_RECORDED, ro_id=ro.id, line_id=pump.id, approved=False, by="Sam")
    ev(w, EventType.RO_LINE_ADDED, ro_no="4460", op="THERMOSTAT")
    assert ro.lines[-1].id != pump.id
    assert any(a.dedupe_key.endswith(ro.lines[-1].id) for a in w.actions.values())


# 6: approvals and declines keep the clock honest
def test_late_approval_moves_the_resume_time() -> None:
    w = build_world()
    play(w, "water-pump")
    ro = w.ro_by_number("4460")
    assert ro is not None
    act(w, find(w, "4460", ActionType.TRANSFER_REQUEST), by="Sam")
    apply_plan(w)
    resume, end = ro.resume_at, ro.end
    assert resume is not None and end is not None
    pump = next(ln for ln in ro.lines if not ln.authorized)
    ev(
        w,
        EventType.AUTHORIZATION_RECORDED,
        t=resume + 60,
        ro_id=ro.id,
        line_id=pump.id,
        approved=True,
        by="Sam",
    )
    assert ro.status == ROStatus.IN_PROGRESS and ro.end == end + 60


# 7: in-flight sourcing is tracked per part, not per line
def test_two_parts_on_one_line_are_sourced_separately() -> None:
    w = build_world()
    play(w, "book-brakes")
    act(w, find(w, "4485", ActionType.TRANSFER_REQUEST))
    rotor = "43512-06149"
    ev(w, EventType.PICK_SHORT, part_no=rotor, missing=w.inventory[("downtown", rotor)].on_hand)
    assert any(a.ro_number == "4485" and payload_of(a).get("part_no") == rotor for a in w.actions.values())


# 8: finished jobs never hold stock
def test_undo_on_a_no_show_does_not_reserve_stock() -> None:
    w = build_world()
    play(w, "book-brakes")
    order = find(w, "4485", ActionType.TRANSFER_REQUEST)
    act(w, order)
    ev(w, EventType.NO_SHOW, ro_no="4485")
    ev(w, EventType.ACTION_UNDONE, action_id=order.id, by="Alex Rivera")
    ro = w.ro_by_number("4485")
    assert ro is not None and not [r for r in w.reservations.values() if r.ro_id == ro.id]


# 9: live updates include what changed at other stores
def test_undo_delta_reaches_the_supplier_store() -> None:
    w = build_world()
    play(w, "book-brakes")
    order = find(w, "4485", ActionType.TRANSFER_REQUEST)
    act(w, order)
    seen: list[Any] = []
    w.publish = seen.append  # type: ignore[method-assign,assignment]
    ev(w, EventType.ACTION_UNDONE, action_id=order.id, by="Alex Rivera")
    delta = seen[-1]
    assert "northgate" in delta.store_ids and delta.transfers and delta.transfers[0].status == "cancelled"


# 10: schedule-change texts don't pile up
def test_schedule_texts_are_replaced_not_duplicated() -> None:
    w = build_world()
    ro = w.ro_by_number("4482")
    assert ro is not None
    ro.waiter = True
    play(w, "book-brakes")
    for _ in range(2):
        commit = apply_plan(w)
        ev(w, EventType.ACTION_UNDONE, action_id=commit.id, by="Alex Rivera")
    apply_plan(w)
    open_texts = [
        a
        for a in w.actions.values()
        if a.dedupe_key == f"msg:schedule_change:{ro.id}" and a.status == ActionStatus.PENDING_APPROVAL
    ]
    assert len(open_texts) <= 1


# 12: roles
def test_raw_event_endpoint_is_for_shop_events_by_store_staff(client: TestClient) -> None:
    sm = auth(client.post("/api/sessions", json={"persona_id": "sm-downtown"}).json()["token"])
    elena = auth(
        client.post("/api/sessions/persona", headers=sm, json={"persona_id": "cust-elena"}).json()["token"]
    )
    body = {
        "type": "VENDOR_ETA_CHANGED",
        "store_id": "downtown",
        "payload": {"inbound_id": "in-ls-1400-pads"},
    }
    assert client.post("/api/events", headers=elena, json=body).status_code == 403
    policy = {
        "type": "POLICY_UPDATED",
        "store_id": "downtown",
        "payload": {"policy": {"tier": "auto", "rules": []}},
    }
    assert client.post("/api/events", headers=sm, json=policy).status_code == 400
    assert client.post("/api/scenario/script/book-brakes", headers=elena).status_code == 403
    client.post("/api/scenario/script/water-pump", headers=sm)
    mine = client.get("/api/ros/ro-do-4460", headers=elena).json()
    assert (
        mine["actions"] == []
        and mine["risk"] is None
        and all(m["status"] != "draft" for m in mine["messages"])
    )


def test_audit_entries_find_their_repair_order() -> None:
    w = build_world()
    play(w, "water-pump")
    ro = w.ro_by_number("4460")
    assert ro is not None
    assert any(e.kind == "event.ro_line_added" and e.ro_id == ro.id for e in w.audit)


def test_supplier_hears_about_requests_and_requester_about_answers() -> None:
    w = build_world()
    play(w, "book-brakes")
    act(w, find(w, "4485", ActionType.TRANSFER_REQUEST))
    assert any(n.store_id == "northgate" and n.kind == "transfer" for n in w.notifications)
    xfer = next(x for x in w.transfers.values() if x.ro_number == "4485")
    ev(
        w,
        EventType.TRANSFER_DECIDED,
        store="northgate",
        transfer_id=xfer.id,
        decision="decline",
        note="Need them",
        by="Nora",
    )
    assert any(n.store_id == "downtown" and "declined" in n.title for n in w.notifications)
    assert (
        find(w, "4485", ActionType.VENDOR_PO).status == ActionStatus.PENDING_APPROVAL
    )  # Northgate isn't asked again
