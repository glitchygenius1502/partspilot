"""Regression tests for the v3 review's findings: each one failed before its fix."""

from __future__ import annotations

import random
import time

import pytest
from fastapi.testclient import TestClient

from app.api.routes_intake import _current
from app.domain.events import Event, EventType
from app.domain.intake import QuoteIn
from app.domain.lot import LotStatus
from app.domain.models import ActionStatus, ROStatus
from app.engine.intake import quote
from app.engine.optimizer.run import replan
from app.engine.policy import DISPATCHER
from app.ratelimit import RateLimit
from app.sim.disruptions import inject
from app.sim.handlers import ingest
from tests.test_m8_personas import Day
from tests.test_v3_dispatch import disrupt, seat


@pytest.mark.anyio
async def test_a_soonest_booking_moves_the_yielding_backlog_off_its_slot() -> None:
    sctx, _ = seat("sm-downtown")
    s, w = sctx.session, sctx.session.world
    disrupt(s, "no_show")
    assert (await s.dispatcher.look("downtown")).outcome == "applied"  # backlog now fills idle time
    flex = next(
        r
        for r in w.ros_for("downtown")
        if r.is_flex and r.status == ROStatus.SCHEDULED and r.start is not None
    )
    start = flex.start or 0
    ingest(
        w,
        Event(
            type=EventType.WALK_IN,
            store_id="downtown",
            t=w.clock.t,
            payload={
                "ro": "5001",
                "cust": "Walk-in",
                "veh": ["camry25", 2019, "", 40000],
                "ops": ["OIL-SYN"],
                "waiter": True,
                "arrive": "7:45",
                "promise": "11:00",
                "tech": flex.tech_id,
                "bay": flex.bay_id,
                "start": f"{start // 60}:{start % 60:02d}",
                "bump": [flex.id],
            },
        ),
    )
    assert flex.start is None and flex.bay_id is None  # back in the backlog: no double-booking
    assert any("back in the backlog" in e.text for e in w.timelines[flex.id])


def test_a_quote_is_rechecked_once_the_clock_has_moved(client: TestClient) -> None:
    d = Day(client)
    w = d.world
    q = quote(w, "downtown", QuoteIn(model="Camry", year=2019, concern="oil change", waiter=True), "quo-t")
    q.created_at -= 30  # quoted half an hour ago, nothing else changed

    class Seat:
        session = client.app.state.sessions.get(d.sid)  # type: ignore[attr-defined]

    Seat.session.quotes[q.id] = q
    fresh = _current(Seat(), q, q.options[0].id)  # type: ignore[arg-type]
    assert Seat.session.quotes[q.id].created_at == w.clock.t and fresh.start >= w.clock.t


def test_the_replan_cache_never_serves_a_plan_for_an_earlier_minute() -> None:
    sctx, _ = seat("sm-downtown")
    w = sctx.session.world
    first, _ = replan(w, "downtown", w.clock.t)
    later, _ = replan(w, "downtown", w.clock.t + 15)  # same shop, later minute
    assert later.now > first.now


@pytest.mark.anyio
async def test_the_quiet_period_starts_when_a_person_applies_a_plan(client: TestClient) -> None:
    d = Day(client)
    h = d.seat("sm-downtown")
    session = client.app.state.sessions.get(d.sid)  # type: ignore[attr-defined]
    client.post("/api/scenario/script/book-brakes", headers=h)
    plan = client.post("/api/stores/downtown/plan", headers=h, json={}).json()
    before = len(d.world.events)
    assert client.post(f"/api/plans/{plan['id']}/apply", headers=h).status_code == 200
    for e in d.world.events[before:]:
        session.dispatcher._note(e)
    assert "downtown" in session.dispatcher._human_at
    w = d.world
    event, _ = inject(w, "no_show", random.Random("quiet"))
    ingest(w, event)
    look = client.portal.call(session.dispatcher.look, "downtown")  # type: ignore[union-attr]
    if look.action_id:  # anything it proposes now waits for a person
        assert w.actions[look.action_id].status == ActionStatus.PENDING_APPROVAL


@pytest.mark.anyio
async def test_approving_a_re_plan_that_changed_underneath_asks_again(client: TestClient) -> None:
    d = Day(client)
    h = d.seat("sm-downtown")
    session = client.app.state.sessions.get(d.sid)  # type: ignore[attr-defined]
    w = d.world
    event, _ = inject(w, "tech_out", random.Random("changed"))
    ingest(w, event)
    look = client.portal.call(session.dispatcher.look, "downtown")  # type: ignore[union-attr]
    card = w.actions[look.action_id or ""]
    old = w.plans[str(card.executes["payload"]["plan_id"])]  # type: ignore[index]
    old.diff, old.base_version = [], -1  # what the person saw moved nothing; and it's stale now
    res = client.post(f"/api/actions/{card.id}/decision", headers=h, json={"decision": "approve"})
    assert res.status_code == 409 and "approve again" in res.json()["detail"]
    assert card.status == ActionStatus.PENDING_APPROVAL and card.proposed_by == DISPATCHER


def test_lot_updates_validate_first_dedupe_and_keep_sold_cars_sold(client: TestClient) -> None:
    d = Day(client)
    jl = d.seat("lot-jordan")
    unit = d.world.lot["U2412"]
    before = (unit.place, unit.status, unit.seen_days_ago)
    bad = client.post(
        "/api/stores/downtown/lot/updates",
        headers=jl,
        json={"stock_no": "U2412", "zone": "B", "row": 1, "spot": 3, "ops": ["BOGUS"], "hold": True},
    )
    assert bad.status_code == 422 or bad.status_code == 409
    assert (unit.place, unit.status, unit.seen_days_ago) == before  # refused means untouched
    ok = client.post(
        "/api/stores/downtown/lot/updates", headers=jl, json={"stock_no": "U2412", "ops": ["WIPER", "WIPER"]}
    ).json()
    assert [ln.op_code for ln in d.world.repair_orders[ok["ro_id"]].lines] == ["WIPER"]
    sold = d.world.lot["N3301"]
    assert sold.status == LotStatus.SOLD
    client.post("/api/stores/downtown/lot/updates", headers=jl, json={"stock_no": "N3301", "hold": True})
    client.post("/api/stores/downtown/lot/updates", headers=jl, json={"stock_no": "N3301", "hold": False})
    assert sold.status == LotStatus.SOLD
    assert client.get("/api/stores/northgate/lot", headers=d.seat("sm-downtown")).status_code == 404


def test_seeing_a_car_on_the_lot_doesnt_spoil_the_managers_plan(client: TestClient) -> None:
    d = Day(client)
    h = d.seat("sm-downtown")
    client.post("/api/scenario/script/book-brakes", headers=h)
    plan = client.post("/api/stores/downtown/plan", headers=h, json={}).json()
    assert (
        client.post(
            "/api/stores/downtown/lot/updates", headers=d.seat("lot-jordan"), json={"stock_no": "U2412"}
        ).status_code
        == 200
    )
    assert client.post(f"/api/plans/{plan['id']}/apply", headers=h).status_code == 200


def test_only_intake_seats_book_through_the_events_api(client: TestClient) -> None:
    d = Day(client)
    booking = {
        "type": "WALK_IN",
        "store_id": "downtown",
        "payload": {
            "ro": "5100",
            "cust": "X",
            "veh": ["camry25", 2019, "", 40000],
            "ops": ["OIL-SYN"],
            "arrive": "8:00",
            "promise": "12:00",
        },
    }
    assert client.post("/api/events", headers=d.seat("tech-maria"), json=booking).status_code == 403
    unknown = {**booking, "payload": {**booking["payload"], "veh": ["civic", 2019, "", 1]}}  # type: ignore[dict-item]
    assert client.post("/api/events", headers=d.seat("sm-downtown"), json=unknown).status_code == 400


def test_the_rate_limiter_forgets_idle_clients() -> None:
    limit = RateLimit(per_client=5, total=10_000, window_s=0.05)
    for i in range(500):
        limit.check(f"client-{i}")
    time.sleep(0.06)
    limit.check("someone-new")
    assert len(limit._by_client) == 1
