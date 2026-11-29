"""M3: joint optimizer feasibility, the story re-plans, pins, apply/stale, what-if, resume."""

from __future__ import annotations

import itertools

import pytest
from fastapi.testclient import TestClient

from app.data.generator import build_world
from app.domain.events import Event, EventType
from app.domain.models import ActionType, ROStatus
from app.engine.eligibility import bay_fits, tech_can_do
from app.engine.optimizer.cpsat import Solution, fallback, solve
from app.engine.optimizer.planner import PlanError, make_plan
from app.engine.optimizer.problem import POOL, Pin, Problem, build_problem
from app.sim.handlers import ingest
from app.sim.world import World
from tests.conftest import auth


def step(w: World, step_id: str) -> None:
    s = next(x for x in w.script if x.id == step_id)
    ingest(w, Event(type=EventType(s.type), store_id="downtown", t=s.at, payload=w.script_payloads[step_id]))


@pytest.fixture
def booked() -> World:
    w = build_world()
    step(w, "book-brakes")
    return w


def assert_feasible(w: World, p: Problem, sol: Solution) -> None:
    """Every hard constraint, checked independently of the model."""
    assert sol.status in ("optimal", "feasible")
    jobs = {j.ro.id: j for j in p.jobs}
    by_tech: dict[str, list[tuple[int, int]]] = {}
    by_bay: dict[str, list[tuple[int, int]]] = {}
    for b in p.busy:
        if b.tech_id:
            by_tech.setdefault(b.tech_id, []).append((b.start, b.end))
        if b.bay_id and b.bay_id != POOL:
            by_bay.setdefault(b.bay_id, []).append((b.start, b.end))
    pool_load: list[tuple[int, int]] = [(b.start, b.end) for b in p.busy if b.bay_id == POOL]
    for jid, pl in sol.placements.items():
        job, ro = jobs[jid], w.repair_orders[jid]
        tech = w.technicians[pl.tech_id]
        assert tech_can_do(tech, ro) and pl.tech_id in job.durations
        assert pl.end - pl.start == job.durations[pl.tech_id]
        assert pl.start >= job.release and tech.shift.start <= pl.start and pl.end <= tech.shift.end
        if pl.bay_id == POOL:
            pool_load.append((job.pinned_bay_from or pl.start, pl.end))
        else:
            assert bay_fits(w.bays[pl.bay_id], ro)
            by_bay.setdefault(pl.bay_id, []).append((job.pinned_bay_from or pl.start, pl.end))
        by_tech.setdefault(pl.tech_id, []).append((pl.start, pl.end))
        for need in job.parts:
            chosen = sol.choices[(jid, need.line_id, need.part_no)]
            assert pl.start >= next(c.ready for c in need.choices if c.option_id == chosen)
    for spans in [*by_tech.values(), *by_bay.values()]:
        spans.sort()
        assert all(a[1] <= b[0] for a, b in itertools.pairwise(spans)), spans
    for t in range(p.now, p.close, 5):
        assert sum(1 for s, e in pool_load if s <= t < e) <= len(p.pool)


def test_booking_replan_is_feasible_and_fills_the_bay3_gap(booked: World) -> None:
    p = build_problem(booked, "downtown", booked.clock.t)
    sol = solve(p)
    assert_feasible(booked, p, sol)
    bay3 = [
        pl for pl in sol.placements.values() if pl.bay_id == "downtown-b3" and pl.start < 660 and pl.end > 570
    ]
    assert bay3, "something should use Bay 3 between 9:30 and 11:00"
    pads = next(k for k in sol.choices if booked.repair_orders[k[0]].number == "4485")
    assert sol.choices[pads].startswith("sister_store:northgate:shuttle")
    assert sol.lateness_minutes == 0 and sol.churn <= 4  # deterministic solver mode (see conftest)


def test_stall_replan_resumes_on_the_pinned_lift_before_the_promise(booked: World) -> None:
    step(booked, "water-pump")
    p = build_problem(booked, "downtown", booked.clock.t)
    sol = solve(p)
    assert_feasible(booked, p, sol)
    ro = booked.ro_by_number("4460")
    assert ro is not None
    pl = sol.placements[ro.id]  # the stalled car gets finished today...
    assert pl.bay_id == "downtown-b1"  # ...on the lift it's already on
    pump = next(v for k, v in sol.choices.items() if k[0] == ro.id)
    assert pump.startswith("sister_store:westside:")  # nearest spare pump in the group
    ready = next(
        c.ready for j in p.jobs if j.ro.id == ro.id for n in j.parts for c in n.choices if c.option_id == pump
    )
    assert pl.start >= ready


def test_pins_are_honored_or_rejected(booked: World) -> None:
    ro = booked.ro_by_number("4471")
    assert ro is not None
    p = build_problem(booked, "downtown", booked.clock.t, [Pin(ro_id=ro.id, bay_id="downtown-b3", start=570)])
    sol = solve(p)
    assert_feasible(booked, p, sol)
    assert (sol.placements[ro.id].bay_id, sol.placements[ro.id].start) == ("downtown-b3", 570)
    ev = booked.ro_by_number("4475")  # EV job can't go on a general lift
    assert ev is not None
    bad = build_problem(booked, "downtown", booked.clock.t, [Pin(ro_id=ev.id, bay_id="downtown-b3")])
    with pytest.raises(PlanError):
        make_plan(booked, bad, solve(bad))


def test_fallback_keeps_the_day_and_picks_best_sources(booked: World) -> None:
    p = build_problem(booked, "downtown", booked.clock.t)
    plan = make_plan(booked, p, fallback(p))
    assert plan.solver == "greedy" and any(c.kind == "source" for c in plan.diff)


def test_apply_commits_sources_and_rejects_stale_plans(booked: World) -> None:
    p = build_problem(booked, "downtown", booked.clock.t)
    plan = make_plan(booked, p, solve(p))
    stale = make_plan(booked, p, solve(p))
    ingest(
        booked,
        Event(
            type=EventType.PLAN_APPLIED,
            store_id="downtown",
            t=booked.clock.t,
            payload={"plan_id": plan.id, "by": "Alex Rivera"},
        ),
    )
    assert plan.status == "applied" and stale.status == "discarded"
    moved = next(c for c in plan.diff if c.kind == "pulled_forward")
    assert booked.repair_orders[moved.ro_id].start == moved.after.start  # type: ignore[union-attr]
    assert any(x.ro_number == "4485" for x in booked.transfers.values())
    p2 = build_problem(booked, "downtown", booked.clock.t)
    again = make_plan(booked, p2, solve(p2))
    ingest(
        booked,
        Event(
            type=EventType.VENDOR_ETA_CHANGED,
            store_id="downtown",
            t=booked.clock.t,
            payload={"inbound_id": "in-ls-1400-pads", "eta_p50": 845, "eta_p80": 865},
        ),
    )
    with pytest.raises(ValueError, match="changed since"):
        ingest(
            booked,
            Event(
                type=EventType.PLAN_APPLIED,
                store_id="downtown",
                t=booked.clock.t,
                payload={"plan_id": again.id},
            ),
        )


def test_applied_resume_restarts_the_job_when_parts_arrive(booked: World) -> None:
    step(booked, "water-pump")
    ask = next(
        a for a in booked.actions.values() if a.type == ActionType.CUSTOMER_MSG and a.ro_number == "4460"
    )
    t = booked.clock.t
    ingest(
        booked,
        Event(
            type=EventType.ACTION_DECIDED,
            store_id="downtown",
            t=t,
            payload={"action_id": ask.id, "decision": "approve", "by": "Sam Patel"},
        ),
    )
    ingest(
        booked,
        Event(
            type=EventType.CUSTOMER_REPLIED,
            store_id="downtown",
            t=t,
            payload={"message_id": next(iter(booked.messages)), "option": 0},
        ),
    )
    p = build_problem(booked, "downtown", booked.clock.t)
    plan = make_plan(booked, p, solve(p))
    ingest(
        booked,
        Event(
            type=EventType.PLAN_APPLIED, store_id="downtown", t=booked.clock.t, payload={"plan_id": plan.id}
        ),
    )
    ro = booked.ro_by_number("4460")
    assert ro is not None and ro.resume_at is not None
    ingest(
        booked,
        Event(type=EventType.NO_SHOW, store_id="downtown", t=ro.resume_at + 5, payload={"ro_no": "4477"}),
    )
    assert ro.status == ROStatus.IN_PROGRESS
    assert any(e.text.startswith("Work resumed") for e in booked.timelines[ro.id])


def test_plan_and_what_if_api(client: TestClient) -> None:
    s = client.post("/api/sessions", json={"persona_id": "sm-downtown"}).json()
    h = auth(s["token"])
    client.post("/api/scenario/script/book-brakes", headers=h)
    client.post("/api/scenario/script/water-pump", headers=h)
    plan = client.post("/api/stores/downtown/plan", headers=h, json={}).json()
    assert plan["status"] == "proposed" and plan["headline"].startswith("This plan")
    assert any(c["kind"] == "resumed" and "once the water pump" in c["note"] for c in plan["diff"])
    src = client.get("/api/ros/ro-do-4460/sources", headers=h).json()[0]
    shuttle = next(o for o in src["options"] if o["method"] == "shuttle")
    wi = client.post(
        "/api/ros/ro-do-4460/what-if",
        headers=h,
        json={"line_id": src["line_id"], "part_no": src["part_no"], "option_id": shuttle["id"]},
    ).json()
    assert wi["base_choice"] and wi["summary"].startswith("Westside")
    assert ("less to the shop" in wi["summary"]) == (wi["delta"] <= -1)
    nora = client.post("/api/sessions/persona", headers=h, json={"persona_id": "pm-northgate"}).json()
    assert client.post("/api/stores/downtown/plan", headers=auth(nora["token"]), json={}).status_code == 403
    applied = client.post(f"/api/plans/{plan['id']}/apply", headers=h).json()
    assert applied["status"] == "applied"
