"""What a late part costs the shop: idle labor, broken promises, and cars that stay overnight.

This is the first-order model the sourcing ranker uses. The optimizer (M3) replaces it with an
exact what-if: re-plan the day with the part arriving at that time and compare objectives.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.models import LineStatus, Minute, RepairOrder, ROLine, ROStatus
from app.engine.eligibility import duration_minutes
from app.engine.stock import need_time
from app.money import WEIGHT as W
from app.sim.world import World

WAITER_BREACH = 150.0 * W  # CSI and goodwill cost of a missed promise while the customer waits
DROPOFF_BREACH = 60.0 * W
OVERNIGHT = 205.0 * W  # rental/loaner day + CSI hit when the car can't go home today
PINNED_IDLE_SHARE = 0.5  # a stalled, pinned car blocks the bay; the tech can be redeployed


@dataclass(frozen=True)
class Impact:
    delay_minutes: int
    cost: float
    finish: Minute
    notes: tuple[str, ...]


def effective_need(ro: RepairOrder, line: ROLine, now: Minute) -> Minute:
    return max(need_time(ro, line), now) if line.added_mid_repair else need_time(ro, line)


def remaining_work_minutes(world: World, ro: RepairOrder) -> int:
    hours = sum(ln.flat_rate_hours for ln in ro.lines if ln.status != LineStatus.DONE)
    if (
        ro.status in (ROStatus.IN_PROGRESS, ROStatus.WAITING_ON_PARTS)
        and ro.start is not None
        and ro.end is not None
    ):
        # Credit work already done on the original lines.
        done = max(0, min(world.clock.t, ro.end) - ro.start)
        tech = world.technicians.get(ro.tech_id or "")
        eff = tech.efficiency if tech else 1.0
        return max(0, duration_minutes(hours, eff) - done)
    tech = world.technicians.get(ro.tech_id or "")
    return duration_minutes(hours, tech.efficiency if tech else 1.0)


def delay_impact(world: World, ro: RepairOrder, line: ROLine, ready: Minute, now: Minute) -> Impact:
    store = world.stores[ro.store_id]
    hourly = store.labor_rate * store.labor_gp_pct
    need = effective_need(ro, line, now)
    delay = max(0, ready - need)
    pinned = ro.status == ROStatus.WAITING_ON_PARTS and ro.pinned
    idle_minutes = min(delay, max(0, store.close_time - need))
    cost = idle_minutes / 60 * hourly * (PINNED_IDLE_SHARE if pinned else 1.0)
    notes: list[str] = []
    if idle_minutes:
        notes.append(f"{idle_minutes} idle minutes" + (" on a blocked bay" if pinned else ""))
    finish = max(ready, need) + remaining_work_minutes(world, ro)
    if finish > ro.promise_time:
        cost += WAITER_BREACH if ro.waiter else DROPOFF_BREACH
        notes.append("misses the promise time")
    if finish > store.close_time:
        cost += OVERNIGHT
        notes.append("car stays overnight")
    return Impact(delay_minutes=delay, cost=round(cost, 2), finish=finish, notes=tuple(notes))
