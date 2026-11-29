"""Event handlers: how the world reacts to each ARC event, plus time-driven job progression.

`ingest` is the single entry point for both the simulator and a real ARC event stream: advance the
clock, apply the event, re-run detection for affected stores, publish one live delta.
"""

from __future__ import annotations

import random
from dataclasses import dataclass
from typing import Any

from app.data.catalog import IMMOBILIZING_OPS, OP_CODES
from app.data.ro_factory import ROSpec, ro_from_spec
from app.domain.events import Event, EventType
from app.domain.insight import Checkpoint
from app.domain.models import (
    ActionStatus,
    ActionType,
    InboundStatus,
    InventoryLot,
    LineStatus,
    Minute,
    PayType,
    RepairOrder,
    Reservation,
    ROLine,
    ROStatus,
)
from app.domain.sourcing import SourceOption, TransferStatus
from app.domain.ws import WsDelta
from app.engine.actions import autopilot, human_sourcing, notify
from app.engine.audit import record
from app.engine.detector import OPEN_STATUSES, evaluate_store
from app.engine.eligibility import duration_minutes
from app.engine.fitment import bom_for
from app.engine.negotiation import (
    NegotiationError,
    approve_transfer,
    decline_transfer,
    progress_transfers,
    request_transfer,
)
from app.engine.optimizer.planner import PlanError, apply_plan
from app.engine.ordering import OrderError, place_order, use_superseded
from app.engine.reservations import HOLDING, issue_line_parts, release_ro, reserve_ro, reserved_for_line
from app.engine.sourcing import find_sources, in_flight
from app.sim import governance_handlers as gov
from app.sim.effects import Effects
from app.sim.world import World
from app.time_fmt import clock


class EventError(ValueError):
    """The event can't be applied to the current world (bad reference or state)."""


def _ro(world: World, payload: dict[str, object]) -> RepairOrder:
    ro_id, number = payload.get("ro_id"), payload.get("ro_no")
    ro = world.repair_orders.get(str(ro_id)) if ro_id else world.ro_by_number(str(number)) if number else None
    if ro is None:
        raise EventError(f"unknown repair order {ro_id or number}")
    return ro


def _parts_ready(world: World, ro: RepairOrder, authorized_only: bool = False) -> bool:
    for line in ro.lines:
        if authorized_only and not line.authorized:
            continue  # waiting for the customer's yes doesn't hold up the rest of the job
        for lp in line.parts:
            if lp.issued:
                continue
            if reserved_for_line(world, ro.id, line.id, lp.part_no) < lp.qty:
                return False
    return True


def _authorized(world: World, ro: RepairOrder, t: Minute, fx: Effects, what: str = "Parts are here") -> bool:
    """Customer-pay work found after write-up can't go ahead until the customer says yes."""
    pending = [ln for ln in ro.lines if not ln.authorized]
    if not pending:
        return True
    key = f"authorization_wait:{pending[0].id}:{what}"
    if key not in world.flags:
        world.flags.add(key)
        world.note(
            ro.id,
            t,
            "authorization_wait",
            f"{what}; waiting for the customer to approve the {pending[0].description.lower()}.",
        )
        fx.touch(ro)
    return False


def _stall(world: World, ro: RepairOrder, t: Minute, fx: Effects, text: str) -> None:
    ro.status = ROStatus.WAITING_ON_PARTS
    ro.stalled_at = t
    ro.stall_remaining = max(0, (ro.end or t) - t) if ro.end is not None else None
    world.note(ro.id, t, "stall", text)
    fx.touch(ro, Checkpoint.STALL)
    bay = world.bays.get(ro.bay_id or "")
    notify(
        world,
        ro.store_id,
        t,
        "stall",
        f"RO {ro.number} stalled{' in ' + bay.name if bay else ''}",
        text,
        ro.id,
    )


def _start_job(world: World, ro: RepairOrder, t: Minute, fx: Effects) -> None:
    if ro.status not in (ROStatus.SCHEDULED, ROStatus.CHECKED_IN):
        return
    if ro.opened_at is None:
        ro.opened_at = min(t, ro.arrival_time)
    reserve_ro(world, ro, t)
    if not _parts_ready(world, ro, authorized_only=True):
        _stall(world, ro, t, fx, "Job couldn't start: parts not on the shelf.")  # the classic stall
        return
    issue_line_parts(world, ro)  # skips work the customer hasn't approved yet
    ro.status = ROStatus.IN_PROGRESS
    for line in ro.lines:
        if line.status == LineStatus.PENDING and line.authorized:
            line.status = LineStatus.IN_PROGRESS
    world.note(ro.id, t, "start", "Work started.")
    fx.touch(ro)


def _complete_job(world: World, ro: RepairOrder, t: Minute, fx: Effects) -> None:
    ro.status = ROStatus.DONE
    for line in ro.lines:
        line.status = LineStatus.DONE
    release_ro(world, ro.id)
    world.note(ro.id, t, "done", "Work complete.")
    fx.touch(ro)


def advance_to(
    world: World, t: Minute, emit: bool = True, fx: Effects | None = None, force: bool = False
) -> Effects:
    """Move the shop forward to time t: check-ins, job starts and finishes, deliveries.

    `force` re-checks what is due right now (a decision can make a waiting job ready this minute)."""
    fx = fx or Effects()
    if t <= world.clock.t and world.events and not force:
        return fx
    fx.stores |= _progress_transfers(world, t, fx)
    for inbound in sorted(world.inbound.values(), key=lambda i: i.eta_p50):
        if inbound.status in (InboundStatus.ORDERED, InboundStatus.IN_TRANSIT) and inbound.eta_p50 <= t:
            _receive(world, inbound.id, inbound.eta_p50, fx)
    for ro in sorted(world.repair_orders.values(), key=lambda r: (r.start or 9999, r.arrival_time)):
        if ro.status == ROStatus.SCHEDULED and ro.arrival_time <= t and not ro.is_flex:
            ro.status = ROStatus.CHECKED_IN
            if ro.opened_at is None:
                ro.opened_at = ro.arrival_time
            reserve_ro(world, ro, ro.arrival_time)
            world.note(ro.id, ro.arrival_time, "write_up", "Checked in and written up.")
            fx.touch(ro, Checkpoint.WRITE_UP)
        if ro.start is not None and ro.start <= t and ro.status in (ROStatus.SCHEDULED, ROStatus.CHECKED_IN):
            _start_job(world, ro, ro.start, fx)
        if (
            ro.status == ROStatus.WAITING_ON_PARTS
            and ro.resume_at is not None
            and ro.resume_at <= t
            and _parts_ready(world, ro)
            and _authorized(world, ro, ro.resume_at, fx)
        ):
            issue_line_parts(world, ro)
            ro.status = ROStatus.IN_PROGRESS
            for line in ro.lines:
                if line.status in (LineStatus.PENDING, LineStatus.WAITING_ON_PARTS):
                    line.status = LineStatus.IN_PROGRESS
            tech = world.technicians.get(ro.tech_id or "")
            world.note(ro.id, ro.resume_at, "start", f"Work resumed{' by ' + tech.name if tech else ''}.")
            fx.touch(ro)
        if (
            ro.end is not None
            and ro.end <= t
            and ro.status == ROStatus.IN_PROGRESS
            and _authorized(world, ro, ro.end, fx, "The rest of the work is done")
        ):
            _complete_job(world, ro, ro.end, fx)
    fx.stores |= _progress_transfers(world, t, fx)
    world.clock.t = max(world.clock.t, t)
    return fx


def _progress_transfers(world: World, t: Minute, fx: Effects) -> set[str]:
    before = {x.id: x.status for x in world.transfers.values()}
    touched = progress_transfers(world, t)
    fx.transfers |= {x.id for x in world.transfers.values() if before.get(x.id) != x.status}
    return touched


def _receive(world: World, inbound_id: str, t: Minute, fx: Effects) -> None:
    inbound = world.inbound.get(inbound_id)
    if inbound is None:
        raise EventError(f"unknown inbound {inbound_id}")
    if inbound.status == InboundStatus.RECEIVED:
        return
    inbound.status = InboundStatus.RECEIVED
    lot = world.inventory.get((inbound.store_id, inbound.part_no))
    if lot is None:
        lot = InventoryLot(store_id=inbound.store_id, part_no=inbound.part_no, bin="RCV-01", on_hand=0)
        world.inventory[(inbound.store_id, inbound.part_no)] = lot
    lot.on_hand += inbound.qty
    fx.stores.add(inbound.store_id)
    if inbound.ro_id and (ro := world.repair_orders.get(inbound.ro_id)) is not None:
        for line in ro.lines:
            for lp in line.parts:
                if lp.inbound_id == inbound.id:
                    lp.inbound_id = None
                    if ro.status not in HOLDING:
                        continue  # the job is finished or gone: the part simply goes on the shelf
                    rid = world.next_id("rsv")
                    world.reservations[rid] = Reservation(
                        id=rid,
                        store_id=ro.store_id,
                        part_no=lp.part_no,
                        qty=lp.qty,
                        ro_id=ro.id,
                        line_id=line.id,
                        need_by=t,
                        created_at=t,
                    )
                    lp.reserved_qty = lp.qty
        source = world.stores[inbound.source_id].short_name if inbound.source_id in world.stores else None
        what = (
            f"Transfer from {source} received"
            if source
            else f"Special-order part received ({inbound.part_no})"
        )
        world.note(ro.id, t, "parts", f"{what}.")
        resumable = ro.status == ROStatus.WAITING_ON_PARTS and _parts_ready(world, ro)
        if resumable:
            world.note(ro.id, t, "parts", "Parts arrived. Ready to resume.")
            if ro.resume_at is not None and ro.resume_at < t:
                shift = t - ro.resume_at  # it came later than the plan assumed; the rest moves with it
                ro.resume_at = t
                ro.end = (ro.end or t) + shift
        if ro.status in HOLDING:
            desc = (
                world.parts[inbound.part_no].description
                if inbound.part_no in world.parts
                else inbound.part_no
            )
            notify(
                world,
                ro.store_id,
                t,
                "arrival",
                f"{desc} arrived for RO {ro.number}",
                "Ready to resume." if resumable else f"{what}.",
                ro.id,
            )
        fx.touch(ro)
    # Fresh stock goes to whoever is waiting, earliest need first.
    waiting = [ro for ro in world.ros_for(inbound.store_id) if ro.status in OPEN_STATUSES]
    for ro in sorted(waiting, key=lambda r: r.start or r.arrival_time):
        before = sum(lp.reserved_qty for ln in ro.lines for lp in ln.parts)
        reserve_ro(world, ro, t)
        if sum(lp.reserved_qty for ln in ro.lines for lp in ln.parts) != before:
            fx.touch(ro)
            if ro.status == ROStatus.WAITING_ON_PARTS and _parts_ready(world, ro):
                world.note(ro.id, t, "parts", "Parts arrived. Ready to resume.")


def _book(world: World, event: Event, fx: Effects) -> None:
    payload = dict(event.payload)
    channel = str(payload.pop("channel", "online"))
    spec = ROSpec.model_validate({**payload, "channel": channel})
    if world.ro_by_number(spec.ro) is not None:
        raise EventError(f"RO {spec.ro} already exists")
    ro = ro_from_spec(world, event.store_id, spec, random.Random(f"{world.seed}-{spec.ro}"))
    ro.booked_at = event.t
    if event.type == EventType.WALK_IN:
        ro.opened_at = event.t
        ro.channel = "walk-in"
    notes = reserve_ro(world, ro, event.t)
    when = f" for {clock(ro.start)}" if ro.start is not None else ""
    world.note(ro.id, event.t, "booking", f"Booked {channel}{when}.", actor="customer")
    for n in notes:
        world.note(ro.id, event.t, "reserve", n)
    fx.touch(ro, Checkpoint.BOOKING)


def _next_line_id(ro: RepairOrder) -> str:
    """Line ids only ever go up, so a declined line's id is never reused."""
    used = {ln.id for ln in ro.lines}
    n = len(ro.lines) + len(ro.declined) + 1
    while f"{ro.id}-l{n}" in used:
        n += 1
    return f"{ro.id}-l{n}"


def _add_line(world: World, event: Event, fx: Effects) -> None:
    ro = _ro(world, event.payload)
    if ro.status not in HOLDING:
        raise EventError(f"RO {ro.number} is {ro.status.value.replace('_', ' ')}")
    code = str(event.payload.get("op", ""))
    if code not in OP_CODES:
        raise EventError(f"unknown op code {code}")
    vehicle = world.vehicles[ro.vehicle_vin]
    op = OP_CODES[code]
    # Customer-pay work found after write-up needs the customer's yes (unless they gave it on the spot).
    needs_ok = ro.pay_type == PayType.CUSTOMER and not event.payload.get("authorized")
    line = ROLine(
        id=_next_line_id(ro),
        op_code=code,
        description=op.description,
        flat_rate_hours=op.flat_rate_hours,
        parts=bom_for(world, code, vehicle),
        added_mid_repair=True,
        added_at=event.t,
        authorized=not needs_ok,
    )
    ro.lines.append(line)
    note = str(event.payload.get("note", ""))
    tech = world.technicians.get(str(event.payload.get("found_by", ro.tech_id or "")))
    who = tech.name if tech else "Technician"
    world.note(
        ro.id, event.t, "finding", f"{who} added {op.description.lower()}. {note}".strip(), actor="technician"
    )
    reserve_ro(world, ro, event.t)
    in_bay = ro.status == ROStatus.IN_PROGRESS
    parts_here = all(reserved_for_line(world, ro.id, line.id, lp.part_no) >= lp.qty for lp in line.parts)
    if not parts_here:
        line.status = LineStatus.WAITING_ON_PARTS
        if in_bay:
            ro.pinned = code in IMMOBILIZING_OPS
            pinned = " The vehicle can't leave the lift." if ro.pinned else ""
            _stall(world, ro, event.t, fx, f"Work stopped: parts for the new line aren't here.{pinned}")
        else:
            fx.touch(ro, Checkpoint.WRITE_UP)
        return
    minutes = (
        duration_minutes(op.flat_rate_hours, world.technicians[ro.tech_id].efficiency) if ro.tech_id else 0
    )
    if not line.authorized:
        line.status = LineStatus.PENDING  # parts are held; the work waits for the customer's answer
    elif in_bay:
        issue_line_parts(world, ro, line.id)
        line.status = LineStatus.IN_PROGRESS
        if ro.end is not None:
            ro.end = max(ro.end, event.t) + minutes
    else:
        line.status = LineStatus.PENDING
        if ro.end is not None:
            ro.end += minutes
    fx.touch(ro, Checkpoint.MONITOR)


def _option(world: World, event: Event) -> tuple[RepairOrder, str, SourceOption]:
    """Re-derive the option server-side: never trust prices or ETAs sent by a client."""
    ro = _ro(world, event.payload)
    line_id, part_no, option_id = (str(event.payload.get(k, "")) for k in ("line_id", "part_no", "option_id"))
    if not any(ln.id == line_id and any(lp.part_no == part_no for lp in ln.parts) for ln in ro.lines):
        raise EventError("unknown line or part on this repair order")
    result = find_sources(world, ro, line_id, part_no, event.t)
    option = next((o for o in result.options if o.id == option_id), None)
    if option is None:
        raise EventError("that source is no longer available; refresh the options")
    if not option.allowed:
        raise EventError(option.blocked_reason or "that source isn't allowed for this repair")
    return ro, line_id, option


def _source(world: World, event: Event, fx: Effects) -> dict[str, Any]:
    by = str(event.payload.get("by", "PartsPilot"))
    ro, line_id, option = _option(world, event)
    busy = in_flight(world, ro.id, line_id, str(event.payload.get("part_no", "")))
    if busy is not None:
        raise EventError(f"already being sourced. {busy}")
    created: dict[str, Any] = {}
    try:
        if option.method == "superseded":
            use_superseded(world, ro, event.t, by)
            created["result"] = "Reserved the superseded part on the shelf."
        elif option.method in ("shuttle", "hot_shot", "courier"):
            xfer = request_transfer(world, ro, line_id, option, event.t, by)
            fx.transfers.add(xfer.id)
            fx.stores.add(xfer.from_store)
            world.note(
                ro.id,
                event.t,
                "transfer",
                f"{by} requested {xfer.qty_requested} × {xfer.part_no} from "
                f"{world.stores[xfer.from_store].short_name}: {xfer.status.value}.",
            )
            created["transfer_id"] = xfer.id
            created["result"] = (
                xfer.messages[-1].text if xfer.messages else f"Requested from {option.source_name}."
            )
            _tell_supplier(world, xfer, event.t)
        else:
            po = place_order(world, ro, line_id, option, event.t, by)
            created["po_id"] = po.id
            created["result"] = f"Ordered from {po.vendor_name}."
    except (NegotiationError, OrderError) as exc:
        raise EventError(str(exc)) from exc
    fx.touch(ro, Checkpoint.MONITOR)
    return created


def _tell_supplier(world: World, xfer: Any, t: Minute) -> None:
    to = world.stores[xfer.to_store].short_name
    what = f"{xfer.qty or xfer.qty_requested} × {xfer.description.lower()}"
    if xfer.status == TransferStatus.PENDING_APPROVAL:
        agent = next((m.text for m in reversed(xfer.messages) if m.store_id == xfer.from_store), "")
        notify(
            world,
            xfer.from_store,
            t,
            "transfer",
            f"{to} asks for {what} (RO {xfer.ro_number})",
            f"Your PartsPilot: {agent}" if agent else "Waiting for your approval on the Parts Desk.",
        )
    elif xfer.status == TransferStatus.APPROVED:
        notify(
            world,
            xfer.from_store,
            t,
            "transfer",
            f"Sending {what} to {to}",
            f"Approved within your sharing limits. Leaves {clock(xfer.dispatch_at)}.",
        )


def _outcome_to_requester(world: World, xfer: Any, t: Minute, approved: bool, note: str) -> None:
    supplier = world.stores[xfer.from_store].short_name
    for a in world.actions.values():
        if a.type == ActionType.TRANSFER_REQUEST and a.undo.get("transfer_id") == xfer.id:
            a.result = (
                f"{supplier} approved: {xfer.qty} on the way by {clock(xfer.ready_p80)}."
                if approved
                else f"{supplier} declined{': ' + note.rstrip('.') if note else ''}. "
                "PartsPilot will look elsewhere."
            )
    title = (
        f"{supplier} approved {xfer.qty} × {xfer.description.lower()} for RO {xfer.ro_number}"
        if approved
        else f"{supplier} declined the {xfer.description.lower()} for RO {xfer.ro_number}"
    )
    body = f"Arrives by {clock(xfer.ready_p80)}." if approved else (note or "PartsPilot will look elsewhere.")
    notify(world, xfer.to_store, t, "transfer", title, body, xfer.ro_id)


def _decide(world: World, event: Event, fx: Effects) -> None:
    xfer = world.transfers.get(str(event.payload.get("transfer_id", "")))
    if xfer is None:
        raise EventError("unknown transfer")
    by = str(event.payload.get("by", "Parts manager"))
    try:
        if event.payload.get("decision") == "approve":
            approve_transfer(world, xfer, event.t, by)
        elif event.payload.get("decision") == "decline":
            decline_transfer(world, xfer, event.t, by, str(event.payload.get("note", "")))
        else:
            raise EventError("decision must be approve or decline")
    except NegotiationError as exc:
        raise EventError(str(exc)) from exc
    approved = xfer.status != TransferStatus.DECLINED
    _outcome_to_requester(world, xfer, event.t, approved, str(event.payload.get("note", ""))[:200])
    fx.transfers.add(xfer.id)
    fx.stores |= {xfer.from_store, xfer.to_store}
    fx.touch(world.repair_orders[xfer.ro_id])


def _slot(ro: RepairOrder) -> dict[str, Any]:
    return {
        "ro_id": ro.id,
        "tech_id": ro.tech_id,
        "bay_id": ro.bay_id,
        "start": ro.start,
        "end": ro.end,
        "resume_at": ro.resume_at,
    }


def _apply_plan(world: World, event: Event, fx: Effects) -> dict[str, Any]:
    plan = world.plans.get(str(event.payload.get("plan_id", "")))
    if plan is None:
        raise EventError("unknown plan")
    by = str(event.payload.get("by", "Service manager"))
    touched = sorted({a.ro_id for a in plan.assignments} | {c.ro_id for c in plan.diff})
    previous = [_slot(world.repair_orders[i]) for i in touched if i in world.repair_orders]
    try:
        todo = apply_plan(world, plan, event.t, by)
    except PlanError as exc:
        raise EventError(str(exc)) from exc
    applied = [_slot(world.repair_orders[i]) for i in touched if i in world.repair_orders]
    # The plan's sourcing choices go through governance like any other pick: block rules still bind,
    # each one gets its own reversible action, and undoing the plan can cancel them.
    follow_ups: list[Event] = []
    source_actions: list[str] = []
    for ro_id, line_id, part_no, option_id in todo:
        ro = world.repair_orders.get(ro_id)
        if ro is None:
            continue
        try:
            action, events = human_sourcing(
                world, ro, line_id, part_no, option_id, f"{by} (via plan)", event.t
            )
        except ValueError as exc:
            world.note(ro_id, event.t, "plan", f"Couldn't source as planned: {exc}")
            continue
        if not events:
            world.note(ro_id, event.t, "plan", f"Not sourced as planned: {action.result}")
            continue
        source_actions.append(action.id)
        follow_ups += events
    fx.stores.add(plan.store_id)
    fx.ros |= set(touched)
    moved = [c for c in plan.diff if c.kind != "source"]
    return {
        "plan_id": plan.id,
        "previous": previous,
        "applied": applied,
        "source_actions": source_actions,
        "result": f"Plan applied: {len(moved)} change{'s' if len(moved) != 1 else ''}.",
        "follow_ups": follow_ups + gov.schedule_messages(world, plan.id, plan.diff, event.t),
    }


def _apply(world: World, event: Event, fx: Effects) -> dict[str, Any]:
    """Apply one event. Returns what it created (for undo) and any follow-up events to run."""
    p = event.payload
    match event.type:
        case EventType.APPOINTMENT_BOOKED | EventType.WALK_IN:
            _book(world, event, fx)
        case EventType.RO_OPENED:
            ro = _ro(world, p)
            if ro.status == ROStatus.SCHEDULED:
                ro.status = ROStatus.CHECKED_IN
            ro.opened_at = ro.opened_at or event.t
            reserve_ro(world, ro, event.t)
            world.note(ro.id, event.t, "write_up", "Written up.")
            fx.touch(ro, Checkpoint.WRITE_UP)
        case EventType.RO_LINE_ADDED:
            _add_line(world, event, fx)
        case EventType.JOB_STARTED:
            _start_job(world, _ro(world, p), event.t, fx)
        case EventType.JOB_COMPLETED:
            _complete_job(world, _ro(world, p), event.t, fx)
        case EventType.NO_SHOW:
            ro = _ro(world, p)
            ro.status = ROStatus.NO_SHOW
            release_ro(world, ro.id)
            world.note(ro.id, event.t, "no_show", "Customer didn't arrive.")
            fx.touch(ro)
        case EventType.PART_RECEIVED:
            _receive(world, str(p.get("inbound_id", "")), event.t, fx)
        case EventType.VENDOR_ETA_CHANGED:
            inbound = world.inbound.get(str(p.get("inbound_id", "")))
            if inbound is None:
                raise EventError("unknown inbound")
            p50, p80 = p.get("eta_p50"), p.get("eta_p80")
            inbound.eta_p50 = int(p50) if isinstance(p50, int | float | str) else inbound.eta_p50
            inbound.eta_p80 = (
                int(p80) if isinstance(p80, int | float | str) else max(inbound.eta_p80, inbound.eta_p50 + 20)
            )
            fx.stores.add(inbound.store_id)
        case EventType.PICK_SHORT:
            store_id, part_no = event.store_id, str(p.get("part_no", ""))
            lot = world.inventory.get((store_id, part_no))
            if lot is None:
                raise EventError("unknown inventory lot")
            missing = int(str(p.get("missing", 1)))
            lot.on_hand = max(0, lot.on_hand - missing)
            lot.adjustment_rate = min(0.5, lot.adjustment_rate + 0.05)
            lot.last_cycle_count_days = 0
            # The phantom units were already promised to someone; re-run reservations honestly.
            for r in [
                r for r in world.reservations.values() if r.store_id == store_id and r.part_no == part_no
            ]:
                world.reservations.pop(r.id, None)
            for ro in world.ros_for(store_id):
                if ro.status in OPEN_STATUSES:
                    for line in ro.lines:
                        for lp in line.parts:
                            if lp.part_no == part_no and not lp.issued:
                                lp.reserved_qty = 0
                    reserve_ro(world, ro, event.t)
            fx.stores.add(store_id)
        case EventType.TECH_UNAVAILABLE:
            tech = world.technicians.get(str(p.get("technician_id", "")))
            if tech is None:
                raise EventError("unknown technician")
            tech.available = False
            fx.stores.add(tech.store_id)
        case EventType.TRANSFER_REQUESTED | EventType.PURCHASE_ORDER_PLACED | EventType.SUPERSEDED_RESERVED:
            return _source(world, event, fx)
        case EventType.TRANSFER_DECIDED:
            _decide(world, event, fx)
        case EventType.PLAN_APPLIED:
            return _apply_plan(world, event, fx)
        case EventType.ACTION_DECIDED:
            return {"follow_ups": gov.decide_action(world, event, lambda sub: _apply(world, sub, fx), fx)}
        case EventType.ACTION_UNDONE:
            gov.undo_action(world, event, fx)
        case EventType.CUSTOMER_MESSAGE_SENT:
            return gov.send_message(world, event, fx)
        case EventType.CUSTOMER_REPLIED:
            gov.customer_replied(world, event, fx)
        case EventType.AUTHORIZATION_RECORDED:
            gov.record_authorization(world, event, fx)
        case EventType.COUNT_REQUESTED:
            fx.stores.add(event.store_id)
            return gov.request_count(world, event, fx)
        case EventType.COUNT_VERIFIED:
            return {"follow_ups": gov.count_verified(world, event, fx)}
        case EventType.POLICY_UPDATED:
            return {"follow_ups": gov.update_policy(world, event, fx)}
        case _:
            fx.stores.add(event.store_id)
    return {}


def evaluate_all(world: World, now: Minute) -> None:
    for store_id in world.stores:
        evaluate_store(world, store_id, now)


SELF_AUDITED = {EventType.ACTION_DECIDED, EventType.ACTION_UNDONE, EventType.POLICY_UPDATED}
MAX_ROUNDS = 6  # autopilot follow-ups settle in one or two rounds; this only bounds a runaway loop


def _event_ro(world: World, event: Event) -> RepairOrder | None:
    """The repair order an event is about, however the event refers to it."""
    p = event.payload
    if p.get("ro_id") and (ro := world.repair_orders.get(str(p["ro_id"]))) is not None:
        return ro
    if p.get("ro_no") and (ro := world.ro_by_number(str(p["ro_no"]))) is not None:
        return ro
    if p.get("ro") and (ro := world.ro_by_number(str(p["ro"]))) is not None:
        return ro
    for key, table in (
        ("message_id", world.messages),
        ("check_id", world.shelf_checks),
        ("action_id", world.actions),
        ("transfer_id", world.transfers),
    ):
        ref = table.get(str(p.get(key, ""))) if p.get(key) else None
        if ref is not None and getattr(ref, "ro_id", None):
            return world.repair_orders.get(str(ref.ro_id))
    return None


def _describe(world: World, event: Event, ro: RepairOrder | None) -> str:
    p = event.payload
    on = f" · RO {ro.number}" if ro else ""
    what = event.type.value.replace("_", " ").capitalize()
    extra = next((str(p[k]) for k in ("op", "part_no", "inbound_id", "technician_id") if p.get(k)), "")
    if event.type == EventType.CUSTOMER_REPLIED and (msg := world.messages.get(str(p.get("message_id", "")))):
        extra = f"“{msg.reply}”" if msg.reply else ""
    return f"{what}{on}{' · ' + extra if extra else ''}"


def _audit(world: World, event: Event) -> None:
    if event.type in SELF_AUDITED:
        return
    actor = str(
        event.payload.get("by")
        or {"agent": "PartsPilot", "arc": "Tekion ARC", "sim": "Tekion ARC"}.get(event.source, "Staff")
    )
    ro = _event_ro(world, event)
    record(
        world,
        event.t,
        actor,
        f"event.{event.type.value.lower()}",
        _describe(world, event, ro),
        store_id=event.store_id,
        ro_id=ro.id if ro else None,
        data=event.payload,
    )


@dataclass
class _Seen:
    actions: dict[str, tuple[object, ...]]
    messages: dict[str, tuple[str, str]]
    checks: dict[str, str]
    notifications: dict[str, bool]
    policies: dict[str, int]

    @staticmethod
    def action_key(a: Any) -> tuple[object, ...]:
        return (a.status.value, a.result, a.reversible, a.policy.reason if a.policy else "", a.preview)

    @classmethod
    def of(cls, world: World) -> _Seen:
        return cls(
            actions={a.id: cls.action_key(a) for a in world.actions.values()},
            messages={m.id: (m.status, m.body) for m in world.messages.values()},
            checks={c.id: c.status for c in world.shelf_checks.values()},
            notifications={n.id: n.read for n in world.notifications},
            policies={k: id(v) for k, v in world.policies.items()},
        )


def _settle(world: World, first: list[Event], fx: Effects, strict: Event | None, changed: set[str]) -> None:
    """Run events, then let the autopilot react, until nothing new happens. Collects changed RO ids."""
    pending = list(first)
    for _ in range(MAX_ROUNDS):
        if not pending:
            break
        follow: list[Event] = []
        for ev in pending:
            ev.t = max(ev.t, world.clock.t)
            try:
                out = _apply(world, ev, fx)
            except (EventError, gov.GovernanceError, PlanError, ValueError) as exc:
                if ev is strict:
                    raise EventError(str(exc)) from exc
                continue  # an autopilot step that no longer applies; its action already says why
            world.version += 1
            world.events.append(ev)
            _audit(world, ev)
            world.publish_event(ev)
            follow += out.get("follow_ups", [])
        advance_to(world, world.clock.t, fx=fx, force=True)  # whatever just became possible starts now
        for store_id in fx.stores or {first[0].store_id}:
            changed.update(evaluate_store(world, store_id, world.clock.t, fx.checkpoints))
        fx.checkpoints.clear()
        pending = follow + autopilot(world, fx.stores or {first[0].store_id}, world.clock.t)
    for ev in pending:  # a runaway chain: whatever didn't get to run waits for a person instead
        action = world.actions.get(str(ev.payload.get("action_id", "")))
        if (
            ev.type == EventType.ACTION_DECIDED
            and action is not None
            and action.status == ActionStatus.PROPOSED
        ):
            action.status = ActionStatus.PENDING_APPROVAL
            notify(
                world,
                action.store_id,
                world.clock.t,
                "approval_needed",
                action.summary,
                "PartsPilot paused here so a person can check it.",
                action.ro_id,
                action.id,
            )


def settle_new_world(world: World, now: Minute) -> None:
    """First look at a freshly built shop: evaluate everything and let the autopilot draft its work."""
    evaluate_all(world, now)
    record(world, now, "PartsPilot", "session.started", "Demo day started", data={"seed": world.seed})
    events = autopilot(world, set(world.stores), now)
    if events:
        _settle(world, events, Effects(stores=set(world.stores)), strict=None, changed=set())


def _publish(world: World, seen: _Seen, fx: Effects, changed: set[str], fallback_store: str) -> None:
    stores = sorted(fx.stores or {fallback_store})
    world.publish(
        WsDelta(
            clock=world.clock.t,
            store_ids=stores,
            repair_orders=[world.repair_orders[i] for i in sorted(changed) if i in world.repair_orders],
            risks=[world.risks[i] for i in sorted(changed) if i in world.risks],
            removed_risks=[i for i in sorted(changed) if i not in world.risks],
            transfers=[world.transfers[i] for i in sorted(fx.transfers) if i in world.transfers],
            inbound=[i for i in world.inbound.values() if i.store_id in stores],
            actions=[a for a in world.actions.values() if seen.actions.get(a.id) != _Seen.action_key(a)],
            messages=[m for m in world.messages.values() if seen.messages.get(m.id) != (m.status, m.body)],
            shelf_checks=[c for c in world.shelf_checks.values() if seen.checks.get(c.id) != c.status],
            notifications=[n for n in world.notifications if seen.notifications.get(n.id) != n.read],
            policies=[p for k, p in world.policies.items() if seen.policies.get(k) != id(p)],
            audit_seq=len(world.audit),
        )
    )


def ingest(world: World, event: Event, seen: _Seen | None = None) -> Event:
    """Apply one ARC-shaped event (and whatever the autopilot does next); push one live delta.

    The delta goes out even when the event is refused, so a failed approval still reaches everyone.
    `seen` lets a caller that prepared actions just before this event include them in the delta.
    """
    event.t = max(event.t, world.clock.t)
    seen = seen or _Seen.of(world)
    fx = advance_to(world, event.t)
    changed: set[str] = set()
    try:
        _settle(world, [event], fx, strict=event, changed=changed)
    finally:
        _publish(world, seen, fx, changed | fx.ros, event.store_id)
    return event


def snapshot(world: World) -> _Seen:
    return _Seen.of(world)


def publish_changes(world: World, seen: _Seen, store_id: str) -> None:
    """Push governance changes made outside an event (for example a pick refused by policy)."""
    _publish(world, seen, Effects(stores={store_id}), set(), store_id)


__all__ = [
    "EventError",
    "advance_to",
    "evaluate_all",
    "ingest",
    "publish_changes",
    "settle_new_world",
    "snapshot",
]
