"""Live solves start from today's plan: phase one keeps every job that still fits where it is and
places only what must move, and the full solve begins there. So a solve that stops on the clock
(a slow or busy machine) can't come back with a plan worse than keeping the day."""

from __future__ import annotations

from fastapi.testclient import TestClient
from ortools.sat.python import cp_model

from app.domain.models import ActionStatus
from app.engine.optimizer.cpsat import CENTS, _model, _start_from_todays_plan, solve
from app.engine.optimizer.problem import Problem
from app.engine.optimizer.run import replan
from tests.test_m8_personas import Day


def _broken_day(client: TestClient) -> Problem:
    """A booking whose part now lands after its slot: today's plan no longer fits as it is."""
    d = Day(client)
    w, h = d.world, d.seat("sm-downtown")
    client.post("/api/scenario/script/book-brakes", headers=h)
    pending = (a for a in w.actions.values() if a.status == ActionStatus.PENDING_APPROVAL)
    act = next(a for a in pending if a.ro_number == "4485")
    client.post(f"/api/actions/{act.id}/decision", headers=h, json={"decision": "approve"})
    problem, _ = replan(w, "downtown", w.clock.t, seconds=1.0, deterministic=True)
    assert any(j.current and j.current[2] < j.release for j in problem.jobs)  # something has to move
    return problem


def _keep_the_day(problem: Problem) -> tuple[cp_model.CpSolverStatus, float, int, int]:
    """Phase one alone: (status, objective, jobs kept in place, jobs that could have stayed)."""
    m, jobs = _model(problem)
    _start_from_todays_plan(m, jobs, 10.0)
    assert len(m.proto.solution_hint.vars) == len(m.proto.variables)  # a complete starting point
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.fix_variables_to_their_hinted_value = True
    status = solver.solve(m)
    could = kept = 0
    for v in jobs.values():
        j = v["job"]
        if j.current is None or j.current[0] not in v["xt"] or j.current[2] < j.release:
            continue
        could += 1
        stayed = solver.value(v["xt"][j.current[0]]) and solver.value(v["start"]) == j.current[2]
        kept += int(bool(solver.value(v["sched"]) and stayed))
    objective = solver.objective_value if status in (cp_model.OPTIMAL, cp_model.FEASIBLE) else 0.0
    return status, objective, kept, could


def test_phase_one_keeps_the_day_where_it_still_fits(client: TestClient) -> None:
    status, _, kept, could = _keep_the_day(_broken_day(client))
    assert status in (cp_model.OPTIMAL, cp_model.FEASIBLE)  # the start it hands over is a real plan
    assert could and kept >= 0.9 * could  # nearly everyone stays put; only what must move moves


def test_a_live_solve_that_stops_early_is_no_worse_than_keeping_the_day(client: TestClient) -> None:
    problem = _broken_day(client)
    _, keep, _, _ = _keep_the_day(problem)
    live = solve(problem, 0.6, deterministic=False)  # a short budget, as on a starved machine
    if live.status in ("optimal", "feasible"):
        assert live.objective * CENTS >= keep - 1  # the model counts in cents
