"""Builds a complete, deterministic World from a scenario file plus a seed.

The main store's day is hand-authored (scenarios/*.yaml) so the demo story is exact; inventory
and the sister stores' days are generated from the seed around it.
"""

from __future__ import annotations

import math
import random
from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from pydantic import Field

from app.data import seed_static
from app.data.catalog import OP_CODES, PART_CLASSES, PLATFORMS, VENDORS, build_parts
from app.data.lot import build_lot, lot_log_start
from app.data.ro_factory import ROSpec, _Strict, ro_from_spec
from app.domain.insight import ScriptStep
from app.domain.models import (
    AutonomyTier,
    Inbound,
    InboundStatus,
    Interval,
    InventoryLot,
    PayType,
    RepairOrder,
    ROStatus,
    SourceKind,
)
from app.engine.greedy import greedy_schedule
from app.engine.policy import default_policy
from app.engine.reservations import reserve_ro
from app.sim.handlers import advance_to, settle_new_world
from app.sim.world import World
from app.time_fmt import parse_clock

SCENARIO_DIR = Path(__file__).parent / "scenarios"

# --- Scenario schema -------------------------------------------------------------------------------


class InventorySpec(_Strict):
    cls: str
    plat: str
    old: bool = False
    on_hand: int
    bin: str | None = None
    safety: int | None = None
    counted_days: int | None = None
    adjust: float | None = None


class InboundSpec(_Strict):
    id: str
    store: str
    cls: str
    plat: str
    qty: int
    vendor: str
    p50: str
    p80: str
    ro: str | None = None


class ScriptSpec(_Strict):
    id: str
    label: str
    detail: str
    at: str
    type: str
    payload: dict[str, Any]


class ScenarioSpec(_Strict):
    start_clock: str
    main_store: str
    ros: list[ROSpec]
    sister_ros: list[ROSpec] = Field(default_factory=list)
    inventory: dict[str, list[InventorySpec]] = Field(default_factory=dict)
    inbound: list[InboundSpec] = Field(default_factory=list)
    script: list[ScriptSpec] = Field(default_factory=list)
    no_show_first: list[str] = Field(default_factory=list)  # RO numbers the menu's no-show picks first


@lru_cache
def load_scenario(name: str) -> ScenarioSpec:
    path = SCENARIO_DIR / f"{name}.yaml"
    if not path.exists():
        raise ValueError(f"unknown scenario '{name}'")
    return ScenarioSpec.model_validate(yaml.safe_load(path.read_text()))


def available_scenarios() -> list[str]:
    return sorted(p.stem for p in SCENARIO_DIR.glob("*.yaml"))


# --- Building blocks -------------------------------------------------------------------------------

STORE_STOCK_FACTOR = {
    "downtown": 1.0,
    "northgate": 0.7,
    "westside": 0.5,
    "roundrock": 0.8,
    "hillcountry": 0.6,
}
# Typical units on the shelf by how fast a part sells, before store size and fitment.
VELOCITY_BASE = {"fast": 16.0, "medium": 4.5, "slow": 0.9, "bulk": 0.0}
# Ordinary (simulated) days stock deeper, so about 1 job in 12 hits a missing part: a first-time fill rate
# of about 92%. The demo day keeps its hand-written, thinner morning exactly as rehearsed.
ORDINARY_DAY_DEPTH = 2.5
BULK_ON_HAND = 400
EV_STORES = {"downtown", "northgate"}
TRIMS = {
    "Camry": ["LE", "SE", "XSE", "XLE"],
    "Corolla": ["L", "LE", "SE", "XSE"],
    "RAV4": ["LE", "XLE", "Adventure"],
    "Highlander": ["L", "XLE", "Limited"],
    "Tacoma": ["SR", "SR5", "TRD Sport"],
    "Prius": ["Two", "Three"],
    "Sienna": ["LE", "XLE"],
    "bZ4X": ["XLE", "Limited"],
}
FIRST = [
    "Aaron",
    "Bianca",
    "Carlos",
    "Dana",
    "Elif",
    "Farah",
    "Gabe",
    "Hana",
    "Ian",
    "Jasmine",
    "Kai",
    "Leah",
    "Mateo",
    "Nina",
    "Omar",
    "Paula",
    "Quinn",
    "Rosa",
    "Sam",
    "Tara",
    "Uma",
    "Vik",
    "Wes",
    "Yara",
]
LAST = [
    "Adams",
    "Bose",
    "Cruz",
    "Dunn",
    "Ellis",
    "Ford",
    "Garcia",
    "Hayes",
    "Iyer",
    "Jones",
    "Kaur",
    "Lopez",
    "Moore",
    "Nash",
    "Ortiz",
    "Patel",
    "Quinn",
    "Rivera",
    "Shah",
    "Tate",
    "Usman",
    "Vance",
    "Wong",
    "Young",
]
GEN_MIX = [
    ("OIL-SYN", 22),
    ("TIRE-ROT", 6),
    ("MAINT-30K", 6),
    ("BRK-F-PR", 6),
    ("BRK-F-PADS", 4),
    ("BATT-12V", 4),
    ("ALIGN-4W", 5),
    ("CAB-FLT", 3),
    ("DIAG", 3),
    ("BRK-R-PR", 3),
    ("MAINT-60K", 3),
    ("AC-RECHARGE", 2),
    ("SPARK", 2),
    ("TPMS", 2),
    ("EV-COOL", 1),
]


def _poisson(rng: random.Random, lam: float) -> int:
    if lam <= 0:
        return 0
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


def _index_parts(world: World) -> None:
    """(part_class, platform) -> current OEM number, for fitment lookups."""
    for part in world.parts.values():
        if part.type != "oem" or part.superseded_by is not None:
            continue
        for fit in part.fits:
            for plat in PLATFORMS.values():
                if (plat.make, plat.model, plat.engine, plat.year_from) == (
                    fit.make,
                    fit.model,
                    fit.engine,
                    fit.year_from,
                ):
                    world.part_index[(part.part_class, plat.id)] = part.part_no


def _lookup(world: World, cls: str, plat: str, old: bool = False) -> str:
    part_no = world.part_index[(cls, plat)]
    if old:
        superseded = world.parts[part_no].supersedes
        if superseded is None:
            raise ValueError(f"{cls}/{plat} has no superseded number")
        return superseded
    return part_no


def _generate_inventory(world: World, rng: random.Random, depth: float = 1.0) -> None:
    for store_id in world.stores:
        factor = STORE_STOCK_FACTOR.get(store_id, 0.6)
        for part in sorted(world.parts.values(), key=lambda p: p.part_no):
            if part.type != "oem" or part.superseded_by is not None:
                continue
            pc = PART_CLASSES[part.part_class]
            if "ev" in pc.applies and len(pc.applies) == 1 and store_id not in EV_STORES:
                continue
            members = [
                p
                for p in PLATFORMS.values()
                if any(f.model == p.model and f.engine == p.engine for f in part.fits)
            ]
            popularity = 1.0 if pc.share == "universal" else min(1.0, sum(p.popularity for p in members) * 3)
            expected = VELOCITY_BASE[pc.velocity] * popularity * factor * depth
            on_hand = BULK_ON_HAND if pc.velocity == "bulk" else _poisson(rng, expected)
            if on_hand == 0 and pc.velocity == "slow" and rng.random() < 0.6:
                continue
            zone = pc.zone
            world.inventory[(store_id, part.part_no)] = InventoryLot(
                store_id=store_id,
                part_no=part.part_no,
                bin=f"{zone}{rng.randint(1, 9):02d}-{rng.randint(1, 6):02d}",
                on_hand=on_hand,
                safety_stock=1 if pc.velocity == "fast" else 0,
                last_cycle_count_days=rng.randint(2, 75),
                adjustment_rate=rng.choice([0.0, 0.0, 0.01, 0.02, 0.03, 0.04]),
            )


def _apply_inventory_overrides(world: World, spec: ScenarioSpec) -> None:
    for store_id, rows in spec.inventory.items():
        for row in rows:
            part_no = _lookup(world, row.cls, row.plat, row.old)
            lot = world.inventory.get((store_id, part_no)) or InventoryLot(
                store_id=store_id, part_no=part_no, bin=row.bin or "Z01-01", on_hand=0
            )
            lot.on_hand = row.on_hand
            if row.bin:
                lot.bin = row.bin
            if row.safety is not None:
                lot.safety_stock = row.safety
            if row.counted_days is not None:
                lot.last_cycle_count_days = row.counted_days
            if row.adjust is not None:
                lot.adjustment_rate = row.adjust
            world.inventory[(store_id, part_no)] = lot


def _ensure_main_store_coverage(world: World, spec: ScenarioSpec) -> None:
    """Background jobs at the main store have their parts; only scripted stock levels tell a story."""
    scripted = {_lookup(world, r.cls, r.plat, r.old) for r in spec.inventory.get(spec.main_store, [])}
    scripted |= {_lookup(world, r.cls, r.plat) for r in spec.inbound if r.store == spec.main_store}
    demand: dict[str, int] = {}
    for ro in world.ros_for(spec.main_store):
        for line in ro.lines:
            for lp in line.parts:
                demand[lp.part_no] = demand.get(lp.part_no, 0) + lp.qty
    for part_no, qty in demand.items():
        if part_no in scripted:
            continue
        lot = world.inventory.get((spec.main_store, part_no))
        if lot is None:
            pc = PART_CLASSES[world.parts[part_no].part_class]
            lot = InventoryLot(
                store_id=spec.main_store,
                part_no=part_no,
                bin=f"{pc.zone}09-01",
                on_hand=0,
                last_cycle_count_days=14,
            )
            world.inventory[(spec.main_store, part_no)] = lot
        lot.on_hand = max(lot.on_hand, qty + lot.safety_stock + 1)


def _generate_store_day(
    world: World,
    store_id: str,
    rng: random.Random,
    count: int,
    prefix: str | None = None,
    realistic_promises: bool = False,
) -> None:
    ops, weights = zip(*GEN_MIX, strict=True)
    store = world.stores[store_id]
    candidates: list[RepairOrder] = []
    has_ev_bay = any(b.type == "ev_hv" for b in world.bays_for(store_id))
    for n in range(count):
        plat = rng.choices(list(PLATFORMS.values()), weights=[p.popularity for p in PLATFORMS.values()])[0]
        if plat.powertrain == "ev" and not has_ev_bay:
            continue
        year = rng.randint(plat.year_from, plat.year_to)
        miles = max(500, int((2026 - year) * rng.uniform(9000, 15000)))
        code = rng.choices(ops, weights=weights)[0]
        if OP_CODES[code].category == "ev" and plat.powertrain != "ev":
            code = "OIL-SYN" if plat.powertrain != "ev" else code
        if plat.powertrain == "ev" and code in {"OIL-SYN", "MAINT-30K", "MAINT-60K", "SPARK", "BATT-12V"}:
            code = "EV-COOL"
        if plat.id == "camry25" and code.startswith("BRK-F"):
            code = "OIL-SYN"  # keep the scripted Camry pad story deterministic
        arrive = store.open_time + rng.choice(range(0, 6 * 60, 15))
        waiter = rng.random() < (0.3 if realistic_promises else 0.25)
        promise = 17 * 60
        if realistic_promises:
            hours = OP_CODES[code].flat_rate_hours
            promise = min(
                17 * 60 + 30, arrive + int(hours * 60) + (60 if waiter else rng.choice([120, 180, 240]))
            )
            promise = max(promise, arrive + 60)
        spec = ROSpec(
            ro=f"{prefix or store_id[0].upper()}{2300 + n}",
            cust=f"{rng.choice(FIRST)} {rng.choice(LAST)}",
            veh=(plat.id, year, rng.choice(TRIMS[plat.model]), miles),
            ops=[code],
            waiter=waiter,
            arrive=f"{arrive // 60:02d}:{arrive % 60:02d}",
            promise=f"{promise // 60:02d}:{promise % 60:02d}",
        )
        candidates.append(ro_from_spec(world, store_id, spec, rng))
    busy: dict[str, list[Interval]] = {}
    bay_busy: dict[str, list[Interval]] = {}
    for ro in world.ros_for(store_id):
        if ro.tech_id and ro.start is not None and ro.end is not None and ro.bay_id:
            busy.setdefault(ro.tech_id, []).append(Interval(start=ro.start, end=ro.end))
            bay_busy.setdefault(ro.bay_id, []).append(Interval(start=ro.start, end=ro.end))
    unplaced = greedy_schedule(
        candidates, world.technicians_for(store_id), world.bays_for(store_id), busy, bay_busy
    )
    for ro_id in unplaced:
        world.repair_orders.pop(ro_id, None)


def _add_inbound(world: World, spec: ScenarioSpec) -> None:
    for row in spec.inbound:
        part_no = _lookup(world, row.cls, row.plat)
        vendor = VENDORS[row.vendor]
        ro_id = None
        if row.ro:
            ro = world.ro_by_number(row.ro)
            if ro is None:
                raise ValueError(f"inbound {row.id} references unknown RO {row.ro}")
            ro_id = ro.id
            for line in ro.lines:
                for lp in line.parts:
                    if lp.part_no == part_no:
                        lp.inbound_id = row.id
        world.inbound[row.id] = Inbound(
            id=row.id,
            store_id=row.store,
            part_no=part_no,
            qty=row.qty,
            source_kind=SourceKind.OEM if vendor.type == "oem" else SourceKind.VENDOR,
            source_id=vendor.id,
            eta_p50=parse_clock(row.p50),
            eta_p80=parse_clock(row.p80),
            status=InboundStatus.ORDERED,
            ro_id=ro_id,
        )


def _base_world(scenario: str, seed: int, main_store: str, rng: random.Random, depth: float = 1.0) -> World:
    world = World(seed=seed, scenario=scenario, main_store_id=main_store)
    world.stores = {s.id: s.model_copy(deep=True) for s in seed_static.STORES}
    world.bays = {b.id: b.model_copy(deep=True) for b in seed_static.BAYS}
    world.technicians = {t.id: t.model_copy(deep=True) for t in seed_static.TECHNICIANS}
    world.share_policies = {p.store_id: p.model_copy(deep=True) for p in seed_static.SHARE_POLICIES}
    world.policies = {
        s.id: default_policy(s.id, AutonomyTier.ASSIST if s.is_main else AutonomyTier.ADVISE)
        for s in world.stores.values()
    }
    world.op_codes = {k: v.model_copy(deep=True) for k, v in OP_CODES.items()}
    world.vendors = {k: v.model_copy(deep=True) for k, v in VENDORS.items()}
    world.parts = build_parts()
    _index_parts(world)
    _generate_inventory(world, rng, depth)
    return world


def _open_day(world: World, start: int) -> World:
    """Morning state: everything booked before today holds its parts; walk-ins reserve at write-up."""
    world.clock.t = min(ro.arrival_time for ro in world.repair_orders.values())
    for ro in sorted(world.repair_orders.values(), key=lambda r: (r.opened_at or 0, r.arrival_time)):
        if ro.opened_at is None:
            ro.booked_at = 0
        if ro.status == ROStatus.SCHEDULED and (ro.opened_at is None or ro.opened_at <= start):
            reserve_ro(world, ro, ro.opened_at or 0)
    advance_to(world, start, emit=False)
    world.clock.t = start
    settle_new_world(world, start)
    world.events.clear()  # the morning state (including the autopilot's first pass) is the replay baseline
    return world


def build_world(scenario: str = "demo_day", seed: int = 42) -> World:
    spec = load_scenario(scenario)
    rng = random.Random(seed)
    world = _base_world(scenario, seed, spec.main_store, rng)
    _apply_inventory_overrides(world, spec)

    for ro_spec in spec.ros:
        ro_from_spec(world, spec.main_store, ro_spec, rng)
    _ensure_main_store_coverage(world, spec)
    for ro_spec in spec.sister_ros:
        ro_from_spec(world, ro_spec.store or spec.main_store, ro_spec, rng)
    _generate_store_day(world, "northgate", rng, 14)
    _generate_store_day(world, "westside", rng, 10)
    _add_inbound(world, spec)

    world.script = [
        ScriptStep(id=s.id, label=s.label, detail=s.detail, at=parse_clock(s.at), type=s.type)
        for s in spec.script
    ]
    world.script_payloads = {s.id: s.payload for s in spec.script}
    world.no_show_first = list(spec.no_show_first)
    world = _open_day(world, parse_clock(spec.start_clock))
    # The lot comes last, from its own random stream: the day above is exactly what it was.
    world.lot = build_lot(world, seed, spec.main_store)
    world.lot_log = lot_log_start(world.lot)
    return world


FLEX_OPS = [("PDI", "New inventory", 2024), ("RECON", "Used inventory", 2020)]


def build_random_day(seed: int, main_store: str = "downtown") -> World:
    """A different, ordinary day at the same dealer group: its own mix of work, stock and walk-ins.

    Background stock is not topped up, so the shortages are whatever the shelf and the day produce."""
    rng = random.Random(seed)
    world = _base_world("random_day", seed, main_store, rng, ORDINARY_DAY_DEPTH)
    _generate_store_day(world, main_store, rng, 52, prefix="R", realistic_promises=True)
    for n in range(rng.randint(3, 5)):
        op, cust, year = FLEX_OPS[n % 2]
        plat = rng.choice([p for p in PLATFORMS.values() if p.powertrain != "ev"])
        ro_from_spec(
            world,
            main_store,
            ROSpec(
                ro=f"I-{5100 + n}",
                cust=cust,
                veh=(
                    plat.id,
                    year,
                    rng.choice(TRIMS[plat.model]),
                    12 if op == "PDI" else rng.randint(30000, 70000),
                ),
                ops=[op],
                pay=PayType.INTERNAL,
                flex=True,
                arrive="07:00",
                promise="18:00",
            ),
            rng,
        )
    _generate_store_day(world, "northgate", rng, 14)
    _generate_store_day(world, "westside", rng, 10)
    return _open_day(world, world.stores[main_store].open_time)
