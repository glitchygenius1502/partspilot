"""Joint CP-SAT re-planner: which part source, which technician, which bay, what time.

Maximize   labor gross profit of work done today
         + net value of each sourcing choice (parts margin - friction)
         - lateness against promise times (waiters weigh more)
         - churn (moving jobs people already planned around)
         - unscheduled customer work
subject to skills/certs, bay equipment, shifts and lunches, in-progress work, pinned lifts,
parts-ready times of the chosen source, and any user pins. Money is in cents.
"""

from __future__ import annotations

import os
import time
from dataclasses import dataclass, field
from typing import Any

from ortools.sat.python import cp_model

from app.config import get_settings
from app.engine.optimizer.problem import POOL, Job, Problem
from app.money import WEIGHT as W

CENTS = 100
GRID = 5
WORKERS = max(4, min(12, (os.cpu_count() or 4) - 2))
DETERMINISTIC_UNITS_PER_S = 1.0  # single-worker CP-SAT work units per second of budget
# Customer promises outrank internal work: an hour late on a drop-off costs more than a two-hour
# recon is worth today, so backlog only ever fills time customers don't need. Weights are rupees,
# carried over from their dollar tuning at the labour-profit ratio (app/money.py).
LATE_PER_MIN = {True: 3.00 * W, False: 1.50 * W}  # waiter, drop-off (₹ per minute late)
BREACH = {
    True: 250.0 * W,
    False: 150.0 * W,
}  # fixed cost of missing a promise at all (CSI, a call, maybe a loaner)
SWITCH_PENALTY = 45.0 * W  # moving a planned job to another tech or bay
LATER_PER_MIN = 1.00 * W  # pushing planned work later (customers and techs planned around it)
EARLIER_PER_MIN = 0.10 * W  # pulling planned work earlier (cheap: customers like early)
HANDOFF_PENALTY = 25.0 * W  # a different tech picking up a half-done job
MOVE_FIXED = 10.0 * W  # any time move at all: people have to be told
EARLY_BONUS_PER_MIN = 0.01 * W  # tie-breaker: finish customer work earlier when it's free to
UNSCHEDULED_PENALTY = 800.0 * W  # telling a customer "not today", on top of the lost labor
OVERNIGHT_PENALTY = (
    450.0 * W  # a torn-down car stuck overnight: rental, CSI hit, and its lift blocked tomorrow morning
)


@dataclass
class Placement:
    ro_id: str
    tech_id: str
    bay_id: str
    start: int
    end: int


@dataclass
class Solution:
    status: str  # optimal | feasible | infeasible | timeout
    placements: dict[str, Placement]
    unscheduled: list[str]
    choices: dict[tuple[str, str, str], str]  # (ro_id, line_id, part_no) -> option_id
    objective: float
    labor_value: float
    lateness_minutes: int
    sourcing_value: float
    churn: int
    solve_ms: int
    notes: list[str] = field(default_factory=list)


def _horizon(p: Problem) -> int:
    return max(end for end, _ in ((s[1], 0) for s in p.techs.values())) if p.techs else p.close


REPAIR_ROUNDS = 6  # drop the jobs that can't stay put, a conflict at a time
REPAIR_MAX_S = 1.0  # phase one's share of a live solve, at most


def _start_from_todays_plan(
    m: cp_model.CpModel, vars_by_job: dict[str, dict[str, Any]], seconds: float
) -> None:
    """Phase one of a live solve: today's plan, kept wherever it still fits, with only what must
    move placed afresh. Almost everything is fixed, so it's quick; the full solve then starts from
    it as a complete hint, so a starved machine can't come back with something worse than keeping
    the day. CP-SAT names the jobs that can't stay (assumptions), and those are freed."""
    trial = m.clone()
    keep: dict[int, str] = {}
    for jid, v in vars_by_job.items():
        j: Job = v["job"]
        if j.current is None:
            continue
        tech0, bay0, start0 = j.current
        if tech0 not in v["xt"] or start0 < j.release or start0 % GRID:
            continue  # it has to move: let phase one place it
        lit = trial.new_bool_var(f"keep_{jid}")
        trial.add(trial.get_int_var_from_proto_index(v["start"].index) == start0).only_enforce_if(lit)
        trial.add(trial.get_bool_var_from_proto_index(v["xt"][tech0].index) == 1).only_enforce_if(lit)
        if bay0 in v["yb"]:
            ys = [trial.get_bool_var_from_proto_index(y.index) for y in v["yb"][bay0]]
            trial.add(sum(ys) == 1).only_enforce_if(lit)
        keep[lit.index] = jid
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1  # assumptions need a single worker
    solver.parameters.random_seed = 7
    deadline = time.perf_counter() + seconds
    kept = dict(keep)
    for _ in range(REPAIR_ROUNDS):
        left = deadline - time.perf_counter()
        if left <= 0:
            return
        trial.clear_assumptions()
        trial.add_assumptions([trial.get_bool_var_from_proto_index(i) for i in kept])
        solver.parameters.max_time_in_seconds = left
        status = solver.solve(trial)
        if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            n = len(m.proto.variables)
            values = list(solver.response_proto.solution)[:n]  # the trial's own keep flags come last
            m.clear_hints()
            hint = m.proto.solution_hint
            hint.vars.extend(range(n))
            hint.values.extend(values)
            return
        if status != cp_model.INFEASIBLE:
            return  # out of time: the full solve goes ahead from the partial hint
        core = set(solver.sufficient_assumptions_for_infeasibility())
        if not core & kept.keys():
            return
        for i in core:
            kept.pop(i, None)


def _model(p: Problem) -> tuple[cp_model.CpModel, dict[str, dict[str, Any]]]:
    """The whole day as one CP-SAT model, and each job's variables."""
    m = cp_model.CpModel()
    horizon = _horizon(p)  # nothing can run past the last shift
    tech_ivs: dict[str, list[cp_model.IntervalVar]] = {t: [] for t in p.techs}
    bay_ivs: dict[str, list[cp_model.IntervalVar]] = {b: [] for b in p.bays}
    obj: list[cp_model.LinearExprT] = []

    for b in p.busy:
        size = b.end - b.start
        if size <= 0:
            continue
        if b.tech_id in tech_ivs:
            tech_ivs[b.tech_id].append(m.new_fixed_size_interval_var(b.start, size, f"busy_t_{b.reason}"))
        if b.bay_id in bay_ivs:
            bay_ivs[b.bay_id].append(m.new_fixed_size_interval_var(b.start, size, f"busy_b_{b.reason}"))

    vars_by_job: dict[str, dict[str, Any]] = {}
    pins = {pin.ro_id: pin for pin in p.pins}
    for j in p.jobs:
        jid = j.ro.id
        if not j.durations or not j.bays:
            continue
        sched = m.new_bool_var(f"sched_{jid}")
        shortest = min(j.durations.values())
        latest = horizon - shortest
        if j.release > latest:
            continue  # can't fit today no matter what; reported as unscheduled below
        # Starts live on the 5-minute grid: same plans, a fifth of the search space.
        k = m.new_int_var(-(-j.release // GRID), latest // GRID, f"k_{jid}")
        start = m.new_int_var(j.release, latest, f"s_{jid}")
        m.add(start == GRID * k)
        dur = m.new_int_var(shortest, max(j.durations.values()), f"d_{jid}")
        end = m.new_int_var(j.release + shortest, horizon, f"e_{jid}")
        m.add(end == start + dur)

        xt: dict[str, cp_model.IntVar] = {}
        yb: dict[str, list[cp_model.IntVar]] = {}
        for tech, d in j.durations.items():
            shift_start, shift_end, _ = p.techs[tech]
            lit = m.new_bool_var(f"x_{jid}_{tech}")
            xt[tech] = lit
            tech_ivs[tech].append(m.new_optional_fixed_size_interval_var(start, d, lit, f"it_{jid}_{tech}"))
            m.add(dur == d).only_enforce_if(lit)
            m.add(start >= shift_start).only_enforce_if(lit)
            m.add(start + d <= shift_end).only_enforce_if(lit)
            if j.pinned_bay_from is not None:
                continue  # the bay is fixed: the car is already on that lift (handled below)
            # Where this tech would do it: their own bay, shared equipment, or an overflow lift.
            home = p.homes.get(tech)
            options = [b for b in j.bays if b in (home, POOL) or b in p.shared]
            if not options:
                m.add(lit == 0)
                continue
            bay_lits = []
            for bay in options:
                y = m.new_bool_var(f"y_{jid}_{tech}_{bay}")
                bay_lits.append(y)
                yb.setdefault(bay, []).append(y)
                bay_ivs[bay].append(
                    m.new_optional_fixed_size_interval_var(start, d, y, f"ib_{jid}_{tech}_{bay}")
                )
            m.add(sum(bay_lits) == lit)
        m.add(sum(xt.values()) == sched)
        if j.pinned_bay_from is not None:
            # A stalled car holds its lift from now until it's finished, or all day if it isn't.
            bay = j.bays[0]
            hold_end = m.new_int_var(j.pinned_bay_from, horizon, f"hold_end_{jid}")
            m.add(hold_end == end).only_enforce_if(sched)
            m.add(hold_end == horizon).only_enforce_if(~sched)
            hold = m.new_int_var(0, horizon, f"hold_{jid}")
            m.add(hold == hold_end - j.pinned_bay_from)
            bay_ivs[bay].append(m.new_interval_var(j.pinned_bay_from, hold, hold_end, f"hold_iv_{jid}"))
            fixed = m.new_bool_var(f"y_{jid}_fixed_{bay}")
            m.add(fixed == sched)
            yb[bay] = [fixed]

        # Parts: choose one source per short part; the job can't start before it's here.
        zs: dict[tuple[str, str, str], dict[str, cp_model.IntVar]] = {}
        for need in j.parts:
            key = (jid, need.line_id, need.part_no)
            if not need.choices:
                m.add(sched == 0)
                continue
            lits = {}
            for c in need.choices:
                lit = m.new_bool_var(f"z_{jid}_{c.option_id}")
                lits[c.option_id] = lit
                m.add(start >= c.ready).only_enforce_if(lit)
                obj.append(round(c.net_value * CENTS) * lit)
            m.add_exactly_one(lits.values())
            best = max(need.choices, key=lambda c: c.net_value - 0.5 * max(0, c.ready - j.release))
            m.add_hint(lits[best.option_id], 1)
            if key in p.forced and p.forced[key] in lits:
                m.add(lits[p.forced[key]] == 1)
            zs[key] = lits

        # Value of doing the work today; penalty for leaving customer work undone.
        obj.append(round(j.value * CENTS) * sched)
        if j.must:
            obj.append(-round(UNSCHEDULED_PENALTY * CENTS) * (1 - sched))
        elif j.kind == "resume":
            obj.append(-round(OVERNIGHT_PENALTY * CENTS) * (1 - sched))

        late = m.new_int_var(0, horizon, f"late_{jid}")
        m.add(late >= end - j.promise).only_enforce_if(sched)
        breach = m.new_bool_var(f"breach_{jid}")
        m.add(late <= horizon * breach)
        obj.append(-round(LATE_PER_MIN[j.waiter] * CENTS) * late)
        obj.append(-round(BREACH[j.waiter] * CENTS) * breach)
        if j.preferred_tech and j.preferred_tech in xt:
            obj.append(-round(HANDOFF_PENALTY * CENTS) * (sched - xt[j.preferred_tech]))
        if j.kind != "flex":
            obj.append(-round(EARLY_BONUS_PER_MIN * CENTS) * start)

        churn: tuple[cp_model.IntVar, cp_model.IntVar, cp_model.IntVar] | None = None
        if j.current is not None:
            tech0, bay0, start0 = j.current
            moved_t = m.new_bool_var(f"mt_{jid}")
            moved_b = m.new_bool_var(f"mb_{jid}")
            if tech0 in xt:
                m.add(moved_t == 1 - xt[tech0])
            else:
                m.add(moved_t == 1)
            if bay0 in yb:
                m.add(moved_b == 1 - sum(yb[bay0]))
            else:
                m.add(moved_b == 1)
            later = m.new_int_var(0, horizon, f"later_{jid}")
            earlier = m.new_int_var(0, horizon, f"earlier_{jid}")
            m.add(start - start0 == later - earlier)
            dev = m.new_int_var(0, horizon, f"dev_{jid}")
            m.add(dev == later + earlier)
            obj.append(-round(SWITCH_PENALTY * CENTS) * (moved_t + moved_b))
            obj.append(-round(LATER_PER_MIN * CENTS) * later)
            obj.append(-round(EARLIER_PER_MIN * CENTS) * earlier)
            moved_time = m.new_bool_var(f"mtime_{jid}")
            m.add(dev <= horizon * moved_time)
            obj.append(-round(MOVE_FIXED * CENTS) * moved_time)
            churn = (moved_t, moved_b, dev)
            # Seed the search with today's plan.
            m.add_hint(start, min(max(j.release, start0), latest) // GRID * GRID)
            if tech0 in xt:
                m.add_hint(xt[tech0], 1)
            if bay0 in yb and tech0 in xt:
                for y in yb[bay0]:
                    if y.name.startswith(f"y_{jid}_{tech0}_"):
                        m.add_hint(y, 1)

        if j.kind == "resume" and j.durations:
            # Suggest the obvious move: the original tech picks it back up as soon as the part is here.
            m.add_hint(sched, 1)
            if j.preferred_tech in xt:
                m.add_hint(xt[j.preferred_tech], 1)

        pin = pins.get(jid)
        if pin is not None:
            m.add(sched == 1)
            if pin.bay_id and pin.bay_id in yb:
                m.add(sum(yb[pin.bay_id]) == 1)
            elif pin.bay_id:
                m.add(sched == 0)  # incompatible bay: makes the pin infeasible, reported to the user
            if pin.tech_id and pin.tech_id in xt:
                m.add(xt[pin.tech_id] == 1)
            if pin.start is not None:
                m.add(start == pin.start)

        vars_by_job[jid] = {
            "sched": sched,
            "start": start,
            "end": end,
            "xt": xt,
            "yb": yb,
            "zs": zs,
            "late": late,
            "churn": churn,
            "job": j,
        }

    for ivs in tech_ivs.values():
        m.add_no_overlap(ivs)
    for bay, ivs in bay_ivs.items():
        if bay == POOL:
            if ivs:
                m.add_cumulative(ivs, [1] * len(ivs), len(p.pool))
        else:
            m.add_no_overlap(ivs)
    m.maximize(sum(obj))
    return m, vars_by_job


def solve(p: Problem, time_limit: float = 3.0, deterministic: bool | None = None) -> Solution:
    started = time.perf_counter()
    m, vars_by_job = _model(p)
    solver = cp_model.CpSolver()
    solver.parameters.random_seed = 7
    if get_settings().solver_deterministic if deterministic is None else deterministic:
        solver.parameters.num_workers = 1
        solver.parameters.max_deterministic_time = time_limit * DETERMINISTIC_UNITS_PER_S
        # A wide safety net only: the work budget above decides, so a busy machine gives the same answer.
        solver.parameters.max_time_in_seconds = time_limit * 200
    else:
        # Live solves stop on the clock, so on a slow machine they'd stop at whatever came first:
        # start them from today's plan instead (the deterministic mode does a fixed amount of work).
        repair_from = time.perf_counter()
        _start_from_todays_plan(m, vars_by_job, min(REPAIR_MAX_S, time_limit / 4))
        solver.parameters.max_time_in_seconds = max(0.1, time_limit - (time.perf_counter() - repair_from))
        solver.parameters.num_workers = WORKERS
    status = solver.solve(m)
    ms = round((time.perf_counter() - started) * 1000)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return Solution(
            "infeasible" if status == cp_model.INFEASIBLE else "timeout", {}, [], {}, 0.0, 0.0, 0, 0.0, 0, ms
        )

    placements: dict[str, Placement] = {}
    unscheduled: list[str] = [j.ro.id for j in p.jobs if j.ro.id not in vars_by_job]
    choices: dict[tuple[str, str, str], str] = {}
    labor = sourcing = 0.0
    late_total = churn_total = 0
    for jid, v in vars_by_job.items():
        job: Job = v["job"]
        if not solver.value(v["sched"]):
            unscheduled.append(jid)
            continue
        tech = next(t for t, lit in v["xt"].items() if solver.value(lit))
        bay = next(b for b, lits in v["yb"].items() if any(solver.value(y) for y in lits))
        placements[jid] = Placement(jid, tech, bay, solver.value(v["start"]), solver.value(v["end"]))
        labor += job.value
        late_total += solver.value(v["late"])
        for key, lits in v["zs"].items():
            chosen = next(o for o, lit in lits.items() if solver.value(lit))
            choices[key] = chosen
            need = next(n for n in job.parts if (jid, n.line_id, n.part_no) == key)
            sourcing += next(c.net_value for c in need.choices if c.option_id == chosen)
        if v["churn"] is not None:
            mt, mb, dev = v["churn"]
            churn_total += int(solver.value(mt) or solver.value(mb) or solver.value(dev) > 15)
    gap = abs(solver.best_objective_bound - solver.objective_value) / max(1.0, abs(solver.objective_value))
    return Solution(
        "optimal" if status == cp_model.OPTIMAL else "feasible",
        placements,
        unscheduled,
        choices,
        solver.objective_value / CENTS,
        round(labor, 2),
        late_total,
        round(sourcing, 2),
        churn_total,
        ms,
        notes=[f"optimality gap {gap:.1%}"],
    )


def fallback(p: Problem) -> Solution:
    """When CP-SAT can't answer in time: keep today's plan and take each part's best-ranked source."""
    placements: dict[str, Placement] = {}
    choices: dict[tuple[str, str, str], str] = {}
    for j in p.jobs:
        for need in j.parts:
            if need.choices:
                choices[(j.ro.id, need.line_id, need.part_no)] = max(
                    need.choices, key=lambda c: c.net_value
                ).option_id
        if j.current is not None:
            tech, bay, start = j.current
            if tech in j.durations:
                placements[j.ro.id] = Placement(j.ro.id, tech, bay, start, start + j.durations[tech])
    unscheduled = [j.ro.id for j in p.jobs if j.ro.id not in placements]
    return Solution(
        "fallback",
        placements,
        unscheduled,
        choices,
        0.0,
        0.0,
        0,
        0.0,
        0,
        0,
        notes=["Optimizer ran out of time; kept today's plan and took the best-ranked sources."],
    )
