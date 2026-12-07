"""M5: the simulated shop floor, the live clock and disruptions, headless days, KPIs, Monte Carlo."""

from __future__ import annotations

import itertools

from fastapi.testclient import TestClient

from app.data.generator import build_random_day, build_world
from app.domain.events import Event, EventType
from app.domain.models import ROStatus
from app.engine.kpi import compute
from app.sim.disruptions import Trigger, random_agenda
from app.sim.handlers import ingest, tick
from app.sim.headless import Copilot, People, Reactive, run_day
from app.sim.montecarlo import build_report, summarize
from app.sim.world import World
from tests.conftest import auth


def play(w: World, step_id: str) -> None:
    step = next(s for s in w.script if s.id == step_id)
    ingest(
        w,
        Event(type=EventType(step.type), store_id="downtown", t=step.at, payload=w.script_payloads[step_id]),
    )


def run_until(w: World, t: int) -> None:
    for minute in range(w.clock.t + 5, t + 1, 5):
        tick(w, minute)


# --- The shop floor obeys physics --------------------------------------------------------------


def test_a_car_stuck_on_a_lift_holds_up_the_next_job_in_that_bay() -> None:
    w = build_world()
    play(w, "water-pump")
    stuck = w.ro_by_number("4460")
    assert stuck is not None and stuck.pinned and stuck.bay_id
    nxt = min(
        (
            r
            for r in w.ros_for("downtown")
            if r.bay_id == stuck.bay_id
            and r.start
            and r.start > w.clock.t
            and r.status in (ROStatus.SCHEDULED, ROStatus.CHECKED_IN)
        ),
        key=lambda r: r.start or 0,
    )
    planned = nxt.start
    assert planned is not None
    run_until(w, planned + 10)
    assert nxt.status != ROStatus.IN_PROGRESS and (nxt.start or 0) > planned
    assert any("stuck" in e.text for e in w.timelines[nxt.id])


def test_jobs_wait_for_their_tech_and_a_sick_tech_is_covered() -> None:
    w = build_world()
    tech = next(t for t in w.technicians_for("downtown") if t.id == "t-tom")
    ingest(
        w,
        Event(
            type=EventType.TECH_UNAVAILABLE,
            store_id="downtown",
            t=w.clock.t,
            payload={"technician_id": tech.id},
        ),
    )
    run_until(w, 12 * 60)
    for ro in w.ros_for("downtown"):
        if ro.status in (ROStatus.IN_PROGRESS, ROStatus.DONE):
            assert ro.tech_id != tech.id or (ro.completed_at or 0) <= w.clock.t
    busy: dict[str, list[tuple[int, int]]] = {}
    for seg in w.work_log:
        busy.setdefault(seg.tech_id, []).append((seg.start, seg.end or w.clock.t))
    for spans in busy.values():  # nobody works two jobs at once
        spans.sort()
        assert all(b[0] >= a[1] for a, b in itertools.pairwise(spans))


def test_a_waiting_job_resumes_when_its_part_arrives_even_without_a_plan() -> None:
    w = build_world()
    play(w, "water-pump")
    ro = w.ro_by_number("4460")
    assert ro is not None
    line = next(ln for ln in ro.lines if not ln.authorized)
    ingest(
        w,
        Event(
            type=EventType.AUTHORIZATION_RECORDED,
            store_id="downtown",
            t=w.clock.t,
            payload={"ro_id": ro.id, "line_id": line.id, "approved": True, "by": "Sam"},
        ),
    )
    draft = next(
        a for a in w.actions.values() if a.ro_number == "4460" and a.type.value == "transfer_request"
    )
    ingest(
        w,
        Event(
            type=EventType.ACTION_DECIDED,
            store_id="downtown",
            t=w.clock.t,
            payload={"action_id": draft.id, "decision": "approve", "by": "Sam"},
        ),
    )
    run_until(w, 13 * 60)
    assert ro.status in (ROStatus.IN_PROGRESS, ROStatus.DONE)
    assert any(e.text.startswith("Work resumed") for e in w.timelines[ro.id])


# --- KPIs and headless days --------------------------------------------------------------------


def test_kpis_add_up() -> None:
    w = build_world()
    run_until(w, 18 * 60)
    k = compute(w, "downtown")
    on_shift = sum((t.shift.end - t.shift.start) / 60 - 0.5 for t in w.technicians_for("downtown"))
    assert 0 <= k.idle_tech_hours <= on_shift
    assert k.promises_kept <= k.promises_due and 0 <= k.promise_kept_rate <= 1
    assert k.labor_gross_profit == round(k.flagged_hours * 1200 * 0.6, 2)


def test_seeded_days_and_baseline_runs_are_reproducible() -> None:
    a, b = build_random_day(7), build_random_day(7)
    assert [r.number for r in a.ros_for("downtown")] == [r.number for r in b.ros_for("downtown")]
    ta, tb = random_agenda(a, 7), random_agenda(b, 7)
    assert [(t.kind, t.at, t.ro) for t in ta] == [(t.kind, t.at, t.ro) for t in tb] and a.phantom == b.phantom
    ka = run_day(a, Reactive(People(7)), ta)
    kb = run_day(b, Reactive(People(7)), tb)
    assert ka == kb


def test_partspilot_beats_the_baseline_on_the_demo_day() -> None:
    results = {}
    for policy in (Reactive(People(42)), Copilot(People(42))):
        w = build_world()
        trig = [Trigger(kind=s.type, at=s.at, payload=dict(w.script_payloads[s.id])) for s in w.script]
        results[policy.name] = run_day(w, policy, trig)
    base, pilot = results["reactive"], results["partspilot"]
    assert pilot.promises_kept >= base.promises_kept
    assert pilot.stalls <= base.stalls
    assert pilot.idle_tech_hours < base.idle_tech_hours
    assert pilot.labor_gross_profit > base.labor_gross_profit
    assert pilot.caught_early >= 1 and base.caught_early == 0


def test_report_statistics() -> None:
    s = summarize([1.0, 2.0, 3.0, 4.0])
    assert s["mean"] == 2.5 and s["p50"] == 2.5 and s["ci95"][0] < 2.5 < s["ci95"][1]
    k = {"labor_gross_profit": 100.0, "idle_tech_hours": 10.0, "promise_kept_rate": 0.8, "stalls": 3}
    rows = [
        {
            "seed": 1,
            "policy": p,
            "kpis": {
                m: (k.get(m, 1.0) * (1.2 if p == "partspilot" else 1))
                for m in [
                    "idle_tech_hours",
                    "flagged_hours",
                    "labor_gross_profit",
                    "promise_kept_rate",
                    "stalls",
                    "stall_minutes",
                    "shortages",
                    "caught_early_rate",
                    "median_time_to_source",
                    "expedite_freight",
                    "unplanned_pushes",
                    "customer_moves",
                    "jobs_done",
                ]
            },
        }
        for p in ("reactive", "partspilot")
    ]
    report = build_report(rows, 1, 0.0)
    assert report["delta"]["labor_gross_profit"]["mean"] == 20.0 and report["annual_labor_gp"]["mean"] == 6000


# --- Live clock, disruptions, impact API -------------------------------------------------------


def _staff(client: TestClient) -> dict[str, str]:
    return auth(client.post("/api/sessions", json={"persona_id": "sm-downtown"}).json()["token"])


def test_clock_controls(client: TestClient) -> None:
    h = _staff(client)
    start = client.get("/api/sim/clock", headers=h).json()["t"]
    assert (
        client.post("/api/sim/clock", headers=h, json={"action": "step", "minutes": 30}).json()["t"]
        == start + 30
    )
    assert client.post("/api/sim/clock", headers=h, json={"action": "jump", "to": 600}).json()["t"] == 600
    assert client.post("/api/sim/clock", headers=h, json={"action": "jump", "to": 500}).status_code == 400
    assert client.post("/api/sim/clock", headers=h, json={"action": "play", "speed": 120}).json()["running"]
    paused = client.post("/api/sim/clock", headers=h, json={"action": "pause"}).json()
    assert not paused["running"] and paused["speed"] == 120
    board = client.get("/api/stores/downtown/board", headers=h).json()
    assert any(r["status"] == "done" for r in board["repair_orders"])
    elena = auth(
        client.post("/api/sessions/persona", headers=h, json={"persona_id": "cust-elena"}).json()["token"]
    )
    assert client.post("/api/sim/clock", headers=elena, json={"action": "pause"}).status_code == 403


def test_reviewing_a_plan_pauses_the_clock(client: TestClient) -> None:
    h = _staff(client)
    client.post("/api/sim/clock", headers=h, json={"action": "play", "speed": 60})
    plan = client.post("/api/stores/downtown/plan", headers=h, json={}).json()
    state = client.get("/api/sim/clock", headers=h).json()
    assert not state["running"] and state["paused_for"] == "reviewing a plan"
    client.post(f"/api/plans/{plan['id']}/discard", headers=h)
    assert client.get("/api/sim/clock", headers=h).json()["running"]
    client.post("/api/sim/clock", headers=h, json={"action": "pause"})


def test_disruption_menu_injects_real_events(client: TestClient) -> None:
    h = _staff(client)
    menu = {d["kind"]: d for d in client.get("/api/sim/disruptions", headers=h).json()}
    assert menu["walk_in"]["available"] and menu["no_show"]["available"]
    before = len(client.get("/api/stores/downtown/board", headers=h).json()["repair_orders"])
    out = client.post("/api/sim/disruptions", headers=h, json={"kind": "walk_in"}).json()
    assert out["event"]["type"] == "WALK_IN" and "walked in" in out["text"]
    after = client.get("/api/stores/downtown/board", headers=h).json()["repair_orders"]
    assert len(after) == before + 1
    walk = next(r for r in after if r["number"] == out["event"]["payload"]["ro"])
    assert walk["start"] is not None  # squeezed into the first gap
    assert client.post("/api/sim/disruptions", headers=h, json={"kind": "no_show"}).status_code == 200
    assert client.post("/api/sim/disruptions", headers=h, json={"kind": "nope"}).status_code == 404


def test_impact_today_compares_the_same_day_both_ways(client: TestClient) -> None:
    h = _staff(client)
    client.post("/api/scenario/script/book-brakes", headers=h)
    out = client.post("/api/impact/today", headers=h).json()
    assert out["events_replayed"] == 1 and out["scripted_ahead"] == 1
    base, pilot = out["reactive"]["kpis"], out["partspilot"]["kpis"]
    assert pilot["promises_kept"] >= base["promises_kept"] and pilot["stalls"] <= base["stalls"]
    assert len(out["partspilot"]["hourly"]) >= 9
    assert client.post("/api/impact/today", headers=h).json()["reactive"] == out["reactive"]  # cached


def test_plan_cache_never_crosses_worlds() -> None:
    from app.engine.optimizer.run import replan

    first = build_random_day(11)
    replan(first, "downtown", first.clock.t, seconds=0.5)
    del first
    second = build_random_day(12)
    _problem, solution = replan(second, "downtown", second.clock.t, seconds=0.5)
    assert all(ro_id in second.repair_orders for ro_id in solution.placements)
