"""Greedy dispatcher: earliest feasible tech + bay for each job, in arrival order.

Used to lay out generated days and as the optimizer's fallback when CP-SAT can't answer in time.
"""

from __future__ import annotations

from collections.abc import Iterable

from app.domain.models import Bay, Interval, Minute, RepairOrder, Technician
from app.engine.eligibility import bay_fits, duration_minutes, ro_hours, tech_can_do

STEP = 5


def _overlaps(busy: list[Interval], start: Minute, end: Minute) -> bool:
    return any(start < b.end and b.start < end for b in busy)


def _next_free(busy: list[Interval], start: Minute, length: int, latest_end: Minute) -> Minute | None:
    t = start
    while t + length <= latest_end:
        clash = next((b for b in busy if t < b.end and b.start < t + length), None)
        if clash is None:
            return t
        t = ((clash.end + STEP - 1) // STEP) * STEP
    return None


def greedy_schedule(
    ros: Iterable[RepairOrder],
    techs: list[Technician],
    bays: list[Bay],
    tech_busy: dict[str, list[Interval]] | None = None,
    bay_busy: dict[str, list[Interval]] | None = None,
    not_before: Minute = 0,
) -> list[str]:
    """Assign tech/bay/start/end in place. Returns ids of ROs that could not be placed today."""
    tech_busy = tech_busy if tech_busy is not None else {}
    bay_busy = bay_busy if bay_busy is not None else {}
    for t in techs:
        tech_busy.setdefault(t.id, []).extend(t.shift.breaks)
    unplaced: list[str] = []
    for ro in sorted(ros, key=lambda r: (r.arrival_time, -int(r.waiter))):
        hours = ro_hours(ro)
        best: tuple[Minute, Minute, Technician, Bay] | None = None
        for tech in techs:
            if not tech.available or not tech_can_do(tech, ro):
                continue
            length = duration_minutes(hours, tech.efficiency)
            earliest = max(ro.arrival_time + 10, tech.shift.start, not_before)
            ordered_bays = sorted(
                (b for b in bays if bay_fits(b, ro)), key=lambda b: b.id != tech.home_bay_id
            )
            for bay in ordered_bays:
                start = earliest
                while True:
                    start_t = _next_free(tech_busy[tech.id], start, length, tech.shift.end)
                    if start_t is None:
                        break
                    if not _overlaps(bay_busy.get(bay.id, []), start_t, start_t + length):
                        if best is None or start_t + length < best[1]:
                            best = (start_t, start_t + length, tech, bay)
                        break
                    start = start_t + STEP
        if best is None:
            unplaced.append(ro.id)
            continue
        start_t, end_t, tech, bay = best
        ro.tech_id, ro.bay_id, ro.start, ro.end = tech.id, bay.id, start_t, end_t
        tech_busy[tech.id].append(Interval(start=start_t, end=end_t))
        bay_busy.setdefault(bay.id, []).append(Interval(start=start_t, end=end_t))
    return unplaced
