"""M1: catalog integrity, world generation, schedule feasibility, ATP math, detection, stalls."""

from __future__ import annotations

import itertools
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from hypothesis import given, settings
from hypothesis import strategies as st

from app.data.catalog import OP_CODES, PART_CLASSES
from app.data.generator import _lookup, build_world
from app.data.vin import is_valid
from app.domain.events import Event, EventType
from app.domain.models import (
    Inbound,
    InboundStatus,
    InventoryLot,
    Reservation,
    RiskLevel,
    ROStatus,
    SourceKind,
)
from app.engine.atp import _balance, _breakpoints, atp, earliest_atp
from app.engine.eligibility import bay_fits, tech_can_do
from app.sim.handlers import ingest
from app.sim.world import World
from tests.conftest import auth


@pytest.fixture
def world() -> World:
    return build_world()


def run_step(w: World, step_id: str) -> None:
    step = next(s for s in w.script if s.id == step_id)
    ingest(
        w,
        Event(type=EventType(step.type), store_id="downtown", t=step.at, payload=w.script_payloads[step_id]),
    )


def flagged(w: World, store: str = "downtown") -> dict[str, RiskLevel]:
    return {
        r.ro_number: r.level for r in w.risks.values() if r.store_id == store and r.level != RiskLevel.GREEN
    }


# --- Catalog and generation --------------------------------------------------------------------------


def test_catalog_is_consistent(world: World) -> None:
    for part in world.parts.values():
        assert part.fits, part.part_no
        if part.equivalent_of:
            assert world.parts[part.equivalent_of].type == "oem"
        if part.supersedes:
            assert world.parts[part.supersedes].superseded_by == part.part_no
    for op in OP_CODES.values():
        for item in op.bom:
            assert item.part_class in PART_CLASSES


def test_every_vehicle_has_a_valid_vin_and_resolvable_parts(world: World) -> None:
    for ro in world.repair_orders.values():
        assert is_valid(ro.vehicle_vin)
        for line in ro.lines:
            expected = [b.part_class for b in OP_CODES[line.op_code].bom]
            assert [lp.part_class for lp in line.parts] == expected, (ro.number, line.op_code)


def test_world_is_deterministic_per_seed() -> None:
    a, b = build_world(seed=42), build_world(seed=42)
    assert [r.number for r in a.repair_orders.values()] == [r.number for r in b.repair_orders.values()]
    assert {k: v.on_hand for k, v in a.inventory.items()} == {k: v.on_hand for k, v in b.inventory.items()}
    c = build_world(seed=7)
    assert {r.number for r in a.ros_for("downtown")} == {r.number for r in c.ros_for("downtown")}


def test_demo_schedule_is_feasible(world: World) -> None:
    by_tech: dict[str, list[tuple[int, int]]] = {}
    by_bay: dict[str, list[tuple[int, int]]] = {}
    for ro in world.repair_orders.values():
        if ro.start is None or ro.end is None or ro.tech_id is None or ro.bay_id is None:
            assert ro.is_flex or ro.store_id != "downtown", ro.number
            continue
        tech, bay = world.technicians[ro.tech_id], world.bays[ro.bay_id]
        assert tech.store_id == bay.store_id == ro.store_id, ro.number
        assert tech_can_do(tech, ro), (ro.number, tech.name)
        assert bay_fits(bay, ro), (ro.number, bay.name)
        assert tech.shift.start <= ro.start and ro.end <= tech.shift.end, ro.number
        for brk in tech.shift.breaks:
            assert not (ro.start < brk.end and brk.start < ro.end), (ro.number, "overlaps a break")
        by_tech.setdefault(tech.id, []).append((ro.start, ro.end))
        by_bay.setdefault(bay.id, []).append((ro.start, ro.end))
    for spans in [*by_tech.values(), *by_bay.values()]:
        spans.sort()
        for (_, end), (start, _) in itertools.pairwise(spans):
            assert end <= start, "double-booked"


# --- ATP -----------------------------------------------------------------------------------------------


def _mini_world(on_hand: int, reservations: list[tuple[int, int]], inbound: list[tuple[int, int]]) -> World:
    w = World(seed=0, scenario="unit")
    w.inventory[("s", "P")] = InventoryLot(store_id="s", part_no="P", bin="A01-01", on_hand=on_hand)
    for i, (need, qty) in enumerate(reservations):
        w.reservations[f"r{i}"] = Reservation(
            id=f"r{i}", store_id="s", part_no="P", qty=qty, ro_id=f"ro{i}", line_id="l", need_by=need
        )
    for i, (eta, qty) in enumerate(inbound):
        w.inbound[f"i{i}"] = Inbound(
            id=f"i{i}",
            store_id="s",
            part_no="P",
            qty=qty,
            source_kind=SourceKind.VENDOR,
            source_id="v",
            eta_p50=eta - 20,
            eta_p80=eta,
            status=InboundStatus.ORDERED,
        )
    return w


def test_atp_story_case() -> None:
    # One set on the shelf, reserved for an 8:10 job; four arrive on the 2:20 PM truck.
    w = _mini_world(1, [(490, 1)], [(860, 4)])
    assert atp(w, "s", "P", 670) == 0
    assert atp(w, "s", "P", 860) == 4
    assert earliest_atp(w, "s", "P", 1, 670)[0] == 860


@settings(max_examples=150, deadline=None)
@given(
    on_hand=st.integers(0, 6),
    reservations=st.lists(st.tuples(st.integers(420, 1080), st.integers(1, 3)), max_size=5),
    inbound=st.lists(st.tuples(st.integers(420, 1080), st.integers(1, 4)), max_size=3),
    t1=st.integers(420, 1080),
    t2=st.integers(420, 1080),
)
def test_atp_properties(
    on_hand: int, reservations: list[tuple[int, int]], inbound: list[tuple[int, int]], t1: int, t2: int
) -> None:
    w = _mini_world(on_hand, reservations, inbound)
    lo, hi = sorted((t1, t2))
    a_lo, a_hi = atp(w, "s", "P", lo), atp(w, "s", "P", hi)
    assert 0 <= a_lo <= a_hi  # never negative; promising later can't be harder

    def worst_balance(world: World) -> int:
        return min(_balance(world, "s", "P", tau, None) for tau in _breakpoints(world, "s", "P", lo))

    if worst_balance(w) >= 0 and a_lo:
        # Committing everything promisable at `lo` must never break an existing promise later on.
        w.reservations["new"] = Reservation(
            id="new", store_id="s", part_no="P", qty=a_lo, ro_id="x", line_id="l", need_by=lo
        )
        assert worst_balance(w) >= 0
        assert atp(w, "s", "P", lo) == 0


# --- Detection and the demo story --------------------------------------------------------------------


def test_morning_flags_only_the_scripted_risks(world: World) -> None:
    assert flagged(world) == {"4455": RiskLevel.AMBER, "4459": RiskLevel.AMBER}
    codes = {
        r.ro_number: {x.code for x in r.reasons} for r in world.risks.values() if r.store_id == "downtown"
    }
    assert "STALE_COUNT" in codes["4455"]
    assert "DELIVERY_RISK" in codes["4459"]


def test_online_booking_is_flagged_at_booking_with_evidence(world: World) -> None:
    run_step(world, "book-brakes")
    ro = world.ro_by_number("4485")
    assert ro is not None
    risk = world.risks[ro.id]
    assert risk.level == RiskLevel.AMBER and risk.checkpoint == "booking"
    assert risk.headline == "Front brake pad set short"
    texts = " ".join(r.text for r in risk.reasons)
    assert "RO 4452 at 7:40 AM" in texts
    assert "Lone Star Toyota Wholesale" in texts and "2:20 PM" in texts
    assert risk.lead_minutes == 200 and risk.expected_delay_minutes == 190
    assert risk.cost_of_delay > 0


def test_unresolved_shortage_escalates_as_the_runway_shrinks(world: World) -> None:
    run_step(world, "book-brakes")
    run_step(world, "water-pump")  # clock jumps to 10:20
    assert flagged(world)["4485"] == RiskLevel.RED


def test_mid_repair_finding_stalls_and_pins_the_vehicle(world: World) -> None:
    run_step(world, "water-pump")
    ro = world.ro_by_number("4460")
    assert ro is not None
    assert ro.status == ROStatus.WAITING_ON_PARTS and ro.pinned and ro.stalled_at == 620
    risk = world.risks[ro.id]
    assert risk.level == RiskLevel.RED and risk.stalled and risk.checkpoint == "stall"
    assert risk.reasons[0].code == "STALLED"
    assert any(e.kind == "finding" for e in world.timelines[ro.id])


def test_special_order_arrival_clears_the_delivery_risk(world: World) -> None:
    ingest(
        world,
        Event(
            type=EventType.VENDOR_ETA_CHANGED,
            store_id="downtown",
            t=600,
            payload={"inbound_id": "in-metro-1000-wipers", "eta_p50": 610, "eta_p80": 620},
        ),
    )
    assert "4459" not in flagged(world)
    ro = world.ro_by_number("4459")
    assert ro is not None and ro.status == ROStatus.IN_PROGRESS


def test_superseded_stock_is_used_before_declaring_a_shortage(world: World) -> None:
    ingest(
        world,
        Event(
            type=EventType.APPOINTMENT_BOOKED,
            store_id="westside",
            t=480,
            payload={
                "ro": "W9001",
                "cust": "Test Driver",
                "veh": ["camry25", 2021, "LE", 40000],
                "ops": ["BRK-F-PADS"],
                "arrive": "12:00",
                "promise": "15:00",
            },
        ),
    )
    ro = world.ro_by_number("W9001")
    assert ro is not None
    old = _lookup(world, "front_pads", "camry25", old=True)
    held = [r for r in world.reservations.values() if r.ro_id == ro.id]
    assert [r.part_no for r in held] == [old]
    assert world.risks[ro.id].level == RiskLevel.GREEN


def test_pick_short_reveals_phantom_stock(world: World) -> None:
    filt = _lookup(world, "cabin_filter", "highlander35")
    ingest(
        world,
        Event(type=EventType.PICK_SHORT, store_id="downtown", t=590, payload={"part_no": filt, "missing": 1}),
    )
    risk = next(r for r in world.risks.values() if r.ro_number == "4455")
    assert risk.headline == "Cabin air filter short"


# --- API -------------------------------------------------------------------------------------------------


@pytest.fixture
def api(client: TestClient, session: dict[str, object]) -> Iterator[tuple[TestClient, dict[str, str]]]:
    yield client, auth(session["token"])


def test_board_and_detail_endpoints(api: tuple[TestClient, dict[str, str]]) -> None:
    client, h = api
    board = client.get("/api/stores/downtown/board", headers=h).json()
    assert len(board["repair_orders"]) == 50 and len(board["bays"]) == 12
    assert [r["ro_number"] for r in board["risks"]] == ["4455", "4459"] or len(board["risks"]) == 2
    detail = client.get("/api/ros/ro-do-4460", headers=h).json()
    assert detail["vehicle"]["model"] == "RAV4" and "last_name" not in detail["customer"]
    assert any(a["op_code"] == "WATER-PUMP" for a in detail["addons"])
    assert all(p["coverage"] in {"reserved", "issued", "available"} for p in detail["parts"])


def test_script_steps_run_once(api: tuple[TestClient, dict[str, str]]) -> None:
    client, h = api
    steps = client.get("/api/scenario/script", headers=h).json()
    assert [s["id"] for s in steps] == ["book-brakes", "water-pump"]
    assert client.post("/api/scenario/script/book-brakes", headers=h).json()["done"] is True
    assert client.post("/api/scenario/script/book-brakes", headers=h).status_code == 409
    risks = client.get("/api/stores/downtown/risks", headers=h).json()
    assert any(r["ro_number"] == "4485" and r["checkpoint"] == "booking" for r in risks)


def test_bad_events_are_rejected_cleanly(api: tuple[TestClient, dict[str, str]]) -> None:
    client, h = api
    res = client.post(
        "/api/events",
        headers=h,
        json={
            "type": "RO_LINE_ADDED",
            "store_id": "downtown",
            "payload": {"ro_no": "0000", "op": "WATER-PUMP"},
        },
    )
    assert res.status_code == 400
    res = client.post(
        "/api/events", headers=h, json={"type": "WALK_IN", "store_id": "downtown", "payload": {}}
    )
    assert res.status_code == 400
