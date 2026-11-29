"""What-if: re-plan the day with one sourcing choice forced, and compare with the free choice."""

from __future__ import annotations

import asyncio

from app.domain.base import ApiModel
from app.domain.models import RepairOrder
from app.engine.optimizer.cpsat import solve
from app.engine.optimizer.problem import build_problem
from app.engine.optimizer.run import replan
from app.sim.world import World
from app.time_fmt import clock


class WhatIfError(ValueError):
    pass


class WhatIf(ApiModel):
    option_id: str
    base_value: float
    forced_value: float
    delta: float  # forced - base; negative means the alternative costs the shop money
    base_lateness: int
    forced_lateness: int
    base_choice: str | None
    summary: str


async def evaluate(world: World, ro: RepairOrder, line_id: str, part_no: str, option_id: str) -> WhatIf:
    key = (ro.id, line_id, part_no)
    # Compare against the plan the user is looking at, and seed the alternative from it.
    _, base = await asyncio.to_thread(replan, world, ro.store_id, world.clock.t)
    forced_p = build_problem(world, ro.store_id, world.clock.t, forced={key: option_id})
    if not any(
        c.option_id == option_id
        for j in forced_p.jobs
        if j.ro.id == ro.id
        for n in j.parts
        for c in n.choices
    ):
        raise WhatIfError("that option isn't one of the top choices for this part")
    forced = await asyncio.to_thread(solve, forced_p, 3.0)
    if forced.status in ("infeasible", "timeout") or base.status in ("infeasible", "timeout"):
        raise WhatIfError("couldn't evaluate that alternative in time")
    delta = round(forced.objective - base.objective, 2)
    job = next(j for j in forced_p.jobs if j.ro.id == ro.id)
    label = next(c.label for n in job.parts for c in n.choices if c.option_id == option_id)
    base_choice = base.choices.get(key)
    pl, base_pl = forced.placements.get(ro.id), base.placements.get(ro.id)
    if pl is None:
        outcome = f"RO {ro.number} can't be finished today"
    elif pl.end > ro.promise_time:
        outcome = f"RO {ro.number} finishes {clock(pl.end)}, after its {clock(ro.promise_time)} promise"
    else:
        outcome = f"RO {ro.number} finishes {clock(pl.end)}"
    if abs(delta) < 1:
        summary = f"{label}: {outcome}. Overall it's as good as the recommended plan."
    elif delta < 0:
        base_end = f" (vs {clock(base_pl.end)} in the recommended plan)" if base_pl and pl else ""
        summary = f"{label}: {outcome}{base_end}. The day is worth ${-delta:,.0f} less to the shop."
    else:
        summary = (
            f"{label}: {outcome}. That's ${delta:,.0f} better than the current recommendation; "
            "re-plan with it to adopt it."
        )
    return WhatIf(
        option_id=option_id,
        base_value=round(base.objective, 2),
        forced_value=round(forced.objective, 2),
        delta=delta,
        base_lateness=base.lateness_minutes,
        forced_lateness=forced.lateness_minutes,
        base_choice=base_choice,
        summary=summary,
    )
