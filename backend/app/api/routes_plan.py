"""Re-planning: propose, apply or discard a plan; pin a manual move; ask what-if."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.api.deps import Ctx, SessionContext
from app.domain.models import Action, Minute, Plan, RepairOrder, Role, ROStatus
from app.engine.actions import open_action, plan_action, run_event
from app.engine.actions import propose as propose_action
from app.engine.eligibility import bay_fits, bay_types_for, duration_minutes, tech_can_do
from app.engine.optimizer.planner import PlanError, make_plan
from app.engine.optimizer.problem import Pin
from app.engine.optimizer.run import SECONDS, replan_async
from app.engine.optimizer.whatif import WhatIf, WhatIfError, evaluate
from app.sim.clock import REVIEW
from app.sim.handlers import EventError, publish_changes, snapshot
from app.sim.world import World
from app.time_fmt import clock

router = APIRouter(prefix="/api", tags=["plan"])

PINNED_RETRY_S = 5 * SECONDS  # a person's move gets one long look before it's refused
PLANNER_ROLES = {Role.SERVICE_MANAGER, Role.ADVISOR}


def _require(ctx: SessionContext, store_id: str) -> None:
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


def _end_review(ctx: SessionContext, store_id: str) -> None:
    ctx.session.runner.resume_after(REVIEW)
    ctx.session.dispatcher.release(store_id)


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
    ctx.session.dispatcher.hold(store_id)  # ...and the dispatcher doesn't re-plan under them
    base_version = w.version  # anything that lands during the solve makes this plan stale, not wrong
    problem, solution = await replan_async(w, store_id, w.clock.t, pins, forced)
    if pins and solution.status == "timeout":
        # Out of time, not out of options (a slow server): a longer look before saying no.
        problem, solution = await replan_async(w, store_id, w.clock.t, pins, forced, seconds=PINNED_RETRY_S)
    try:
        plan = make_plan(w, problem, solution)
        if not body.pins and not plan.diff and solution.status == "feasible" and w.version == base_version:
            # Stopped on the clock with nothing found (a slow machine): one longer look before
            # telling the manager the day can't be improved.
            plan.status = "discarded"
            problem, solution = await replan_async(w, store_id, w.clock.t, pins, forced, seconds=3 * SECONDS)
            plan = make_plan(w, problem, solution)
        plan.base_version = base_version
        if not plan.diff:  # nothing to review: the shop and the dispatcher carry on
            _end_review(ctx, store_id)
        return plan
    except PlanError as exc:
        _end_review(ctx, store_id)  # a refused move leaves nothing under review either
        detail = str(exc)
        if body.pins and solution.status == "timeout":
            detail = (
                "PartsPilot couldn't finish re-planning around that move in time on this server. "
                "Try again in a moment, or try it on a faster machine."
            )
        elif body.pins:
            detail = (
                "That move can't work with the rest of the day (techs, lunches and promise times). "
                "Try another time or bay."
            )
        raise HTTPException(status.HTTP_409_CONFLICT, detail) from exc


@router.get("/stores/{store_id}/plans/latest", response_model=Plan | None)
async def latest(store_id: str, ctx: Ctx) -> Plan | None:
    plans = [p for p in ctx.session.world.plans.values() if p.store_id == store_id and p.status == "proposed"]
    return max(plans, key=lambda p: p.version) if plans else None


@router.get("/plans/{plan_id}", response_model=Plan)
async def get_plan(plan_id: str, ctx: Ctx) -> Plan:
    plan = ctx.session.world.plans.get(plan_id)
    if plan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown plan")
    if ctx.persona.role == Role.CUSTOMER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "plans are for store staff")
    return plan


@router.post("/plans/{plan_id}/apply", response_model=Plan)
async def apply(plan_id: str, ctx: Ctx) -> Plan:
    """Applying is a schedule-commit action the person approved with this click (undo-able)."""
    return apply_plan(ctx, plan_id)


def apply_plan(ctx: SessionContext, plan_id: str, by: str | None = None) -> Plan:
    """The button and a spoken confirm both come here; `by` only labels how the person decided."""
    who = by or ctx.persona.name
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
        event = run_event(draft, w.clock.t, who)
    else:
        action = plan_action(w, plan, w.clock.t, who)
        events = propose_action(w, action, w.clock.t, who)
        if not events:
            publish_changes(w, seen, plan.store_id)
            raise HTTPException(status.HTTP_409_CONFLICT, action.result or "blocked by this store's policy")
        event = events[0]
    try:
        ctx.session.arc.ingest(event, seen)
    except EventError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    ctx.session.runner.resume_after(REVIEW)
    ctx.session.dispatcher.release(plan.store_id)
    return plan


async def draft_replan(ctx: SessionContext, store_id: str, reason: str) -> Action | None:
    """Something outside the plan changed (a customer took a loaner or moved their pickup): the
    Dispatcher agent re-plans and puts the result through the store's policy like any other action."""
    look = await ctx.session.dispatcher.look(store_id, reason)
    return ctx.session.world.actions.get(look.action_id) if look.action_id else None


@router.post("/plans/{plan_id}/discard", response_model=Plan)
async def discard(plan_id: str, ctx: Ctx) -> Plan:
    plan = ctx.session.world.plans.get(plan_id)
    if plan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown plan")
    _require(ctx, plan.store_id)
    if plan.status == "proposed":
        plan.status = "discarded"
    ctx.session.runner.resume_after(REVIEW)
    ctx.session.dispatcher.release(plan.store_id)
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


@router.post("/ros/{ro_id}/what-if", response_model=WhatIf)
async def what_if(ro_id: str, body: WhatIfIn, ctx: Ctx) -> WhatIf:
    """Re-plan the whole day twice: with the optimizer's free choice, and with this source forced."""
    w = ctx.session.world
    ro = w.repair_orders.get(ro_id)
    if ro is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown repair order")
    try:
        return await evaluate(w, ro, body.line_id, body.part_no, body.option_id)
    except WhatIfError as exc:
        code = status.HTTP_400_BAD_REQUEST if "top choices" in str(exc) else status.HTTP_409_CONFLICT
        raise HTTPException(code, str(exc)) from exc
