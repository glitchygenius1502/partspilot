"""Handlers for governed actions: decisions, undo, customer messages, shelf counts, policy edits."""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.domain.events import Event, EventType
from app.domain.governance import MessageIntent, ShelfCheck, StorePolicy
from app.domain.models import (
    Action,
    ActionStatus,
    ActionType,
    InboundStatus,
    PlanChange,
    RepairOrder,
    ROStatus,
)
from app.domain.sourcing import TransferStatus
from app.engine.actions import AUTO_ACTOR, message_action, notify, propose
from app.engine.audit import record
from app.engine.reservations import reserve_ro
from app.sim.world import World
from app.time_fmt import clock


class GovernanceError(ValueError):
    pass


SubApply = Callable[[Event], dict[str, Any]]
OPEN = (ActionStatus.PENDING_APPROVAL, ActionStatus.PROPOSED)


def _payload(action: Action) -> dict[str, Any]:
    payload = action.executes.get("payload", {})
    return dict(payload) if isinstance(payload, dict) else {}


def _message_for(world: World, action: Action) -> Any:
    return world.messages.get(str(_payload(action).get("message_id", "")))


def decide_action(world: World, event: Event, run: SubApply) -> list[Event]:
    """Approve (run the action's own event in place) or reject. Human approvals fail loudly."""
    action = world.actions.get(str(event.payload.get("action_id", "")))
    if action is None:
        raise GovernanceError("unknown action")
    if action.status not in OPEN:
        raise GovernanceError(f"this action is already {action.status.value.replace('_', ' ')}")
    by = str(event.payload.get("by", "someone"))
    action.decided_by, action.decided_at = by, event.t
    if event.payload.get("decision") == "reject":
        action.status = ActionStatus.REJECTED
        note = str(event.payload.get("note", ""))
        action.result = note or f"Rejected by {by}."
        record(
            world,
            event.t,
            by,
            "action.rejected",
            action.summary,
            store_id=action.store_id,
            rationale=note,
            ro_id=action.ro_id,
            action_id=action.id,
        )
        if action.type == ActionType.CUSTOMER_MSG and (msg := _message_for(world, action)) is not None:
            msg.status = "discarded"
        return []
    body = event.payload.get("body")
    if action.type == ActionType.CUSTOMER_MSG and isinstance(body, str) and body.strip():
        msg = _message_for(world, action)
        if msg is not None and msg.status == "draft" and msg.body != body.strip():
            msg.body, msg.edited_by = body.strip()[:640], by
            action.preview = msg.body
    auto = by == AUTO_ACTOR
    sub = Event(
        type=EventType(str(action.executes["type"])),
        store_id=action.store_id,
        t=event.t,
        source="agent" if auto else "user",
        payload={**_payload(action), "by": by},
    )
    try:
        created = run(sub)
    except ValueError as exc:
        action.status = ActionStatus.BLOCKED
        action.result = str(exc)
        record(
            world,
            event.t,
            by,
            "action.failed",
            action.summary,
            store_id=action.store_id,
            rationale=str(exc),
            ro_id=action.ro_id,
            action_id=action.id,
        )
        notify(
            world,
            action.store_id,
            event.t,
            "info",
            f"Couldn't run: {action.summary}",
            str(exc),
            action.ro_id,
            action.id,
        )
        if not auto:
            raise GovernanceError(str(exc)) from exc
        return []
    action.status = ActionStatus.EXECUTED
    action.undo = {k: v for k, v in created.items() if k not in ("follow_ups", "result")}
    action.result = str(created.get("result", "Done."))
    record(
        world,
        event.t,
        by,
        "action.auto" if auto else "action.approved",
        action.summary,
        store_id=action.store_id,
        rationale=action.policy.reason if action.policy else "",
        ro_id=action.ro_id,
        action_id=action.id,
        data=action.undo,
    )
    if auto and action.type != ActionType.VERIFY_PICK:  # a count task notifies the counter on its own
        notify(
            world,
            action.store_id,
            event.t,
            "auto_action",
            f"Done automatically: {action.summary}",
            action.policy.reason if action.policy else "",
            action.ro_id,
            action.id,
        )
    follow_ups: list[Event] = created.get("follow_ups", [])
    return follow_ups


def _cancel_transfer(world: World, transfer_id: str) -> str:
    xfer = world.transfers.get(transfer_id)
    if xfer is None:
        raise GovernanceError("unknown transfer")
    if xfer.status in (TransferStatus.DISPATCHED, TransferStatus.ARRIVED):
        raise GovernanceError("the part is already on its way, so the transfer can't be recalled")
    if xfer.status in (TransferStatus.DECLINED, TransferStatus.CANCELLED):
        return ""
    for rid in [r.id for r in world.reservations.values() if r.ro_id == f"xfer:{xfer.id}"]:
        world.reservations.pop(rid, None)
    if xfer.inbound_id and (inbound := world.inbound.get(xfer.inbound_id)) is not None:
        inbound.status = InboundStatus.CANCELLED
    _unlink(world, xfer.ro_id, xfer.inbound_id)
    xfer.status = TransferStatus.CANCELLED
    return f"Cancelled the transfer from {world.stores[xfer.from_store].short_name}"


def _cancel_order(world: World, po_id: str) -> str:
    po = world.purchase_orders.get(po_id)
    inbound = world.inbound.get(po.inbound_id) if po else None
    if po is None or inbound is None:
        raise GovernanceError("unknown order")
    if inbound.status == InboundStatus.RECEIVED:
        raise GovernanceError("the order has already been delivered")
    if inbound.status == InboundStatus.CANCELLED:
        return ""
    inbound.status = InboundStatus.CANCELLED
    _unlink(world, po.ro_id, po.inbound_id, restore=po.substituted_for)
    return f"Cancelled the {po.vendor_name} order"


def _unlink(world: World, ro_id: str | None, inbound_id: str | None, restore: str | None = None) -> None:
    ro = world.repair_orders.get(ro_id or "")
    if ro is None or inbound_id is None:
        return
    for line in ro.lines:
        for lp in line.parts:
            if lp.inbound_id == inbound_id:
                lp.inbound_id = None
                if restore and lp.substituted_for == restore:
                    lp.part_no, lp.substituted_for = restore, None
    reserve_ro(world, ro, world.clock.t)


def undo_action(world: World, event: Event) -> None:
    action = world.actions.get(str(event.payload.get("action_id", "")))
    by = str(event.payload.get("by", "someone"))
    if action is None:
        raise GovernanceError("unknown action")
    if action.status != ActionStatus.EXECUTED or not action.reversible:
        raise GovernanceError("only executed, reversible actions can be undone")
    if action.type == ActionType.TRANSFER_REQUEST:
        _cancel_transfer(world, str(action.undo.get("transfer_id", "")))
    elif action.type == ActionType.VENDOR_PO:
        _cancel_order(world, str(action.undo.get("po_id", "")))
    elif action.type == ActionType.SCHEDULE_COMMIT:
        _restore_schedule(world, action.undo.get("previous", []), event.t)
    else:
        raise GovernanceError("this kind of action can't be undone")
    action.status = ActionStatus.UNDONE
    action.result = f"Undone by {by}."
    record(
        world,
        event.t,
        by,
        "action.undone",
        action.summary,
        store_id=action.store_id,
        ro_id=action.ro_id,
        action_id=action.id,
    )
    if action.ro_id:
        world.note(action.ro_id, event.t, "undo", f"{by} undid: {action.summary}.")


def _restore_schedule(world: World, previous: object, t: int) -> None:
    rows = previous if isinstance(previous, list) else []
    for row in rows:
        ro = world.repair_orders.get(str(row.get("ro_id")))
        if ro is None:
            continue
        if ro.status == ROStatus.WAITING_ON_PARTS:
            ro.tech_id, ro.resume_at, ro.end = row.get("tech_id"), row.get("resume_at"), row.get("end")
        elif ro.status in (ROStatus.SCHEDULED, ROStatus.CHECKED_IN):
            if ro.start is not None and ro.start <= t:
                continue  # it already started under the plan; leave it be
            ro.tech_id, ro.bay_id, ro.start, ro.end = (
                row.get("tech_id"),
                row.get("bay_id"),
                row.get("start"),
                row.get("end"),
            )
            if ro.is_flex and ro.start is None:
                for rid in [r.id for r in world.reservations.values() if r.ro_id == ro.id]:
                    world.reservations.pop(rid, None)
        else:
            continue
        world.note(ro.id, t, "plan", "Back on the schedule it had before the plan.")


def cancel_sourcing(world: World, ro: RepairOrder, line_id: str) -> list[str]:
    """Stop transfers and orders still working on one line (used when the customer declines it)."""
    done: list[str] = []
    for x in list(world.transfers.values()):
        if x.ro_id == ro.id and x.line_id == line_id:
            try:
                if text := _cancel_transfer(world, x.id):
                    done.append(text)
            except GovernanceError as exc:
                done.append(f"Transfer from {world.stores[x.from_store].short_name}: {exc}")
    for po in list(world.purchase_orders.values()):
        if po.ro_id == ro.id and po.line_id == line_id:
            try:
                if text := _cancel_order(world, po.id):
                    done.append(text)
            except GovernanceError as exc:
                done.append(f"{po.vendor_name} order: {exc}")
    for a in world.actions.values():
        if a.ro_id == ro.id and a.status in OPEN and _payload(a).get("line_id") == line_id:
            a.status, a.result = ActionStatus.EXPIRED, "No longer needed: the customer declined this work."
    return done


def send_message(world: World, event: Event) -> dict[str, Any]:
    msg = world.messages.get(str(event.payload.get("message_id", "")))
    if msg is None:
        raise GovernanceError("unknown message")
    if msg.status != "draft":
        raise GovernanceError("this message was already sent")
    msg.status, msg.sent_at = "delivered", event.t
    msg.sent_by = str(event.payload.get("by", "Service advisor"))
    world.note(msg.ro_id, event.t, "message", f"Texted {msg.first_name}: “{msg.body}”", actor="advisor")
    return {"message_id": msg.id, "result": f"Texted {msg.first_name} ({msg.language.upper()})."}


def customer_replied(world: World, event: Event) -> list[Event]:
    msg = world.messages.get(str(event.payload.get("message_id", "")))
    if msg is None:
        raise GovernanceError("unknown message")
    if msg.status != "delivered" or not msg.options:
        raise GovernanceError("this message isn't waiting for a reply")
    try:
        index = int(str(event.payload.get("option", "")))
        choice = msg.options[index]
    except (ValueError, IndexError) as exc:
        raise GovernanceError("pick one of the reply options") from exc
    msg.status, msg.reply, msg.reply_index, msg.replied_at = "replied", choice, index, event.t
    world.note(msg.ro_id, event.t, "message", f"{msg.first_name} replied: “{choice}”", actor="customer")
    ro = world.repair_orders[msg.ro_id]
    outcome = ""
    if msg.intent == MessageIntent.ADDITIONAL_WORK and msg.line_id:
        outcome = _authorize_line(world, ro, msg.line_id, approved=index == 0, t=event.t)
    elif msg.intent == MessageIntent.DELAY and index == 1:
        outcome = "Wants a loaner car. Reserve one at the rental desk."
    elif msg.intent == MessageIntent.DELAY and index == 2:
        outcome = "Wants to reschedule. Call to pick a new time."
    elif msg.intent == MessageIntent.SCHEDULE_CHANGE and index == 1:
        outcome = "Wants to keep the original time."
    notify(
        world,
        msg.store_id,
        event.t,
        "customer",
        f"{msg.first_name} replied on RO {msg.ro_number}: {choice}",
        outcome,
        msg.ro_id,
    )
    return []


def _authorize_line(world: World, ro: RepairOrder, line_id: str, approved: bool, t: int) -> str:
    line = next((ln for ln in ro.lines if ln.id == line_id), None)
    if line is None:
        return ""
    if approved:
        line.authorized = True
        world.note(
            ro.id, t, "authorization", f"Customer approved the {line.description.lower()}.", actor="customer"
        )
        return "Approved. Carry on with the repair."
    cancelled = cancel_sourcing(world, ro, line_id)
    for rid in [r.id for r in world.reservations.values() if r.ro_id == ro.id and r.line_id == line_id]:
        world.reservations.pop(rid, None)
    ro.lines.remove(line)
    ro.declined.append(line.description)
    ro.pinned = False
    world.note(
        ro.id,
        t,
        "authorization",
        f"Customer declined the {line.description.lower()}; line removed. "
        + ("; ".join(cancelled) + "." if cancelled else ""),
        actor="customer",
    )
    if ro.status == ROStatus.WAITING_ON_PARTS:
        ro.status = ROStatus.IN_PROGRESS
        ro.resume_at = t
        ro.end = max(t + 15, ro.end or t)
        world.note(ro.id, t, "start", "Back to the rest of the work.")
    return "Declined. The line was removed" + (
        f" and {len(cancelled)} sourcing step(s) cancelled." if cancelled else "."
    )


def request_count(world: World, event: Event) -> dict[str, Any]:
    part_no = str(event.payload.get("part_no", ""))
    lot = world.inventory.get((event.store_id, part_no))
    if lot is None:
        raise GovernanceError("no shelf location for that part")
    ro = world.repair_orders.get(str(event.payload.get("ro_id", "")))
    check = ShelfCheck(
        id=world.next_id("cnt"),
        store_id=event.store_id,
        part_no=part_no,
        description=world.parts[part_no].description,
        bin=lot.bin,
        expected=lot.on_hand,
        ro_id=ro.id if ro else None,
        ro_number=ro.number if ro else None,
        requested_at=event.t,
    )
    world.shelf_checks[check.id] = check
    before = f"before RO {ro.number}" if ro else "before the job"
    notify(
        world,
        event.store_id,
        event.t,
        "info",
        f"Count bin {lot.bin}: {check.description}",
        f"The system says {lot.on_hand}. Please confirm {before}.",
        check.ro_id,
    )
    return {"check_id": check.id, "result": f"Count task sent to the parts counter (bin {lot.bin})."}


def count_verified(world: World, event: Event) -> list[Event]:
    """A person counted the bin. A short count becomes a real shortage the autopilot then acts on."""
    check = world.shelf_checks.get(str(event.payload.get("check_id", "")))
    if check is None:
        raise GovernanceError("unknown count task")
    if check.status == "done":
        raise GovernanceError("this bin was already counted")
    try:
        found = max(0, int(str(event.payload.get("found", ""))))
    except ValueError as exc:
        raise GovernanceError("enter how many are on the shelf") from exc
    by = str(event.payload.get("by", "Parts counter"))
    lot = world.inventory[(check.store_id, check.part_no)]
    check.status, check.found, check.done_at, check.done_by = "done", found, event.t, by
    lot.last_cycle_count_days = 0
    if found >= lot.on_hand:
        lot.on_hand = found
        if check.ro_id:
            world.note(
                check.ro_id, event.t, "count", f"{by} counted bin {lot.bin}: {found} on the shelf. Confirmed."
            )
        return []
    if check.ro_id:
        world.note(
            check.ro_id,
            event.t,
            "count",
            f"{by} counted bin {lot.bin}: only {found}, the system said {lot.on_hand}.",
        )
    return [
        Event(
            type=EventType.PICK_SHORT,
            store_id=check.store_id,
            t=event.t,
            source="user",
            payload={"part_no": check.part_no, "missing": lot.on_hand - found, "by": by},
        )
    ]


def update_policy(world: World, event: Event) -> None:
    raw = event.payload.get("policy", {})
    try:
        policy = StorePolicy.model_validate(
            {**(raw if isinstance(raw, dict) else {}), "store_id": event.store_id}
        )
    except ValueError as exc:
        raise GovernanceError("that policy isn't valid") from exc
    ids = [r.id for r in policy.rules]
    if len(ids) != len(set(ids)):
        raise GovernanceError("each rule needs its own id")
    policy.updated_by = str(event.payload.get("by", "someone"))
    policy.updated_at = event.t
    before = world.policies[event.store_id]
    world.policies[event.store_id] = policy
    tier = (
        f"autonomy {before.tier.value} → {policy.tier.value}"
        if before.tier != policy.tier
        else f"{len(policy.rules)} rules"
    )
    record(
        world,
        event.t,
        policy.updated_by,
        "policy.updated",
        f"{world.stores[event.store_id].short_name} policy: {tier}",
        store_id=event.store_id,
        data=policy.model_dump(),
    )


def schedule_messages(world: World, plan_changes: list[PlanChange], t: int) -> list[Event]:
    """After a re-plan, offer waiting customers an earlier start when the plan pulled them forward."""
    events: list[Event] = []
    for change in plan_changes:
        ro = world.repair_orders.get(change.ro_id)
        if ro is None or not ro.waiter or change.before is None or change.after is None:
            continue
        if change.before.start - change.after.start < 15 or ro.status not in (
            ROStatus.SCHEDULED,
            ROStatus.CHECKED_IN,
        ):
            continue
        action = message_action(
            world,
            ro,
            MessageIntent.SCHEDULE_CHANGE,
            t,
            f"Tell {world.customers[ro.customer_id].first_name} RO {ro.number} can start "
            f"{clock(change.after.start)}",
            "The plan pulled a waiting customer's job forward.",
            start=change.after.start,
            old=change.before.start,
            ready=change.after.end,
        )
        events += propose(world, action, t)
    return events
