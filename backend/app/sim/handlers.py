"""Event handlers: how the world reacts to each ARC event, plus time-driven job progression.

`ingest` is the single entry point for both the simulator and a real ARC event stream: advance the
clock, apply the event, re-run detection for affected stores, publish one live delta.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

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
from app.domain.ws import WsDelta
from app.engine.detector import OPEN_STATUSES, evaluate_store
from app.engine.eligibility import duration_minutes
from app.engine.fitment import bom_for
from app.engine.reservations import issue_line_parts, release_ro, reserve_ro, reserved_for_line
from app.sim.world import World
from app.time_fmt import clock


@dataclass
class Effects:
    stores: set[str] = field(default_factory=set)
    ros: set[str] = field(default_factory=set)
    checkpoints: dict[str, Checkpoint] = field(default_factory=dict)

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
        if ro.end is not None and ro.end <= t and ro.status == ROStatus.IN_PROGRESS:
            _complete_job(world, ro, ro.end, fx)
    world.clock.t = max(world.clock.t, t)
    return fx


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
        world.note(ro.id, t, "parts", f"Special-order part received ({inbound.part_no}).")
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


def _apply(world: World, event: Event, fx: Effects) -> None:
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
        case _:
            fx.stores.add(event.store_id)


def evaluate_all(world: World, now: Minute) -> None:
    for store_id in world.stores:
        evaluate_store(world, store_id, now)


def ingest(world: World, event: Event) -> Event:
    """Apply one ARC-shaped event and push a single live delta to every viewer of this world."""
    event.t = max(event.t, world.clock.t)
    fx = advance_to(world, event.t)
    _apply(world, event, fx)
    world.events.append(event)
    world.publish_event(event)
    changed: set[str] = set(fx.ros)
    for store_id in fx.stores or {event.store_id}:
        changed.update(evaluate_store(world, store_id, world.clock.t, fx.checkpoints))
    ros = [world.repair_orders[i] for i in sorted(changed) if i in world.repair_orders]
    risks = [world.risks[i] for i in sorted(changed) if i in world.risks]
    world.publish(
        WsDelta(
            clock=world.clock.t,
            store_ids=sorted(fx.stores or {event.store_id}),
            repair_orders=ros,
            risks=risks,
            removed_risks=[i for i in sorted(changed) if i not in world.risks],
        )
    )
    return event


__all__ = ["EventError", "advance_to", "evaluate_all", "ingest"]
