"""Re-planning: propose, apply or discard a plan; pin a manual move; ask what-if."""

from __future__ import annotations

import asyncio

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.api.deps import Ctx
from app.domain.base import ApiModel
from app.domain.models import Minute, Plan, RepairOrder, Role, ROStatus
from app.engine.actions import open_action, plan_action, run_event
from app.engine.actions import propose as propose_action
from app.engine.eligibility import bay_fits, bay_types_for, duration_minutes, tech_can_do
from app.engine.optimizer.cpsat import solve
from app.engine.optimizer.planner import PlanError, make_plan
from app.engine.optimizer.problem import Pin, build_problem
from app.engine.optimizer.run import replan
from app.sim.clock import REVIEW
from app.sim.handlers import EventError, publish_changes, snapshot
from app.sim.world import World
from app.time_fmt import clock

router = APIRouter(prefix="/api", tags=["plan"])
PLANNER_ROLES = {Role.SERVICE_MANAGER, Role.ADVISOR}


def _require(ctx: Ctx, store_id: str) -> None:
    if ctx.persona.role not in PLANNER_ROLES or ctx.persona.store_id != store_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"{ctx.persona.title} can't re-plan {store_id}")


class PinIn(BaseModel):
    ro_id: str
    bay_id: str | None = None
    tech_id: str | None = None
    start: Minute | None = None


class ForcedIn(BaseModel):
    ro_id: str
    line_id: str
    part_no: str
    option_id: str


class PlanRequest(BaseModel):
    pins: list[PinIn] = Field(default_factory=list)
    forced: list[ForcedIn] = Field(default_factory=list)


@router.post("/stores/{store_id}/plan", response_model=Plan)
async def propose(store_id: str, body: PlanRequest, ctx: Ctx) -> Plan:
    w = ctx.session.world
    if store_id not in w.stores:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown store")
    _require(ctx, store_id)
    for pin in body.pins:
        ro = w.repair_orders.get(pin.ro_id)
        if ro is None or ro.store_id != store_id:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, f"can't pin {pin.ro_id}")
        reason = explain_pin(w, ro, pin.bay_id, pin.start)
        if reason:
            raise HTTPException(status.HTTP_409_CONFLICT, reason)
    pins = [Pin(**p.model_dump()) for p in body.pins]
    forced = {(f.ro_id, f.line_id, f.part_no): f.option_id for f in body.forced}
    if ctx.session.runner.running:  # the shop shouldn't move while a person reviews a plan for it
        ctx.session.runner.pause(REVIEW)
    base_version = w.version  # anything that lands during the solve makes this plan stale, not wrong
    problem, solution = await asyncio.to_thread(replan, w, store_id, w.clock.t, pins, forced)
    try:
        plan = make_plan(w, problem, solution)
        plan.base_version = base_version
        return plan
    except PlanError as exc:
        detail = str(exc)
        if body.pins:
            detail = (
                "That move can't work with the rest of the day (techs, lunches and promise times). "
                "Try another time or bay."
            )
        raise HTTPException(status.HTTP_409_CONFLICT, detail) from exc


@router.get("/stores/{store_id}/plans/latest", response_model=Plan | None)
async def latest(store_id: str, ctx: Ctx) -> Plan | None:
    plans = [p for p in ctx.session.world.plans.values() if p.store_id == store_id and p.status == "proposed"]
    return max(plans, key=lambda p: p.version) if plans else None


@router.post("/plans/{plan_id}/apply", response_model=Plan)
async def apply(plan_id: str, ctx: Ctx) -> Plan:
    """Applying is a schedule-commit action the person approved with this click (undo-able)."""
    w = ctx.session.world
    plan = w.plans.get(plan_id)
    if plan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown plan")
    _require(ctx, plan.store_id)
    if plan.status != "proposed":
        raise HTTPException(status.HTTP_409_CONFLICT, f"this plan is already {plan.status}")
    if plan.base_version != w.version:
        plan.status = "stale"
        raise HTTPException(
            status.HTTP_409_CONFLICT, "the shop changed since this plan was made; re-plan to get a fresh one"
        )
    seen = snapshot(w)
    draft = open_action(w, f"plan:{plan.id}")
    if draft is not None:
        event = run_event(draft, w.clock.t, ctx.persona.name)
    else:
        action = plan_action(w, plan, w.clock.t, ctx.persona.name)
        events = propose_action(w, action, w.clock.t, ctx.persona.name)
        if not events:
            publish_changes(w, seen, plan.store_id)
            raise HTTPException(status.HTTP_409_CONFLICT, action.result or "blocked by this store's policy")
        event = events[0]
    try:
        ctx.session.arc.ingest(event, seen)
    except EventError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    ctx.session.runner.resume_after(REVIEW)
    return plan


@router.post("/plans/{plan_id}/discard", response_model=Plan)
async def discard(plan_id: str, ctx: Ctx) -> Plan:
    plan = ctx.session.world.plans.get(plan_id)
    if plan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown plan")
    _require(ctx, plan.store_id)
    if plan.status == "proposed":
        plan.status = "discarded"
    ctx.session.runner.resume_after(REVIEW)
    return plan


def explain_pin(w: World, ro: RepairOrder, bay_id: str | None, start: Minute | None) -> str | None:
    """Say plainly why a manual move can't work, before asking the solver."""
    bay = w.bays.get(bay_id or "")
    if bay_id and bay is None:
        return "That bay doesn't exist."
    if bay is not None and not bay_fits(bay, ro):
        need = ", ".join(sorted({t.value.replace("_", " ") for t in bay_types_for(ro)}))
        return f"{bay.name} can't do RO {ro.number}: it needs a {need} bay."
    if start is not None:
        if start < w.clock.t:
            return f"{clock(start)} has already passed."
        if start < ro.arrival_time:
            return f"The car for RO {ro.number} isn't due in until {clock(ro.arrival_time)}."
        if bay is not None:
            length = min(
                (
                    duration_minutes(sum(ln.flat_rate_hours for ln in ro.lines), t.efficiency)
                    for t in w.technicians_for(ro.store_id)
                    if tech_can_do(t, ro)
                ),
                default=30,
            )
            for other in w.ros_for(ro.store_id):
                if (
                    other.id != ro.id
                    and other.bay_id == bay.id
                    and other.start is not None
                    and other.end is not None
                    and other.status in (ROStatus.IN_PROGRESS, ROStatus.WAITING_ON_PARTS)
                    and start < other.end
                    and other.start < start + length
                ):
                    what = (
                        "is in progress" if other.status == ROStatus.IN_PROGRESS else "is stalled on the lift"
                    )
                    return (
                        f"{bay.name} is busy until {clock(other.end)}: RO {other.number} {what}. "
                        f"Try {clock(other.end)} or later."
                    )
    return None


class WhatIfIn(BaseModel):
    line_id: str
    part_no: str
    option_id: str


class WhatIf(ApiModel):
    option_id: str
    base_value: float
    forced_value: float
    delta: float  # forced - base; negative means the alternative costs the shop money
    base_lateness: int
    forced_lateness: int
    base_choice: str | None
    summary: str


@router.post("/ros/{ro_id}/what-if", response_model=WhatIf)
async def what_if(ro_id: str, body: WhatIfIn, ctx: Ctx) -> WhatIf:
    """Re-plan the whole day twice: with the optimizer's free choice, and with this source forced."""
    w = ctx.session.world
    ro = w.repair_orders.get(ro_id)
    if ro is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown repair order")
    key = (ro.id, body.line_id, body.part_no)
    # Compare against the plan the user is looking at, and seed the alternative from it.
    _, base = await asyncio.to_thread(replan, w, ro.store_id, w.clock.t)
    forced_p = build_problem(w, ro.store_id, w.clock.t, forced={key: body.option_id})
    if not any(
        c.option_id == body.option_id
        for j in forced_p.jobs
        if j.ro.id == ro.id
        for n in j.parts
        for c in n.choices
    ):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST, "that option isn't one of the top choices for this part"
        )
    forced = await asyncio.to_thread(solve, forced_p, 3.0)
    if forced.status in ("infeasible", "timeout") or base.status in ("infeasible", "timeout"):
        raise HTTPException(status.HTTP_409_CONFLICT, "couldn't evaluate that alternative in time")
    delta = round(forced.objective - base.objective, 2)
    job = next(j for j in forced_p.jobs if j.ro.id == ro.id)
    label = next(c.label for n in job.parts for c in n.choices if c.option_id == body.option_id)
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
        option_id=body.option_id,
        base_value=round(base.objective, 2),
        forced_value=round(forced.objective, 2),
        delta=delta,
        base_lateness=base.lateness_minutes,
        forced_lateness=forced.lateness_minutes,
        base_choice=base_choice,
        summary=summary,
    )
