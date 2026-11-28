"""Likely add-on work: what a tech tends to find once the car is on the lift.

Rule-based for now (each rule cites its basis); the trained model (M8) replaces the numbers with
learned probabilities from RO history but keeps this interface.
"""

from __future__ import annotations

from dataclasses import dataclass

from app.data.catalog import OP_CODES
from app.domain.insight import AddonGuess
from app.domain.models import RepairOrder, Vehicle
from app.engine.atp import on_hand
from app.engine.fitment import resolve_part
from app.sim.world import World


@dataclass(frozen=True)
class Rule:
    trigger_ops: frozenset[str]
    min_miles: int
    addon_op: str
    part_class: str | None
    probability: float
    basis: str


RULES = [
    Rule(
        frozenset({"BRK-F-PADS", "BRK-INSP"}),
        40_000,
        "BRK-F-PR",
        "front_rotor",
        0.55,
        "Front pads past 40K miles: rotors are below minimum thickness about half the time.",
    ),
    Rule(
        frozenset({"MAINT-60K", "COOL-FLUSH"}),
        55_000,
        "SERP-BELT",
        "serp_belt",
        0.22,
        "Belts on this engine family show cracking around 60K miles.",
    ),
    Rule(
        frozenset({"MAINT-60K", "COOL-FLUSH"}),
        55_000,
        "WATER-PUMP",
        "water_pump",
        0.08,
        "A25A water pumps start weeping after 55K miles; coolant service exposes it.",
    ),
    Rule(
        frozenset({"MAINT-60K", "COOL-FLUSH"}),
        55_000,
        "THERMOSTAT",
        "thermostat",
        0.05,
        "Thermostats are commonly replaced with coolant work at this mileage.",
    ),
    Rule(
        frozenset({"OIL-SYN", "MAINT-30K"}),
        45_000,
        "AIR-FLT",
        "air_filter",
        0.38,
        "Engine air filter is due on roughly 4 in 10 oil services past 45K miles.",
    ),
    Rule(
        frozenset({"OIL-SYN", "TIRE-ROT", "MPI"}),
        0,
        "WIPER",
        "wiper_blade",
        0.24,
        "Wipers are flagged on about a quarter of inspections.",
    ),
    Rule(
        frozenset({"ALIGN-4W"}),
        50_000,
        "TIE-ROD",
        "tie_rod_end",
        0.12,
        "Worn outer tie rods block alignment on 1 in 8 higher-mileage vehicles.",
    ),
    Rule(
        frozenset({"BATT-12V", "DIAG"}),
        80_000,
        "ALTERNATOR",
        "alternator",
        0.10,
        "Charging-system complaints past 80K miles trace to the alternator 1 time in 10.",
    ),
    Rule(
        frozenset({"BRK-R-PR"}),
        60_000,
        "BRK-FLUID",
        "brake_fluid",
        0.30,
        "Brake fluid is often due when rear brakes are serviced at this mileage.",
    ),
]


def likely_addons(world: World, ro: RepairOrder, vehicle: Vehicle) -> list[AddonGuess]:
    booked = {ln.op_code for ln in ro.lines}
    out: list[AddonGuess] = []
    for rule in RULES:
        if not (booked & rule.trigger_ops) or vehicle.mileage < rule.min_miles or rule.addon_op in booked:
            continue
        part_no = resolve_part(world, rule.part_class, vehicle) if rule.part_class else None
        out.append(
            AddonGuess(
                op_code=rule.addon_op,
                description=OP_CODES[rule.addon_op].description,
                probability=rule.probability,
                part_class=rule.part_class,
                part_no=part_no,
                on_hand=on_hand(world, ro.store_id, part_no) if part_no else 0,
                basis=rule.basis,
            )
        )
    return sorted(out, key=lambda a: -a.probability)
