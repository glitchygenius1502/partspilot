"""What actually happened on the shop floor: who worked when, and how each shortage played out."""

from __future__ import annotations

from app.domain.models import Minute, RepairOrder
from app.domain.sim import WorkSegment
from app.engine.sourcing import same_part
from app.sim.world import World


def open_work(world: World, ro: RepairOrder, t: Minute) -> None:
    if ro.tech_id:
        world.work_log.append(WorkSegment(tech_id=ro.tech_id, ro_id=ro.id, bay_id=ro.bay_id, start=t))


def close_work(world: World, ro: RepairOrder, t: Minute) -> None:
    for seg in reversed(world.work_log):
        if seg.ro_id == ro.id and seg.end is None:
            seg.end = max(seg.start, t)
            return


def mark_sourced(
    world: World, ro_id: str, line_id: str, part_no: str, t: Minute, kind: str, method: str, freight: float
) -> None:
    for e in world.shortages:
        if (
            e.ro_id == ro_id
            and e.line_id == line_id
            and same_part(world, e.part_no, part_no)
            and e.sourced_at is None
        ):
            e.sourced_at, e.source_kind, e.method, e.freight = t, kind, method, round(freight, 2)
            return


def mark_arrived(world: World, ro_id: str, part_no: str, t: Minute) -> None:
    for e in world.shortages:
        if e.ro_id == ro_id and same_part(world, e.part_no, part_no) and e.arrived_at is None:
            e.arrived_at = t
            return
