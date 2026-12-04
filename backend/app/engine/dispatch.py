"""The dispatcher's judgement, shared by the live Dispatcher agent and the headless Copilot used by
the Monte Carlo, so both run the same brain:

- `signature`: what would make a service manager look at the schedule again;
- `worth_it`: whether a fresh plan is better enough to use;
- `noticed` / `customer_visible`: which changes a customer would feel.
"""

from __future__ import annotations

from app.domain.models import Plan, PlanChange, PlanMetrics, ROStatus
from app.sim.world import World

WORTH_IT_MARGIN = 20.0  # a plan has to beat the current day by this much (in day-cost points)
WAITER_SLIP_MIN = 5  # with "never move a waiting customer" on, a later start of this much counts


def signature(world: World, store_id: str, etas: bool = False) -> tuple[object, ...]:
    """What would make a manager re-plan: a new stall or shortage, a part arriving for a waiting
    job, a walk-in, a no-show, a tech going home, or work found on the lift. With `etas` (the live
    dispatcher), a supplier's changed delivery time counts too; the Monte Carlo keeps the measured
    rules exactly as published."""
    ros = world.ros_for(store_id)
    eta: tuple[object, ...] = ()
    if etas:
        eta = tuple(sorted((i.id, i.eta_p80) for i in world.inbound.values() if i.store_id == store_id))
    return (
        *eta,
        world.metrics.get(f"stalls:{store_id}", 0),
        len([e for e in world.shortages if e.store_id == store_id]),
        len([e for e in world.shortages if e.store_id == store_id and e.arrived_at is not None]),
        len(ros),
        sum(1 for r in ros if r.status == ROStatus.NO_SHOW),
        sum(1 for x in world.technicians_for(store_id) if not x.available),
        sum(len(r.lines) for r in ros),
    )


def day_cost(m: PlanMetrics) -> float:
    """A service manager's rough sense of a day: late customers hurt most, then stalls, then idle bays."""
    return m.lateness_minutes * 1.5 + m.late_jobs * 150 + m.stalls * 120 + m.idle_tech_minutes * 0.6


def schedule_broken(world: World, store_id: str) -> bool:
    """Today's plan can't happen as written (a tech went home, a job sits on a lift it can't use)."""
    gone = {x.id for x in world.technicians_for(store_id) if not x.available}
    return any(
        r.tech_id in gone and r.status in (ROStatus.SCHEDULED, ROStatus.CHECKED_IN)
        for r in world.ros_for(store_id)
    )


def worth_it(world: World, store_id: str, plan: Plan) -> bool:
    return schedule_broken(world, store_id) or day_cost(plan.after) < day_cost(plan.before) - WORTH_IT_MARGIN


def moves(plan: Plan) -> list[PlanChange]:
    """The schedule changes in a plan (its parts picks aren't moves)."""
    return [c for c in plan.diff if c.kind != "source"]


def job_moves(world: World, plan: Plan) -> list[PlanChange]:
    """Moves of customer jobs: work someone already planned around (guardrails count these)."""
    return [c for c in moves(plan) if not _flex(world, c)]


def backlog_fills(world: World, plan: Plan) -> list[PlanChange]:
    """Internal flex work (recon, used-car prep) placed into idle time: nobody's plan moves."""
    return [c for c in moves(plan) if _flex(world, c)]


def _flex(world: World, change: PlanChange) -> bool:
    ro = world.repair_orders.get(change.ro_id)
    return ro is not None and ro.is_flex


def noticed(world: World, change: PlanChange) -> bool:
    """A change the customer feels: told "not today", a waiting customer starting 15+ minutes
    later, or a car now due back after its promise. A later start that still makes the promise
    on a drop-off is invisible to them."""
    r = world.repair_orders.get(change.ro_id)
    if r is None or r.is_flex:
        return False
    if change.kind == "unscheduled":
        return True
    if change.before is None or change.after is None:
        return False
    if r.waiter and change.after.start - change.before.start >= 15:
        return True
    return change.after.end > r.promise_time >= change.before.end


def customer_visible(world: World, plan: Plan, protect_waiters: bool = True) -> list[PlanChange]:
    """The moves a customer would notice. With `protect_waiters`, any real delay to someone
    sitting in the lounge counts too, not just 15+ minutes."""

    def waiter_slips(c: PlanChange) -> bool:
        r = world.repair_orders.get(c.ro_id)
        return bool(
            protect_waiters
            and r is not None
            and r.waiter
            and not r.is_flex
            and c.before is not None
            and c.after is not None
            and c.after.start - c.before.start >= WAITER_SLIP_MIN
        )

    return [c for c in moves(plan) if noticed(world, c) or waiter_slips(c)]
