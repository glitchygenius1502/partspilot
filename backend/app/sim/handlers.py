"""Event handlers: how the world reacts to each ARC event, plus time-driven job progression.

`ingest` is the single entry point for both the simulator and a real ARC event stream: advance the
clock, apply the event, re-run detection for affected stores, publish one live delta.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

from app.data.catalog import IMMOBILIZING_OPS, OP_CODES
from app.data.ro_factory import ROSpec, ro_from_spec
from app.domain.events import Event, EventType
from app.domain.insight import Checkpoint
from app.domain.models import (
    InboundStatus,
    InventoryLot,
    LineStatus,
    Minute,
    RepairOrder,
    Reservation,
    ROLine,
    ROStatus,
)
from app.domain.sourcing import SourceOption
from app.domain.ws import WsDelta
from app.engine.actions import autopilot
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
from app.engine.reservations import issue_line_parts, release_ro, reserve_ro, reserved_for_line
from app.engine.sourcing import find_sources, in_flight
from app.sim import governance_handlers as gov
from app.sim.world import World
from app.time_fmt import clock


@dataclass
class Effects:
    stores: set[str] = field(default_factory=set)
    ros: set[str] = field(default_factory=set)
    checkpoints: dict[str, Checkpoint] = field(default_factory=dict)
    transfers: set[str] = field(default_factory=set)

    def touch(self, ro: RepairOrder, checkpoint: Checkpoint | None = None) -> None:
        self.stores.add(ro.store_id)
        self.ros.add(ro.id)
        if checkpoint is not None:
            self.checkpoints[ro.id] = checkpoint


class EventError(ValueError):
    """The event can't be applied to the current world (bad reference or state)."""


def _ro(world: World, payload: dict[str, object]) -> RepairOrder:
    ro_id, number = payload.get("ro_id"), payload.get("ro_no")
    ro = world.repair_orders.get(str(ro_id)) if ro_id else world.ro_by_number(str(number)) if number else None
    if ro is None:
        raise EventError(f"unknown repair order {ro_id or number}")
    return ro


def _parts_ready(world: World, ro: RepairOrder) -> bool:
    for line in ro.lines:
        for lp in line.parts:
            if lp.issued:
                continue
            if reserved_for_line(world, ro.id, line.id, lp.part_no) < lp.qty:
                return False
    return True


def _authorized(world: World, ro: RepairOrder, t: Minute, fx: Effects) -> bool:
    """Customer-pay work found mid-repair can't go ahead until the customer says yes."""
    pending = [ln for ln in ro.lines if not ln.authorized]
    if not pending:
        return True
    timeline = world.timelines.get(ro.id, [])
    if not any(e.kind == "authorization_wait" for e in timeline):
        world.note(
            ro.id,
            t,
            "authorization_wait",
            f"Parts are here, waiting for the customer to approve the {pending[0].description.lower()}.",
        )
        fx.touch(ro)
    return False


def _start_job(world: World, ro: RepairOrder, t: Minute, fx: Effects) -> None:
    if ro.status not in (ROStatus.SCHEDULED, ROStatus.CHECKED_IN):
        return
    if ro.opened_at is None:
        ro.opened_at = min(t, ro.arrival_time)
    reserve_ro(world, ro, t)
    if not _parts_ready(world, ro):
        # Discovered at the bay: the classic stall.
        ro.status = ROStatus.WAITING_ON_PARTS
        ro.stalled_at = t
        world.note(ro.id, t, "stall", "Job couldn't start: parts not on the shelf.")
        fx.touch(ro, Checkpoint.STALL)
        return
    issue_line_parts(world, ro)
    ro.status = ROStatus.IN_PROGRESS
    for line in ro.lines:
        if line.status == LineStatus.PENDING:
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


def advance_to(world: World, t: Minute, emit: bool = True, fx: Effects | None = None) -> Effects:
    """Move the shop forward to time t: check-ins, job starts and finishes, deliveries."""
    fx = fx or Effects()
    if t <= world.clock.t and world.events:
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
        if ro.end is not None and ro.end <= t and ro.status == ROStatus.IN_PROGRESS:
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
        if ro.status == ROStatus.WAITING_ON_PARTS and _parts_ready(world, ro):
            world.note(ro.id, t, "parts", "Parts arrived. Ready to resume.")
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


def _add_line(world: World, event: Event, fx: Effects) -> None:
    ro = _ro(world, event.payload)
    code = str(event.payload.get("op", ""))
    if code not in OP_CODES:
        raise EventError(f"unknown op code {code}")
    vehicle = world.vehicles[ro.vehicle_vin]
    op = OP_CODES[code]
    line = ROLine(
        id=f"{ro.id}-l{len(ro.lines) + 1}",
        op_code=code,
        description=op.description,
        flat_rate_hours=op.flat_rate_hours,
        parts=bom_for(world, code, vehicle),
        added_mid_repair=True,
        added_at=event.t,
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
    if not _parts_ready(world, ro):
        line.status = LineStatus.WAITING_ON_PARTS
        if in_bay:
            ro.status = ROStatus.WAITING_ON_PARTS
            ro.stalled_at = event.t
            ro.pinned = code in IMMOBILIZING_OPS
            pinned = " The vehicle can't leave the lift." if ro.pinned else ""
            world.note(ro.id, event.t, "stall", f"Work stopped: parts for the new line aren't here.{pinned}")
        fx.touch(ro, Checkpoint.STALL if in_bay else Checkpoint.WRITE_UP)
        return
    issue_line_parts(world, ro, line.id)
    line.status = LineStatus.IN_PROGRESS if in_bay else LineStatus.PENDING
    if ro.end is not None and ro.tech_id:
        ro.end += duration_minutes(op.flat_rate_hours, world.technicians[ro.tech_id].efficiency)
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
    busy = in_flight(world, ro.id, line_id)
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
        else:
            po = place_order(world, ro, line_id, option, event.t, by)
            created["po_id"] = po.id
            created["result"] = f"Ordered from {po.vendor_name}."
    except (NegotiationError, OrderError) as exc:
        raise EventError(str(exc)) from exc
    fx.touch(ro, Checkpoint.MONITOR)
    return created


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
    fx.transfers.add(xfer.id)
    fx.stores |= {xfer.from_store, xfer.to_store}
    fx.touch(world.repair_orders[xfer.ro_id])


def _apply_plan(world: World, event: Event, fx: Effects) -> dict[str, Any]:
    plan = world.plans.get(str(event.payload.get("plan_id", "")))
    if plan is None:
        raise EventError("unknown plan")
    by = str(event.payload.get("by", "Service manager"))
    touched = {a.ro_id for a in plan.assignments} | {c.ro_id for c in plan.diff}
    previous = [
        {
            "ro_id": r.id,
            "tech_id": r.tech_id,
            "bay_id": r.bay_id,
            "start": r.start,
            "end": r.end,
            "resume_at": r.resume_at,
        }
        for i in sorted(touched)
        if (r := world.repair_orders.get(i)) is not None
    ]
    try:
        todo = apply_plan(world, plan, event.t, by)
    except PlanError as exc:
        raise EventError(str(exc)) from exc
    for ro_id, line_id, part_no, option_id in todo:
        sub = Event(
            type=EventType.TRANSFER_REQUESTED,
            store_id=plan.store_id,
            t=event.t,
            source="agent",
            payload={
                "ro_id": ro_id,
                "line_id": line_id,
                "part_no": part_no,
                "option_id": option_id,
                "by": f"{by} (via plan)",
            },
        )
        try:
            _source(world, sub, fx)
        except EventError as exc:
            world.note(ro_id, event.t, "plan", f"Couldn't source as planned: {exc}")
    fx.stores.add(plan.store_id)
    fx.ros |= touched
    moved = [c for c in plan.diff if c.kind != "source"]
    return {
        "plan_id": plan.id,
        "previous": previous,
        "result": f"Plan applied: {len(moved)} change{'s' if len(moved) != 1 else ''}.",
        "follow_ups": gov.schedule_messages(world, plan.diff, event.t),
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
            fx.stores.add(event.store_id)
            _touch_action(world, str(p.get("action_id", "")), fx)
            return {"follow_ups": gov.decide_action(world, event, lambda sub: _apply(world, sub, fx))}
        case EventType.ACTION_UNDONE:
            gov.undo_action(world, event)
            fx.stores.add(event.store_id)
            _touch_action(world, str(p.get("action_id", "")), fx)
        case EventType.CUSTOMER_MESSAGE_SENT:
            _touch_message(world, str(p.get("message_id", "")), fx)
            return gov.send_message(world, event)
        case EventType.CUSTOMER_REPLIED:
            _touch_message(world, str(p.get("message_id", "")), fx)
            return {"follow_ups": gov.customer_replied(world, event)}
        case EventType.COUNT_REQUESTED:
            fx.stores.add(event.store_id)
            return gov.request_count(world, event)
        case EventType.COUNT_VERIFIED:
            check = world.shelf_checks.get(str(p.get("check_id", "")))
            owner = world.repair_orders.get(check.ro_id or "") if check is not None else None
            if owner is not None:
                fx.touch(owner)
            fx.stores.add(event.store_id)
            return {"follow_ups": gov.count_verified(world, event)}
        case EventType.POLICY_UPDATED:
            gov.update_policy(world, event)
            fx.stores.add(event.store_id)
        case _:
            fx.stores.add(event.store_id)
    return {}


def _touch_message(world: World, message_id: str, fx: Effects) -> None:
    msg = world.messages.get(message_id)
    if msg is not None and (ro := world.repair_orders.get(msg.ro_id)) is not None:
        fx.touch(ro)


def _touch_action(world: World, action_id: str, fx: Effects) -> None:
    action = world.actions.get(action_id)
    if action is not None and action.ro_id and (ro := world.repair_orders.get(action.ro_id)) is not None:
        fx.touch(ro)


def evaluate_all(world: World, now: Minute) -> None:
    for store_id in world.stores:
        evaluate_store(world, store_id, now)


SELF_AUDITED = {EventType.ACTION_DECIDED, EventType.ACTION_UNDONE, EventType.POLICY_UPDATED}
MAX_ROUNDS = 4  # autopilot follow-ups settle in one or two rounds; this only bounds a runaway loop


def _describe(world: World, event: Event) -> str:
    p = event.payload
    ro = world.repair_orders.get(str(p.get("ro_id", ""))) or (
        world.ro_by_number(str(p["ro_no"])) if p.get("ro_no") else None
    )
    on = f" · RO {ro.number}" if ro else (f" · RO {p['ro']}" if p.get("ro") else "")
    what = event.type.value.replace("_", " ").capitalize()
    extra = next((str(p[k]) for k in ("op", "part_no", "inbound_id", "technician_id") if p.get(k)), "")
    return f"{what}{on}{' · ' + extra if extra else ''}"


def _audit(world: World, event: Event) -> None:
    if event.type in SELF_AUDITED:
        return
    actor = str(
        event.payload.get("by")
        or {"agent": "PartsPilot", "arc": "Tekion ARC", "sim": "Tekion ARC"}.get(event.source, "Staff")
    )
    ro_id = str(event.payload["ro_id"]) if event.payload.get("ro_id") else None
    record(
        world,
        event.t,
        actor,
        f"event.{event.type.value.lower()}",
        _describe(world, event),
        store_id=event.store_id,
        ro_id=ro_id,
        data=event.payload,
    )


@dataclass
class _Seen:
    actions: dict[str, tuple[str, str]]
    messages: dict[str, tuple[str, str]]
    checks: dict[str, str]
    notifications: set[str]
    policies: dict[str, int]

    @classmethod
    def of(cls, world: World) -> _Seen:
        return cls(
            actions={a.id: (a.status.value, a.result) for a in world.actions.values()},
            messages={m.id: (m.status, m.body) for m in world.messages.values()},
            checks={c.id: c.status for c in world.shelf_checks.values()},
            notifications={n.id for n in world.notifications},
            policies={k: id(v) for k, v in world.policies.items()},
        )


def _settle(world: World, first: list[Event], fx: Effects, strict: Event | None) -> set[str]:
    """Run events, then let the autopilot react, until nothing new happens. Returns changed RO ids."""
    changed: set[str] = set()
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
        for store_id in fx.stores or {first[0].store_id}:
            changed.update(evaluate_store(world, store_id, world.clock.t, fx.checkpoints))
        fx.checkpoints.clear()
        pending = follow + autopilot(world, fx.stores or {first[0].store_id}, world.clock.t)
    return changed


def settle_new_world(world: World, now: Minute) -> None:
    """First look at a freshly built shop: evaluate everything and let the autopilot draft its work."""
    evaluate_all(world, now)
    record(world, now, "PartsPilot", "session.started", "Demo day started", data={"seed": world.seed})
    events = autopilot(world, set(world.stores), now)
    if events:
        _settle(world, events, Effects(stores=set(world.stores)), strict=None)


def ingest(world: World, event: Event) -> Event:
    """Apply one ARC-shaped event (and whatever the autopilot does next); push one live delta."""
    event.t = max(event.t, world.clock.t)
    seen = _Seen.of(world)
    fx = advance_to(world, event.t)
    changed = _settle(world, [event], fx, strict=event) | fx.ros
    stores = sorted(fx.stores or {event.store_id})
    world.publish(
        WsDelta(
            clock=world.clock.t,
            store_ids=stores,
            repair_orders=[world.repair_orders[i] for i in sorted(changed) if i in world.repair_orders],
            risks=[world.risks[i] for i in sorted(changed) if i in world.risks],
            removed_risks=[i for i in sorted(changed) if i not in world.risks],
            transfers=[world.transfers[i] for i in sorted(fx.transfers) if i in world.transfers],
            inbound=[i for i in world.inbound.values() if i.store_id in stores],
            actions=[
                a for a in world.actions.values() if seen.actions.get(a.id) != (a.status.value, a.result)
            ],
            messages=[m for m in world.messages.values() if seen.messages.get(m.id) != (m.status, m.body)],
            shelf_checks=[c for c in world.shelf_checks.values() if seen.checks.get(c.id) != c.status],
            notifications=[n for n in world.notifications if n.id not in seen.notifications],
            policies=[p for k, p in world.policies.items() if seen.policies.get(k) != id(p)],
            audit_seq=len(world.audit),
        )
    )
    return event


__all__ = ["EventError", "advance_to", "evaluate_all", "ingest", "settle_new_world"]
