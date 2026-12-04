"""Turn a solver result into a reviewable plan, and apply an approved plan to the shop."""

from __future__ import annotations

from app.domain.models import (
    Assignment,
    Interval,
    Minute,
    ObjectiveBreakdown,
    Plan,
    PlanChange,
    PlanMetrics,
    RepairOrder,
    RiskLevel,
    ROStatus,
)
from app.engine.detector import OPEN_STATUSES
from app.engine.optimizer.cpsat import Placement, Solution
from app.engine.optimizer.problem import POOL, Problem
from app.engine.reservations import reserve_ro
from app.sim.world import World
from app.time_fmt import clock, duration


class PlanError(ValueError):
    pass


# --- Metrics ---------------------------------------------------------------------------------------


def _tech_idle(
    world: World, store_id: str, spans: dict[str, list[tuple[Minute, Minute]]], now: Minute
) -> int:
    """Free technician minutes from now to end of shift (lunch excluded)."""
    idle = 0
    for tech in world.technicians_for(store_id):
        if not tech.available:
            continue
        busy = sorted([*spans.get(tech.id, []), *((b.start, b.end) for b in tech.shift.breaks)])
        t = max(now, tech.shift.start)
        for start, end in busy:
            if end <= t:
                continue
            if start > t:
                idle += min(start, tech.shift.end) - t
            t = max(t, end)
            if t >= tech.shift.end:
                break
        if t < tech.shift.end:
            idle += tech.shift.end - t
    return idle


def _current_spans(world: World, store_id: str) -> dict[str, list[tuple[Minute, Minute]]]:
    spans: dict[str, list[tuple[Minute, Minute]]] = {}
    for ro in world.ros_for(store_id):
        if ro.status in OPEN_STATUSES and ro.tech_id and ro.start is not None and ro.end is not None:
            if ro.status == ROStatus.WAITING_ON_PARTS:
                continue  # the tech isn't working on it while it waits
            spans.setdefault(ro.tech_id, []).append((ro.start, ro.end))
    return spans


def current_metrics(world: World, store_id: str, now: Minute) -> PlanMetrics:
    risks = [r for r in world.risks.values() if r.store_id == store_id and r.level != RiskLevel.GREEN]
    stalls = sum(1 for r in risks if r.stalled or any(pc.coverage == "short" for pc in r.parts))
    late = [
        ro
        for ro in world.ros_for(store_id)
        if ro.status in OPEN_STATUSES and not ro.is_flex and ro.end is not None and ro.end > ro.promise_time
    ]
    hours = sum(
        ln.flat_rate_hours
        for ro in world.ros_for(store_id)
        if ro.start is not None
        and ro.end is not None
        and ro.status in OPEN_STATUSES
        and ro.status != ROStatus.WAITING_ON_PARTS
        for ln in ro.lines
    )
    return PlanMetrics(
        idle_tech_minutes=_tech_idle(world, store_id, _current_spans(world, store_id), now),
        stalls=stalls,
        late_jobs=len(late),
        lateness_minutes=sum((ro.end or 0) - ro.promise_time for ro in late),
        at_stake=round(sum(r.cost_of_delay for r in risks), 2),
        billable_hours=round(hours, 1),
    )


# --- Building a plan ------------------------------------------------------------------------------------


def _resolve_pool(world: World, problem: Problem, sol: Solution) -> dict[str, str]:
    """Give each overflow placement a concrete lift (keep a job's current lift when it's free)."""
    taken: dict[str, list[Interval]] = {b: [] for b in problem.pool}
    for b in problem.busy:
        if b.bay_id == POOL and b.ro_id is not None:
            held = world.repair_orders[b.ro_id].bay_id
            if held in taken:
                taken[held].append(Interval(start=b.start, end=b.end))
    out: dict[str, str] = {}
    for pl in sorted((p for p in sol.placements.values() if p.bay_id == POOL), key=lambda p: p.start):
        ro = world.repair_orders[pl.ro_id]
        order = sorted(problem.pool, key=lambda b: (b != ro.bay_id, b))
        for bay in order:
            if all(pl.end <= iv.start or iv.end <= pl.start for iv in taken[bay]):
                taken[bay].append(Interval(start=pl.start, end=pl.end))
                out[pl.ro_id] = bay
                break
        else:  # the cumulative constraint guarantees a slot; this is a safety net
            out[pl.ro_id] = order[0]
    return out


def _choice_reason(problem: Problem, sol: Solution, ro_id: str) -> str:
    job = next((j for j in problem.jobs if j.ro.id == ro_id), None)
    if job is None:
        return ""
    for need in job.parts:
        chosen = sol.choices.get((ro_id, need.line_id, need.part_no))
        choice = next((c for c in need.choices if c.option_id == chosen), None)
        if choice is not None:
            return f"the {need.description.lower()} is ready {clock(choice.ready)} ({choice.label.lower()})"
    return job.release_reason


def _change(world: World, ro: RepairOrder, pl: Placement, bay: str, why: str = "") -> PlanChange | None:
    tech = world.technicians[pl.tech_id]
    after = Assignment(ro_id=ro.id, tech_id=pl.tech_id, bay_id=bay, start=pl.start, end=pl.end)
    before = (
        Assignment(ro_id=ro.id, tech_id=ro.tech_id, bay_id=ro.bay_id, start=ro.start, end=ro.end)
        if ro.tech_id and ro.bay_id and ro.start is not None and ro.end is not None
        else None
    )
    bay_name = world.bays[bay].name
    what = (
        ro.lines[-1].description.lower()
        if ro.status == ROStatus.WAITING_ON_PARTS
        else ro.lines[0].description
    )
    who = f"{tech.name.split()[0]} in {bay_name}"
    if ro.status == ROStatus.WAITING_ON_PARTS:
        return PlanChange(
            ro_id=ro.id,
            ro_number=ro.number,
            kind="resumed",
            before=before,
            after=after,
            note=f"Resume RO {ro.number} ({what}) at {clock(pl.start)}"
            + (f" once {why}" if why else "")
            + f": {who}, done by {clock(pl.end)}.",
        )
    if before is None:
        return PlanChange(
            ro_id=ro.id,
            ro_number=ro.number,
            kind="scheduled",
            after=after,
            note=f"Fill {clock(pl.start)}–{clock(pl.end)} with RO {ro.number} ({what}, "
            f"{ro.vehicle_label}): {who}.",
        )
    moved_time = abs(pl.start - (before.start or 0)) >= 5
    moved_res = before.tech_id != pl.tech_id or before.bay_id != bay
    if not moved_time and not moved_res:
        return None
    if moved_res and not moved_time:
        return PlanChange(
            ro_id=ro.id,
            ro_number=ro.number,
            kind="reassigned",
            before=before,
            after=after,
            note=f"Hand RO {ro.number} to {who} at {clock(pl.start)}.",
        )
    shift = pl.start - (before.start or 0)
    kind = "pulled_forward" if shift < 0 else "pushed_later"
    verb = "Pull" if shift < 0 else "Push"
    direction = "earlier" if shift < 0 else "later"
    return PlanChange(
        ro_id=ro.id,
        ro_number=ro.number,
        kind=kind,
        before=before,
        after=after,
        note=f"{verb} RO {ro.number} ({what}) {duration(abs(shift))} {direction} to {clock(pl.start)}: {who}"
        + (f" because {why}" if why and shift > 0 else "")
        + ".",
    )


def make_plan(world: World, problem: Problem, sol: Solution) -> Plan:
    if sol.status in ("infeasible", "timeout"):
        raise PlanError("no feasible plan: the constraints (or a pinned move) can't all be met")
    pool_bays = _resolve_pool(world, problem, sol)
    assignments: list[Assignment] = []
    diff: list[PlanChange] = []
    spans: dict[str, list[tuple[Minute, Minute]]] = {}
    for ro in world.ros_for(problem.store_id):
        if ro.status == ROStatus.IN_PROGRESS and ro.tech_id and ro.start is not None and ro.end is not None:
            spans.setdefault(ro.tech_id, []).append((ro.start, ro.end))
    for b in problem.busy:
        if b.frozen and b.tech_id:
            spans.setdefault(b.tech_id, []).append((b.start, b.end))
    for jid, pl in sorted(sol.placements.items(), key=lambda kv: kv[1].start):
        ro = world.repair_orders[jid]
        bay = pool_bays.get(jid, pl.bay_id)
        assignments.append(Assignment(ro_id=jid, tech_id=pl.tech_id, bay_id=bay, start=pl.start, end=pl.end))
        spans.setdefault(pl.tech_id, []).append((pl.start, pl.end))
        change = _change(world, ro, pl, bay, _choice_reason(problem, sol, jid))
        if change is not None:
            diff.append(change)
    for jid in sol.unscheduled:
        ro = world.repair_orders[jid]
        if ro.start is not None and not ro.is_flex:
            diff.append(
                PlanChange(
                    ro_id=jid,
                    ro_number=ro.number,
                    kind="unscheduled",
                    note=f"RO {ro.number} can't be finished today; offer the customer a new time.",
                )
            )

    labels: dict[str, str] = {}
    chosen: dict[str, str] = {}
    for (ro_id, line_id, part_no), option_id in sol.choices.items():
        key = f"{ro_id}|{line_id}|{part_no}"
        chosen[key] = option_id
        job = next(j for j in problem.jobs if j.ro.id == ro_id)
        need = next(n for n in job.parts if n.line_id == line_id and n.part_no == part_no)
        choice = next(c for c in need.choices if c.option_id == option_id)
        labels[key] = choice.label
        if not choice.in_flight:
            ro = world.repair_orders[ro_id]
            diff.append(
                PlanChange(
                    ro_id=ro_id,
                    ro_number=ro.number,
                    kind="source",
                    note=f"Get the {need.description.lower()} for RO {ro.number}: {choice.label}, "
                    f"ready {clock(choice.ready)}.",
                )
            )

    before = current_metrics(world, problem.store_id, problem.now)
    after_late = sum(
        max(0, pl.end - world.repair_orders[j].promise_time)
        for j, pl in sol.placements.items()
        if not world.repair_orders[j].is_flex
    )
    late_jobs = sum(
        1
        for j, pl in sol.placements.items()
        if not world.repair_orders[j].is_flex and pl.end > world.repair_orders[j].promise_time
    )
    hours = sum(ln.flat_rate_hours for j in sol.placements for ln in world.repair_orders[j].lines)
    hours += sum(
        ln.flat_rate_hours
        for ro in world.ros_for(problem.store_id)
        if ro.status == ROStatus.IN_PROGRESS
        for ln in ro.lines
    )
    after = PlanMetrics(
        idle_tech_minutes=_tech_idle(world, problem.store_id, spans, problem.now),
        stalls=0,
        late_jobs=late_jobs,
        lateness_minutes=after_late,
        at_stake=0.0,
        billable_hours=round(hours, 1),
    )
    recovered = before.idle_tech_minutes - after.idle_tech_minutes
    moves = sum(1 for c in diff if c.kind != "source")
    if moves == 0 and not chosen:
        headline = "The current plan is already the best one. Nothing to change."
    else:
        bits = []
        if before.stalls:
            bits.append(f"clears {before.stalls} parts {'risk' if before.stalls == 1 else 'risks'}")
        if recovered > 0:
            bits.append(f"recovers {duration(recovered)} of idle technician time")
        bits.append(f"{moves} schedule {'change' if moves == 1 else 'changes'}")
        headline = "This plan " + ", ".join(bits) + "."
        # Say plainly when the plan misses a customer's promise, and that they'll be told.
        late_now = [
            (late, a.end)
            for a in assignments
            if (late := world.repair_orders.get(a.ro_id)) is not None
            and not late.is_flex
            and a.end > late.promise_time
        ]
        for late, end in late_now[:2]:
            headline += (
                f" RO {late.number} would be ready {clock(end)},"
                f" after its {clock(late.promise_time)} promise;"
                " applying it drafts a text with the customer's options."
            )
        # A job that's short a part but starts too soon to move: say why it stays, and what helps.
        for b in problem.busy:
            risk = world.risks.get(b.ro_id or "")
            short = next((pc for pc in risk.parts if pc.coverage == "short"), None) if risk else None
            if b.frozen and "about to start" in b.reason and short is not None:
                stays = world.repair_orders[b.ro_id or ""]
                headline += (
                    f" RO {stays.number} starts too soon to move ({clock(b.start)}); its"
                    f" {short.description.lower()} is being sourced."
                )
                break
    world.plans_seq += 1
    plan = Plan(
        id=world.next_id("plan"),
        store_id=problem.store_id,
        version=world.plans_seq,
        base_version=world.version,
        created_at=problem.now,
        assignments=assignments,
        chosen_sources=chosen,
        source_labels=labels,
        objective=ObjectiveBreakdown(
            billable_hours=after.billable_hours,
            lateness_minutes=after_late,
            sourcing_cost=-sol.sourcing_value,
            churn=sol.churn,
            unscheduled=len(sol.unscheduled),
            idle_bay_minutes=after.idle_tech_minutes,
            total=round(sol.objective, 2),
        ),
        before=before,
        after=after,
        diff=diff,
        headline=headline,
        solve_status=sol.status,
        solver="greedy" if sol.status == "fallback" else "cpsat",
        solve_ms=sol.solve_ms,
        notes=sol.notes,
    )
    world.plans[plan.id] = plan
    return plan


# --- Applying a plan -----------------------------------------------------------------------------------


def apply_plan(world: World, plan: Plan, now: Minute, by: str) -> list[tuple[str, str, str, str]]:
    """Commit the schedule. Returns the sourcing choices still to execute: (ro, line, part, option)."""
    if plan.status != "proposed":
        raise PlanError(f"plan is {plan.status}")
    if plan.base_version != world.version:
        plan.status = "stale"
        raise PlanError("the shop changed since this plan was made; re-plan to get a fresh one")
    for a in plan.assignments:
        ro = world.repair_orders[a.ro_id]
        if ro.status == ROStatus.WAITING_ON_PARTS:
            ro.tech_id, ro.resume_at, ro.end = a.tech_id, a.start, a.end
        else:
            moved = (ro.tech_id, ro.bay_id, ro.start) != (a.tech_id, a.bay_id, a.start)
            ro.tech_id, ro.bay_id, ro.start, ro.end = a.tech_id, a.bay_id, a.start, a.end
            if ro.is_flex:
                reserve_ro(world, ro, now)
            if moved:
                world.note(
                    ro.id,
                    now,
                    "plan",
                    f"{by} applied a plan: {world.technicians[a.tech_id].name} in "
                    f"{world.bays[a.bay_id].name} at {clock(a.start)}.",
                )
    for change in plan.diff:
        if change.kind == "unscheduled":
            ro = world.repair_orders[change.ro_id]
            ro.start = ro.end = None
            ro.tech_id = ro.bay_id = None
            world.note(ro.id, now, "plan", "Moved off today's schedule by the plan.")
    for p in world.plans.values():
        if p.store_id == plan.store_id and p.status == "proposed" and p.id != plan.id:
            p.status = "discarded"
    plan.status = "applied"
    todo = []
    for key, option_id in plan.chosen_sources.items():
        if option_id.startswith("inflight:"):
            continue
        ro_id, line_id, part_no = key.split("|")
        todo.append((ro_id, line_id, part_no, option_id))
    return todo
