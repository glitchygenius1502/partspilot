"""Handlers for governed actions: decisions, undo, customer replies, shelf counts, policy edits.

Each handler reports what it touched into `fx`, so viewers of every affected store get a live update.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from app.data.catalog import IMMOBILIZING_OPS
from app.domain.events import Event, EventType
from app.domain.governance import MessageIntent, ShelfCheck, StorePolicy
from app.domain.models import (
    Action,
    ActionStatus,
    ActionType,
    AutonomyTier,
    InboundStatus,
    LineStatus,
    Minute,
    PlanChange,
    PolicyMode,
    RepairOrder,
    ROStatus,
)
from app.domain.sourcing import TransferStatus
from app.engine.actions import (
    AUTO_ACTORS,
    OPEN,
    close_draft_message,
    expire,
    message_action,
    notify,
    payload_of,
    propose,
    reassess_open,
    settle_notifications,
)
from app.engine.audit import record
from app.engine.comms import confirmation
from app.engine.eligibility import duration_minutes
from app.engine.impact import delay_impact
from app.engine.policy import decide, describe_rule
from app.engine.reservations import issue_line_parts, release_ro, reserve_ro, reserved_for_line
from app.sim.effects import Effects
from app.sim.worklog import open_work
from app.sim.world import World
from app.time_fmt import clock


class GovernanceError(ValueError):
    pass


SubApply = Callable[[Event], dict[str, Any]]
SLOT_KEYS = ("tech_id", "bay_id", "start", "end", "resume_at")


def _items(value: object) -> list[Any]:
    return list(value) if isinstance(value, list) else []


def _touch_ro(world: World, ro_id: str | None, fx: Effects) -> None:
    ro = world.repair_orders.get(ro_id or "")
    if ro is not None:
        fx.touch(ro)


# --- Decide / undo ------------------------------------------------------------------------------


def decide_action(world: World, event: Event, run: SubApply, fx: Effects) -> list[Event]:
    """Approve (run the action's own event in place) or reject. Human approvals fail loudly."""
    action = world.actions.get(str(event.payload.get("action_id", "")))
    if action is None:
        raise GovernanceError("unknown action")
    if action.status not in OPEN:
        raise GovernanceError(f"this action is already {action.status.value.replace('_', ' ')}")
    by = str(event.payload.get("by", "someone"))
    auto = by in AUTO_ACTORS
    _touch_ro(world, action.ro_id, fx)
    fx.stores.add(action.store_id)
    if event.payload.get("decision") == "reject":
        note = str(event.payload.get("note", ""))[:280]
        action.status, action.decided_by, action.decided_at = ActionStatus.REJECTED, by, event.t
        action.result = note or f"Rejected by {by}."
        msg = world.messages.get(str(payload_of(action).get("message_id", "")))
        if msg is not None and msg.intent == MessageIntent.ADDITIONAL_WORK:
            notify(
                world,
                action.store_id,
                event.t,
                "info",
                f"Get {msg.first_name}'s answer another way for RO {msg.ro_number}",
                "The work waits for the customer. Record their yes or no on the repair order.",
                action.ro_id,
            )
        close_draft_message(world, action)
        settle_notifications(world, action.id)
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
        return []
    # Policy is checked again at the moment of running: a rule added since the draft still binds.
    now_policy = decide(world.policies[action.store_id], action, None if auto else by)
    if now_policy.mode == PolicyMode.BLOCK:
        action.status, action.policy, action.result, action.decided_at = (
            ActionStatus.BLOCKED,
            now_policy,
            now_policy.reason,
            event.t,
        )
        close_draft_message(world, action)
        settle_notifications(world, action.id)
        record(
            world,
            event.t,
            by,
            "action.blocked",
            action.summary,
            store_id=action.store_id,
            rationale=now_policy.reason,
            ro_id=action.ro_id,
            action_id=action.id,
        )
        if not auto:
            raise GovernanceError(now_policy.reason)
        return []
    if auto and now_policy.mode != PolicyMode.AUTO:
        action.status, action.policy = ActionStatus.PENDING_APPROVAL, now_policy  # the rules changed under it
        notify(
            world,
            action.store_id,
            event.t,
            "approval_needed",
            action.summary,
            now_policy.reason,
            action.ro_id,
            action.id,
        )
        return []
    for old_id in _items(event.payload.get("supersedes")):
        old = world.actions.get(str(old_id))
        if old is not None and old.status in OPEN:
            expire(world, old, event.t, f"Replaced: {by} chose {action.summary.split(' for ')[0].lower()}.")
    body = event.payload.get("body")
    if action.type == ActionType.CUSTOMER_MSG and isinstance(body, str) and body.strip():
        msg = world.messages.get(str(payload_of(action).get("message_id", "")))
        if msg is not None and msg.status == "draft" and msg.body != body.strip():
            msg.body, msg.edited_by = body.strip()[:640], by
            action.preview = msg.body
    action.decided_by, action.decided_at = by, event.t
    settle_notifications(world, action.id)
    sub = Event(
        type=EventType(str(action.executes["type"])),
        store_id=action.store_id,
        t=event.t,
        source="agent" if auto else "user",
        payload={**payload_of(action), "by": by},
    )
    try:
        created = run(sub)
    except ValueError as exc:
        action.status, action.result = ActionStatus.FAILED, str(exc)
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
    if action.type == ActionType.SCHEDULE_COMMIT:
        for older in world.actions.values():  # only the latest plan can be undone safely
            if (
                older.id != action.id
                and older.store_id == action.store_id
                and older.type == ActionType.SCHEDULE_COMMIT
                and older.status == ActionStatus.EXECUTED
            ):
                older.reversible = False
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


def undo_action(world: World, event: Event, fx: Effects) -> None:
    action = world.actions.get(str(event.payload.get("action_id", "")))
    by = str(event.payload.get("by", "someone"))
    if action is None:
        raise GovernanceError("unknown action")
    if action.status != ActionStatus.EXECUTED or not action.reversible:
        why = (
            "a newer plan replaced it"
            if action.type == ActionType.SCHEDULE_COMMIT
            else "it can't be reversed"
        )
        raise GovernanceError(
            f"this can't be undone: {why}"
            if action.status == ActionStatus.EXECUTED
            else "only actions that ran can be undone"
        )
    notes: list[str] = []
    if action.type == ActionType.TRANSFER_REQUEST:
        _cancel_transfer(world, str(action.undo.get("transfer_id", "")), fx)
    elif action.type == ActionType.VENDOR_PO:
        _cancel_order(world, str(action.undo.get("po_id", "")), fx)
    elif action.type == ActionType.SCHEDULE_COMMIT:
        notes = _undo_plan(world, action, event.t, by, fx)
    else:
        raise GovernanceError("this kind of action can't be undone")
    action.status, action.result = (
        ActionStatus.UNDONE,
        f"Undone by {by}." + (f" {' '.join(notes)}" if notes else ""),
    )
    _touch_ro(world, action.ro_id, fx)
    fx.stores.add(action.store_id)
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


def _slot(ro: RepairOrder) -> dict[str, Any]:
    return {k: getattr(ro, k) for k in SLOT_KEYS}


def undo_blocker(world: World, action: Action, t: int) -> str | None:
    """Why undoing this applied plan can't work any more (shown instead of an Undo that would fail)."""
    if action.type != ActionType.SCHEDULE_COMMIT or action.status != ActionStatus.EXECUTED:
        return None
    try:
        restore = _plan_restore(world, action, t)
    except GovernanceError as exc:
        return str(exc)
    clash = _overlap(world, action.store_id, restore)
    return f"can't undo: the old schedule no longer fits ({clash})" if clash else None


def _undo_plan(world: World, action: Action, t: int, by: str, fx: Effects) -> list[str]:
    """Put the schedule back, but only while that's still safe: nothing the plan touched has started
    or changed since, every old slot is still in the future, techs are on shift, and nothing overlaps."""
    restore = _plan_restore(world, action, t)
    clash = _overlap(world, action.store_id, restore)
    if clash:
        raise GovernanceError(f"can't undo: the old schedule no longer fits ({clash})")
    return _restore_plan(world, action, t, by, fx, restore)


def _plan_restore(world: World, action: Action, t: int) -> dict[str, dict[str, Any]]:
    applied = {str(r["ro_id"]): r for r in _items(action.undo.get("applied"))}
    previous = {str(r["ro_id"]): r for r in _items(action.undo.get("previous"))}
    restore: dict[str, dict[str, Any]] = {}
    for ro_id, after in applied.items():
        ro = world.repair_orders.get(ro_id)
        before = previous.get(ro_id)
        if ro is None or before is None:
            continue
        if {k: after.get(k) for k in SLOT_KEYS} == {k: before.get(k) for k in SLOT_KEYS}:
            continue
        if _slot(ro) != {k: after.get(k) for k in SLOT_KEYS}:
            raise GovernanceError(f"too late to undo: RO {ro.number} has changed since the plan")
        if ro.status not in (ROStatus.SCHEDULED, ROStatus.CHECKED_IN, ROStatus.WAITING_ON_PARTS):
            raise GovernanceError(f"too late to undo: RO {ro.number} already started under this plan")
        for k in ("start", "resume_at"):
            if after.get(k) is not None and after[k] <= t:
                raise GovernanceError(f"too late to undo: RO {ro.number} already started under this plan")
            if before.get(k) is not None and before[k] < t:
                raise GovernanceError(
                    f"too late to undo: RO {ro.number}'s old slot ({clock(before[k])}) has passed"
                )
        tech = world.technicians.get(str(before.get("tech_id") or ""))
        if tech is not None and not tech.available:
            raise GovernanceError(f"can't undo: {tech.name} is no longer available for RO {ro.number}")
        restore[ro_id] = before
    return restore


def _restore_plan(
    world: World, action: Action, t: int, by: str, fx: Effects, restore: dict[str, dict[str, Any]]
) -> list[str]:
    for ro_id, before in restore.items():
        ro = world.repair_orders[ro_id]
        for k in SLOT_KEYS:
            setattr(ro, k, before.get(k))
        if ro.is_flex and ro.start is None:
            for rid in [r.id for r in world.reservations.values() if r.ro_id == ro.id]:
                world.reservations.pop(rid, None)
        world.note(ro.id, t, "plan", "Back on the schedule it had before the plan.")
        fx.touch(ro)
    notes = []
    for sid in _items(action.undo.get("source_actions")):
        src = world.actions.get(str(sid))
        if src is None or src.status != ActionStatus.EXECUTED:
            continue
        try:
            if src.type == ActionType.TRANSFER_REQUEST:
                _cancel_transfer(world, str(src.undo.get("transfer_id", "")), fx)
            else:
                _cancel_order(world, str(src.undo.get("po_id", "")), fx)
            src.status, src.result = ActionStatus.UNDONE, f"Undone with the plan by {by}."
        except GovernanceError as exc:
            notes.append(f"Kept: {src.summary.split(' for ')[0]} ({exc}).")
    for m in world.actions.values():
        if m.status in OPEN and payload_of(m).get("plan_id") == payload_of(action).get("plan_id"):
            expire(world, m, t, "The plan was undone.")
    return notes


def _overlap(world: World, store_id: str, restore: dict[str, dict[str, Any]]) -> str:
    rows = []
    for ro in world.ros_for(store_id):
        slot = restore.get(ro.id, _slot(ro))
        if ro.status in (ROStatus.DONE, ROStatus.NO_SHOW, ROStatus.CANCELLED):
            continue
        start = slot["resume_at"] if ro.status == ROStatus.WAITING_ON_PARTS else slot["start"]
        if start is None or slot["end"] is None:
            continue
        rows.append((ro, slot["tech_id"], slot["bay_id"], start, slot["end"]))
    for i, a in enumerate(rows):
        for b in rows[i + 1 :]:
            if a[0].id not in restore and b[0].id not in restore:
                continue
            if a[3] < b[4] and b[3] < a[4]:
                if a[1] and a[1] == b[1]:
                    return f"RO {a[0].number} and RO {b[0].number} would share a technician"
                if a[2] and a[2] == b[2] and a[2] != "overflow":
                    return f"RO {a[0].number} and RO {b[0].number} would share a bay"
    return ""


def _cancel_transfer(world: World, transfer_id: str, fx: Effects) -> str:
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
    fx.transfers.add(xfer.id)
    fx.stores |= {xfer.from_store, xfer.to_store}
    _touch_ro(world, xfer.ro_id, fx)
    if xfer.from_store != xfer.to_store:
        notify(
            world,
            xfer.from_store,
            world.clock.t,
            "transfer",
            f"{world.stores[xfer.to_store].short_name} cancelled its request for {xfer.description.lower()}",
            "Nothing to send. Any stock held for it is free again.",
            None,
        )
    return f"cancelled the transfer from {world.stores[xfer.from_store].short_name}"


def _cancel_order(world: World, po_id: str, fx: Effects) -> str:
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
    fx.stores.add(po.store_id)
    _touch_ro(world, po.ro_id, fx)
    return f"cancelled the {po.vendor_name} order"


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
    reserve_ro(world, ro, world.clock.t)  # a no-op for finished jobs


def cancel_sourcing(world: World, ro: RepairOrder, line_id: str, fx: Effects) -> tuple[list[str], list[str]]:
    """Stop transfers and orders still working on one line. Returns (cancelled, couldn't cancel)."""
    done: list[str] = []
    kept: list[str] = []
    for x in list(world.transfers.values()):
        if x.ro_id == ro.id and x.line_id == line_id:
            try:
                if text := _cancel_transfer(world, x.id, fx):
                    done.append(text)
            except GovernanceError as exc:
                kept.append(f"transfer from {world.stores[x.from_store].short_name}: {exc}")
    for po in list(world.purchase_orders.values()):
        if po.ro_id == ro.id and po.line_id == line_id:
            try:
                if text := _cancel_order(world, po.id, fx):
                    done.append(text)
            except GovernanceError as exc:
                kept.append(f"{po.vendor_name} order: {exc}")
    for a in list(world.actions.values()):
        if a.ro_id == ro.id and a.status in OPEN and payload_of(a).get("line_id") == line_id:
            expire(world, a, world.clock.t, "The customer declined this work.")
    return done, kept


# --- Customer texts and authorization -----------------------------------------------------------


def send_message(world: World, event: Event, fx: Effects) -> dict[str, Any]:
    msg = world.messages.get(str(event.payload.get("message_id", "")))
    if msg is None:
        raise GovernanceError("unknown message")
    if msg.status != "draft":
        raise GovernanceError("this message was already sent")
    msg.status, msg.sent_at = "delivered", event.t
    msg.sent_by = str(event.payload.get("by", "Service advisor"))
    world.note(msg.ro_id, event.t, "message", f"Texted {msg.first_name}: “{msg.body}”", actor="advisor")
    _touch_ro(world, msg.ro_id, fx)
    return {"message_id": msg.id, "result": f"Texted {msg.first_name} ({msg.language.upper()})."}


def customer_replied(world: World, event: Event, fx: Effects) -> None:
    msg = world.messages.get(str(event.payload.get("message_id", "")))
    if msg is None:
        raise GovernanceError("unknown message")
    if msg.status != "delivered" or not msg.options:
        raise GovernanceError("this message isn't waiting for a reply")
    try:
        index = int(str(event.payload.get("option", "")))
        if index < 0:
            raise IndexError
        choice = msg.options[index]
    except (ValueError, IndexError) as exc:
        raise GovernanceError("pick one of the reply options") from exc
    msg.status, msg.reply, msg.reply_index, msg.replied_at = "replied", choice, index, event.t
    world.note(msg.ro_id, event.t, "message", f"{msg.first_name} replied: “{choice}”", actor="customer")
    for sent in world.actions.values():  # the office sees the answer on the text it sent
        if (
            sent.type == ActionType.CUSTOMER_MSG
            and sent.status == ActionStatus.EXECUTED
            and payload_of(sent).get("message_id") == msg.id
        ):
            sent.customer_reply = f"{msg.first_name} replied: “{choice}”"
    ro = world.repair_orders[msg.ro_id]
    fx.touch(ro)
    outcome, kind, ready = "", "", msg.ready_by
    if msg.intent == MessageIntent.ADDITIONAL_WORK and msg.line_id:
        outcome = authorize_line(
            world, ro, msg.line_id, approved=index == 0, t=event.t, fx=fx, who="Customer"
        )
        kind = "approved" if index == 0 else "declined"
    elif msg.intent == MessageIntent.DELAY and index == 0:
        outcome, kind = "Will wait for the new time.", "wait"
    elif msg.intent == MessageIntent.DELAY and index == 1:
        # With a loaner the customer isn't waiting at the store, so the job can move if it helps.
        ro.loaner, ro.waiter = True, False
        world.note(ro.id, event.t, "message", "Customer took a loaner car.", actor="customer")
        outcome = "Took a loaner car: reserve one at the rental desk. PartsPilot re-plans around it."
        kind = "loaner"
    elif msg.intent == MessageIntent.DELAY and index == 2:
        outcome = _reschedule(world, ro, event.t)
        kind, ready = ("visit" if ro.status == ROStatus.CANCELLED else "pickup"), ro.rescheduled_to
    if kind:
        reply = confirmation(world, ro, event.t, kind, ready)
        world.messages[reply.id] = reply
        world.note(ro.id, event.t, "message", f"Auto-reply to {msg.first_name}: “{reply.body}”")
    notify(
        world,
        msg.store_id,
        event.t,
        "customer",
        f"{msg.first_name} replied on RO {msg.ro_number}: {choice}",
        outcome,
        msg.ro_id,
    )


def _reschedule(world: World, ro: RepairOrder, t: Minute) -> str:
    """The customer asked to reschedule: pickup moves to tomorrow morning; a car that hasn't
    arrived yet comes tomorrow instead (and its time today frees up for others)."""
    store = world.stores[ro.store_id]
    tomorrow = 1440 + store.open_time + 60
    ro.rescheduled_to, ro.waiter = tomorrow, False
    if ro.status in (ROStatus.SCHEDULED, ROStatus.CHECKED_IN) and ro.start is not None and ro.start > t:
        ro.status = ROStatus.CANCELLED
        release_ro(world, ro.id)
        world.note(ro.id, t, "plan", f"Moved to tomorrow {clock(tomorrow - 1440)} at the customer's request.")
        return f"Moved the visit to tomorrow {clock(tomorrow - 1440)}. Its time today is free."
    ro.promise_time = tomorrow  # the customer chose a later pickup: not a broken promise
    world.note(ro.id, t, "plan", f"Customer moved pickup to tomorrow {clock(tomorrow - 1440)}.")
    return f"Pickup moved to tomorrow {clock(tomorrow - 1440)}. PartsPilot re-plans around it."


def record_authorization(world: World, event: Event, fx: Effects) -> None:
    """The customer answered by phone or at the counter; a person records it."""
    ro = world.repair_orders.get(str(event.payload.get("ro_id", "")))
    line_id = str(event.payload.get("line_id", ""))
    if ro is None or not any(ln.id == line_id for ln in ro.lines):
        raise GovernanceError("unknown line on this repair order")
    line = next(ln for ln in ro.lines if ln.id == line_id)
    if line.authorized:
        raise GovernanceError("the customer has already approved this work")
    approved = bool(event.payload.get("approved"))
    by = str(event.payload.get("by", "Service advisor"))
    how = str(event.payload.get("how", "by phone"))[:40]
    for m in world.messages.values():  # close any text that was waiting for this answer
        if m.line_id == line_id and m.ro_id == ro.id and m.status == "delivered":
            m.status, m.reply_index, m.replied_at = "replied", 0 if approved else 1, event.t
            m.reply = f"{'Approved' if approved else 'Declined'} {how} (recorded by {by})"
    world.note(
        ro.id,
        event.t,
        "authorization",
        f"{by} recorded the customer's {'approval' if approved else 'decline'} {how}.",
    )
    authorize_line(world, ro, line_id, approved=approved, t=event.t, fx=fx, who=by)


def authorize_line(
    world: World, ro: RepairOrder, line_id: str, approved: bool, t: int, fx: Effects, who: str
) -> str:
    line = next((ln for ln in ro.lines if ln.id == line_id), None)
    if line is None:
        return ""
    fx.touch(ro)
    if approved:
        line.authorized = True
        world.note(ro.id, t, "authorization", f"Approved: {line.description.lower()}.", actor="customer")
        tech = world.technicians.get(ro.tech_id or "")
        minutes = duration_minutes(line.flat_rate_hours, tech.efficiency if tech else 1.0)
        ready = all(
            lp.issued or reserved_for_line(world, ro.id, line.id, lp.part_no) >= lp.qty for lp in line.parts
        )
        if ro.status == ROStatus.IN_PROGRESS and ready:
            issue_line_parts(world, ro, line.id)
            line.status = LineStatus.IN_PROGRESS
            ro.end = max(ro.end or t, t) + minutes
        elif ro.status == ROStatus.WAITING_ON_PARTS and ro.resume_at is not None and ro.resume_at < t:
            shift = t - ro.resume_at  # the plan expected a yes earlier; the rest of the job moves with it
            ro.resume_at = t
            ro.end = (ro.end or t) + shift
        elif ro.status in (ROStatus.SCHEDULED, ROStatus.CHECKED_IN) and ro.end is not None:
            ro.end += minutes
        return "Approved. Carry on with the repair."
    cancelled, kept = cancel_sourcing(world, ro, line_id, fx)
    for rid in [r.id for r in world.reservations.values() if r.ro_id == ro.id and r.line_id == line_id]:
        world.reservations.pop(rid, None)
    ro.lines.remove(line)
    ro.declined.append(line.description)
    if line.op_code in IMMOBILIZING_OPS:
        ro.pinned = False
    detail = "; ".join([*cancelled, *kept])
    world.note(
        ro.id,
        t,
        "authorization",
        f"Declined: {line.description.lower()}; line removed."
        + (f" {detail[0].upper()}{detail[1:]}." if detail else ""),
        actor="customer",
    )
    if ro.status == ROStatus.WAITING_ON_PARTS and all(ln.authorized for ln in ro.lines) and _ready(world, ro):
        issue_line_parts(world, ro)
        ro.status = ROStatus.IN_PROGRESS
        for ln in ro.lines:
            if ln.status in (LineStatus.PENDING, LineStatus.WAITING_ON_PARTS):
                ln.status = LineStatus.IN_PROGRESS
        ro.resume_at = t
        ro.end = t + max(15, ro.stall_remaining or 15)
        open_work(world, ro, t)
        world.note(ro.id, t, "start", "Back to the rest of the work.")
    elif ro.status == ROStatus.IN_PROGRESS and ro.end is not None and ro.end < t:
        ro.end = t
    summary = "Declined. The line was removed"
    if cancelled:
        summary += f" and {len(cancelled)} sourcing step{'s' if len(cancelled) != 1 else ''} cancelled"
    if kept:
        summary += f"; couldn't stop: {'; '.join(kept)}"
    return summary + "."


def _ready(world: World, ro: RepairOrder) -> bool:
    return all(
        lp.issued or reserved_for_line(world, ro.id, ln.id, lp.part_no) >= lp.qty
        for ln in ro.lines
        for lp in ln.parts
    )


# --- Shelf counts ---------------------------------------------------------------------------------


def request_count(world: World, event: Event, fx: Effects) -> dict[str, Any]:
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
    if ro is not None:
        fx.touch(ro)
    return {"check_id": check.id, "result": f"Count task sent to the parts counter (bin {lot.bin})."}


def count_verified(world: World, event: Event, fx: Effects) -> list[Event]:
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
    _touch_ro(world, check.ro_id, fx)
    fx.stores.add(check.store_id)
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


# --- Policy ---------------------------------------------------------------------------------------


def update_policy(world: World, event: Event, fx: Effects) -> list[Event]:
    given = event.payload.get("policy")
    raw: dict[str, Any] = dict(given) if isinstance(given, dict) else {}
    before = world.policies[event.store_id]
    if raw.get("dispatch") is None:  # a client that only edits tier and rules keeps the dispatcher's
        raw["dispatch"] = before.dispatch.model_dump()
    try:
        policy = StorePolicy.model_validate({**raw, "store_id": event.store_id})
    except ValueError as exc:
        raise GovernanceError("that policy isn't valid") from exc
    ids = [r.id for r in policy.rules]
    if len(ids) != len(set(ids)):
        raise GovernanceError("each rule needs its own id")
    policy.updated_by = str(event.payload.get("by", "someone"))
    policy.updated_at = event.t
    for rule in policy.rules:
        rule.note = describe_rule(rule)  # the description always matches the limits
    world.policies[event.store_id] = policy
    fx.stores.add(event.store_id)
    changes = _policy_changes(before, policy) or ["no change"]
    record(
        world,
        event.t,
        policy.updated_by,
        "policy.updated",
        f"{world.stores[event.store_id].short_name} policy: {'; '.join(changes)}",
        store_id=event.store_id,
        data=policy.model_dump(),
    )
    return reassess_open(world, event.store_id, event.t)


def _policy_changes(before: StorePolicy, after: StorePolicy) -> list[str]:
    """What a policy edit changed, in words, for the audit log."""
    out: list[str] = []
    if before.tier != after.tier:
        out.append(f"autonomy {before.tier.value} → {after.tier.value}")
    b, a = before.dispatch, after.dispatch
    if b.mode != a.mode:
        out.append(f"dispatcher {b.mode} → {a.mode}")
    if b.max_moves != a.max_moves:
        out.append(f"dispatcher moves {b.max_moves} → {a.max_moves}")
    if b.protect_waiters != a.protect_waiters:
        out.append("waiting customers " + ("protected" if a.protect_waiters else "no longer protected"))
    if b.quiet_minutes != a.quiet_minutes:
        out.append(f"quiet period {b.quiet_minutes} → {a.quiet_minutes} min")
    old = {r.id: r for r in before.rules}
    new = {r.id: r for r in after.rules}
    for rid in old.keys() - new.keys():
        out.append(f"removed: {describe_rule(old[rid])}")
    for rid in new.keys() - old.keys():
        out.append(f"added: {describe_rule(new[rid])} ({new[rid].mode.value})")
    for rid in old.keys() & new.keys():
        o, n = old[rid], new[rid]
        if o.mode != n.mode:
            out.append(f"{describe_rule(n)}: {o.mode.value} → {n.mode.value}")
        elif describe_rule(o) != describe_rule(n):
            out.append(f"{describe_rule(o)} → {describe_rule(n).split(', ', 1)[-1]}")
    if [r.id for r in before.rules if r.id in new] != [r.id for r in after.rules if r.id in old]:
        out.append("rules reordered")
    return out


def _late_notice(world: World, change: PlanChange, t: int) -> list[Event]:
    """A plan that moves a customer's job past its promise drafts the delay text, so the person
    approving it can tell them (loaner, reschedule or wait), unless they already know this time."""
    ro = world.repair_orders.get(change.ro_id)
    after = change.after
    if ro is None or ro.is_flex or after is None or ro.customer_id not in world.customers:
        return []
    if after.end <= ro.promise_time or ro.status in (ROStatus.DONE, ROStatus.CANCELLED):
        return []
    told = [
        m
        for m in world.messages.values()
        if m.ro_id == ro.id
        and m.intent == MessageIntent.DELAY
        and m.status != "draft"
        and (m.ready_by or 0) >= after.end
    ]
    if told:
        return []
    key = f"msg:delay:{ro.id}"
    for old in world.actions.values():
        if old.dedupe_key == key and old.status in OPEN:
            expire(world, old, t, "A newer plan changed the time again.")
    action = message_action(
        world,
        ro,
        MessageIntent.DELAY,
        t,
        f"Tell {world.customers[ro.customer_id].first_name} RO {ro.number} will be ready by "
        f"{clock(after.end)} (promised {clock(ro.promise_time)})",
        "The new plan finishes this job after the time we promised.",
        ready=after.end,
    )
    events = propose(world, action, t)
    notify(
        world,
        ro.store_id,
        t,
        "customer",
        f"RO {ro.number} will miss its {clock(ro.promise_time)} promise",
        f"The plan finishes it at {clock(after.end)}. A text with the customer's options is drafted.",
        ro_id=ro.id,
        action_id=action.id,
    )
    return events


def late_part_notice(world: World, inbound_id: str, t: Minute) -> list[Event]:
    """A supplier's new delivery time makes a customer's job miss its promise: draft the delay
    text with the new times (their options: wait, loaner, reschedule) and say so. The live
    dispatcher calls this; faster sources show on the repair order."""
    inbound = world.inbound.get(inbound_id)
    if inbound is None or not inbound.ro_id:
        return []
    ro = world.repair_orders.get(inbound.ro_id)
    if ro is None or ro.is_flex or ro.customer_id not in world.customers:
        return []
    if ro.status in (ROStatus.DONE, ROStatus.CANCELLED, ROStatus.NO_SHOW):
        return []
    hit = next(
        (
            (ln, lp)
            for ln in ro.lines
            for lp in ln.parts
            if not lp.issued and (lp.inbound_id == inbound.id or lp.part_no == inbound.part_no)
        ),
        None,
    )
    if hit is None or not hit[0].authorized:
        return []
    line, lp = hit
    ready = delay_impact(world, ro, line, inbound.eta_p80, t).finish
    if ready <= ro.promise_time:
        return []
    told = any(
        m.ro_id == ro.id
        and m.intent == MessageIntent.DELAY
        and m.status != "draft"
        and (m.ready_by or 0) >= ready
        for m in world.messages.values()
    )
    key = f"msg:delay:{ro.id}"
    drafted = any(
        a.dedupe_key == key
        and a.status in OPEN
        and (m := world.messages.get(str(payload_of(a).get("message_id", "")))) is not None
        and m.ready_by == ready
        for a in world.actions.values()
    )
    if told or drafted:
        return []
    for old in world.actions.values():
        if old.dedupe_key == key and old.status in OPEN:
            expire(world, old, t, "The part's delivery time changed again.")
    part = world.parts[inbound.part_no].description
    first = world.customers[ro.customer_id].first_name
    action = message_action(
        world,
        ro,
        MessageIntent.DELAY,
        t,
        f"Tell {first} RO {ro.number} will be ready by {clock(ready)} (promised {clock(ro.promise_time)})",
        f"The {part.lower()} now arrives {clock(inbound.eta_p80)}, too late for the promise.",
        part_class=lp.part_class,
        part_desc=part,
        arrives=inbound.eta_p80,
        ready=ready,
    )
    events = propose(world, action, t)
    notify(
        world,
        ro.store_id,
        t,
        "customer",
        f"RO {ro.number} will miss its {clock(ro.promise_time)} promise",
        f"The {part.lower()} now arrives {clock(inbound.eta_p80)}. A text with the customer's options is "
        "drafted, and the repair order shows any faster source.",
        ro_id=ro.id,
        action_id=action.id,
    )
    return events


def schedule_messages(world: World, plan_id: str, plan_changes: list[PlanChange], t: int) -> list[Event]:
    """After a re-plan: tell waiting customers whose job was pulled 15+ minutes earlier, and draft a
    delay text for any customer whose job now finishes after its promise (with their options)."""
    store_ids = {
        world.repair_orders[c.ro_id].store_id for c in plan_changes if c.ro_id in world.repair_orders
    }
    if any(world.policies[s].tier == AutonomyTier.ADVISE for s in store_ids):
        return []
    events: list[Event] = []
    for change in plan_changes:
        events += _late_notice(world, change, t)
    for change in plan_changes:
        ro = world.repair_orders.get(change.ro_id)
        if ro is None or not ro.waiter or change.before is None or change.after is None:
            continue
        if change.before.start - change.after.start < 15 or ro.status not in (
            ROStatus.SCHEDULED,
            ROStatus.CHECKED_IN,
        ):
            continue
        key = f"msg:schedule_change:{ro.id}"
        for old in world.actions.values():
            if old.dedupe_key == key and old.status in OPEN:
                expire(world, old, t, "A newer plan changed the time again.")
        action = message_action(
            world,
            ro,
            MessageIntent.SCHEDULE_CHANGE,
            t,
            f"Tell {world.customers[ro.customer_id].first_name} RO {ro.number} can start "
            f"{clock(change.after.start)}",
            "The plan pulled a waiting customer's job forward.",
            extra={"plan_id": plan_id, "start": change.after.start},
            start=change.after.start,
            old=change.before.start,
            ready=change.after.end,
        )
        events += propose(world, action, t)
    return events
