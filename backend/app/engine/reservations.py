"""Reserving parts for a repair order as soon as it's booked (and again at write-up)."""

from __future__ import annotations

from app.domain.models import Minute, RepairOrder, Reservation, ROStatus
from app.engine.atp import atp
from app.engine.fitment import interchangeable
from app.engine.stock import need_time
from app.sim.world import World

HOLDING = {ROStatus.SCHEDULED, ROStatus.CHECKED_IN, ROStatus.IN_PROGRESS, ROStatus.WAITING_ON_PARTS}


def holds_for(world: World, ro_id: str, line_id: str, part_no: str) -> list[Reservation]:
    """Reservations backing one part on one line (current or superseded numbers)."""
    numbers = set(interchangeable(world, part_no))
    return [
        r
        for r in world.reservations.values()
        if r.ro_id == ro_id and r.line_id == line_id and r.part_no in numbers
    ]


def reserved_for_line(world: World, ro_id: str, line_id: str, part_no: str) -> int:
    return sum(r.qty for r in holds_for(world, ro_id, line_id, part_no))


def reserve_ro(world: World, ro: RepairOrder, now: Minute, pick: bool = False) -> list[str]:
    """Hold available stock (current number first, then superseded stock) for every open line part.

    In the reactive baseline nothing is held ahead of time: stock is grabbed when the tech picks.
    """
    notes: list[str] = []
    if world.mode == "reactive" and not pick:
        return notes
    if ro.status not in HOLDING:
        return notes  # finished, cancelled or no-show jobs never claim stock
    if ro.is_flex and ro.start is None:
        return notes  # internal backlog only claims stock once it's actually scheduled
    for line in ro.lines:
        for lp in line.parts:
            if lp.issued or lp.inbound_id:
                continue
            missing = lp.qty - reserved_for_line(world, ro.id, line.id, lp.part_no)
            if missing <= 0:
                continue
            need = need_time(ro, line)
            for number in interchangeable(world, lp.part_no):
                if missing <= 0:
                    break
                free = atp(world, ro.store_id, number, need)
                take = min(free, missing)
                if take <= 0:
                    continue
                rid = world.next_id("rsv")
                world.reservations[rid] = Reservation(
                    id=rid,
                    store_id=ro.store_id,
                    part_no=number,
                    qty=take,
                    ro_id=ro.id,
                    line_id=line.id,
                    need_by=need,
                    created_at=now,
                )
                missing -= take
                label = "" if number == lp.part_no else " (superseded number)"
                notes.append(f"Reserved {take} × {number}{label}")
            lp.reserved_qty = lp.qty - missing
    return notes


def release_ro(world: World, ro_id: str) -> None:
    for rid in [r.id for r in world.reservations.values() if r.ro_id == ro_id]:
        world.reservations.pop(rid, None)


def issue_line_parts(world: World, ro: RepairOrder, line_id: str | None = None) -> None:
    """The tech picks reserved parts: stock leaves the shelf and the reservation is fulfilled."""
    for line in ro.lines:
        if line_id is not None and line.id != line_id:
            continue
        if not line.authorized:
            continue  # nothing leaves the shelf for work the customer hasn't approved
        for lp in line.parts:
            if lp.issued:
                continue
            held = holds_for(world, ro.id, line.id, lp.part_no)
            qty_held = sum(r.qty for r in held)
            inbound = world.inbound.get(lp.inbound_id) if lp.inbound_id else None
            if qty_held >= lp.qty or (inbound is not None and inbound.status == "received"):
                for r in held:
                    lot = world.inventory.get((ro.store_id, r.part_no))
                    if lot is not None:
                        lot.on_hand = max(0, lot.on_hand - r.qty)
                    world.reservations.pop(r.id, None)
                lp.issued = True
                lp.reserved_qty = 0
