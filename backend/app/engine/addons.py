"""Likely add-on work: what a tech tends to find once the car is on the lift.

Each rule cites its basis and carries a rule-of-thumb rate. With history (app.learning), the rate a
person sees is the one learned from this store's own jobs, shrunk toward the rule when the history
is thin. The simulator's "physics" always uses the rule (learned=False): the world doesn't change
because we learned about it.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from app.data.catalog import OP_CODES
from app.domain.insight import AddonGuess
from app.domain.models import RepairOrder, Vehicle
from app.engine.atp import on_hand
from app.engine.fitment import resolve_part
from app.sim.world import World


@dataclass(frozen=True)
class Rule:
    trigger_ops: frozenset[str]
    min_km: int  # odometer, kilometres
    addon_op: str
    part_class: str | None
    probability: float
    basis: str

    @property
    def key(self) -> str:
        return f"{self.addon_op}<{'+'.join(sorted(self.trigger_ops))}"


RULES = [
    Rule(
        frozenset({"BRK-F-PADS", "BRK-INSP"}),
        65_000,  # km (40K miles)
        "BRK-F-PR",
        "front_rotor",
        0.55,
        "Front pads past 65,000 km: rotors are below minimum thickness about half the time.",
    ),
    Rule(
        frozenset({"MAINT-60K", "COOL-FLUSH"}),
        90_000,  # km (55K miles)
        "SERP-BELT",
        "serp_belt",
        0.22,
        "Belts on this engine family show cracking around 95,000 km.",
    ),
    Rule(
        frozenset({"MAINT-60K", "COOL-FLUSH"}),
        90_000,  # km (55K miles)
        "WATER-PUMP",
        "water_pump",
        0.08,
        "A25A water pumps start weeping after 90,000 km; coolant service exposes it.",
    ),
    Rule(
        frozenset({"MAINT-60K", "COOL-FLUSH"}),
        90_000,  # km (55K miles)
        "THERMOSTAT",
        "thermostat",
        0.05,
        "Thermostats are commonly replaced with coolant work at this mileage.",
    ),
    Rule(
        frozenset({"OIL-SYN", "MAINT-30K"}),
        70_000,  # km (45K miles)
        "AIR-FLT",
        "air_filter",
        0.38,
        "Engine air filter is due on roughly 4 in 10 oil services past 70,000 km.",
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
        80_000,  # km (50K miles)
        "TIE-ROD",
        "tie_rod_end",
        0.12,
        "Worn outer tie rods block alignment on 1 in 8 higher-mileage vehicles.",
    ),
    Rule(
        frozenset({"BATT-12V", "DIAG"}),
        130_000,  # km (80K miles)
        "ALTERNATOR",
        "alternator",
        0.10,
        "Charging-system complaints past 1,30,000 km trace to the alternator 1 time in 10.",
    ),
    Rule(
        frozenset({"BRK-R-PR"}),
        95_000,  # km (60K miles)
        "BRK-FLUID",
        "brake_fluid",
        0.30,
        "Brake fluid is often due when rear brakes are serviced at this mileage.",
    ),
]


def likely_addons(world: World, ro: RepairOrder, vehicle: Vehicle, learned: bool = True) -> list[AddonGuess]:
    booked = {ln.op_code for ln in ro.lines}
    rates = learned_rates() if learned else {}
    out: list[AddonGuess] = []
    for rule in RULES:
        if not (booked & rule.trigger_ops) or vehicle.mileage < rule.min_km or rule.addon_op in booked:
            continue
        part_no = resolve_part(world, rule.part_class, vehicle) if rule.part_class else None
        fit = rates.get(rule.key)
        out.append(
            AddonGuess(
                op_code=rule.addon_op,
                description=OP_CODES[rule.addon_op].description,
                probability=fit["rate"] if fit else rule.probability,
                part_class=rule.part_class,
                part_no=part_no,
                on_hand=on_hand(world, ro.store_id, part_no) if part_no else 0,
                basis=rule.basis,
                rule_key=rule.key,
                rule_probability=rule.probability,
                learned_from=int(fit["n"]) if fit else 0,
            )
        )
    return sorted(out, key=lambda a: -a.probability)


@lru_cache(maxsize=1)
def learned_rates() -> dict[str, dict[str, float]]:
    """Per-rule rates learned from history (app/data/reports/models.json), if it has been trained."""
    path = Path(__file__).resolve().parents[1] / "data" / "reports" / "models.json"
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    rates: dict[str, dict[str, float]] = data.get("addon", {}).get("rules", {})
    return rates
