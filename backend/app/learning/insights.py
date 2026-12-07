"""What the store's history says: parts that keep running short, stock aging toward the end of its
OEM return window, and where shortages came from.

Values are stated the same way as the impact report: a stall avoided is worth the labor gross
profit the 100-day Monte Carlo measured per stall avoided (Δ gross profit ÷ Δ stalls).
"""

from __future__ import annotations

import hashlib
import json
import math
import statistics
from collections import Counter, defaultdict
from functools import lru_cache
from pathlib import Path
from typing import Any

from app.domain.base import ApiModel
from app.domain.models import Minute, ROStatus
from app.learning.history import HISTORY
from app.sim.world import World

REPORTS = Path(__file__).resolve().parents[1] / "data" / "reports"
HOLDING_RATE = 0.25  # a year of carrying cost, as a share of the part's cost
AVOIDED_SHARE = 0.8  # stock can still run out on a heavy day
WORKING_DAYS = 300
RETURN_WINDOW_DAYS = 365  # OEM stock returns: most programs take parts back for about a year
AGING_FROM_DAYS = 270
BULK = {
    "engine_oil",
    "coolant",
    "ev_coolant",
    "atf",
    "brake_fluid",
    "refrigerant",
}  # drawn from drums every day: never "aging"


class StockingSuggestion(ApiModel):
    part_no: str
    description: str
    part_class: str
    days_short: int
    stalls: int
    daily_demand: float
    busy_day_demand: int  # the 90th-percentile day
    keep_now: int  # the minimum the store keeps today (safety stock)
    on_hand: int
    keep: int  # the suggested minimum
    added_cost: float  # stock it takes to get there
    holding_per_year: float
    value_per_year: float  # up to: stalls avoided at the measured gross profit per stall, less holding


class AgingStock(ApiModel):
    store_id: str
    store_name: str
    part_no: str
    description: str
    qty: int
    age_days: int
    return_by_days: int  # days left in the OEM return window
    value: float
    move_to: str | None = None  # a group store whose jobs need it (else: return it to the OEM)
    move_to_name: str | None = None
    why: str


class HeatRow(ApiModel):
    part_class: str
    label: str
    counts: list[int]  # one per day of history
    total: int


class SourceShare(ApiModel):
    source: str
    shortages: int
    share: float
    median_minutes: int | None  # from detection to a source being chosen


class AddonRate(ApiModel):
    op_code: str
    description: str
    rule: float
    learned: float
    ci95: list[float]
    jobs: int
    found: int


class ModelCard(ApiModel):
    method: str
    history_days: int
    test_jobs: int
    brier_rule: float
    brier_learned: float
    rates: list[AddonRate]


class Insights(ApiModel):
    store_id: str
    history_days: int
    covers_store: bool  # the history is the main store's; other stores get network views only
    clock: Minute
    stalls: int
    stall_days: int
    gp_per_stall: float
    stocking: list[StockingSuggestion]
    aging: list[AgingStock]
    heat: list[HeatRow]
    sources: list[SourceShare]
    model: ModelCard | None
    # The same day, with PartsPilot (100-day Monte Carlo)
    caught_early_with: float | None = None
    minutes_to_source_with: float | None = None
    minutes_to_source_before: float | None = None


LABELS = {
    "air_filter": "Engine air filter",
    "wiper_blade": "Wiper blades",
    "front_rotor": "Front rotors",
    "oil_filter": "Oil filter",
    "front_pads": "Front pads",
    "rear_pads": "Rear pads",
    "rear_rotor": "Rear rotors",
    "cabin_filter": "Cabin filter",
    "battery_12v": "12V battery",
    "spark_plug": "Spark plugs",
    "hub_bearing": "Wheel bearing",
    "serp_belt": "Serpentine belt",
    "water_pump": "Water pump",
    "thermostat": "Thermostat",
    "brake_fluid": "Brake fluid",
    "tie_rod_end": "Tie rod end",
    "alternator": "Alternator",
}


@lru_cache(maxsize=1)
def load_history() -> dict[str, Any] | None:
    try:
        data: dict[str, Any] = json.loads(HISTORY.read_text())
        return data
    except (OSError, ValueError):
        return None


@lru_cache(maxsize=1)
def _report(name: str) -> dict[str, Any]:
    try:
        data: dict[str, Any] = json.loads((REPORTS / name).read_text())
        return data
    except (OSError, ValueError):
        return {}


def gp_per_stall() -> float:
    """What one avoided stall was worth in the Monte Carlo (falls back to an hour of labor GP)."""
    pol = _report("impact_report.json").get("policies", {})
    try:
        d_gp = pol["partspilot"]["labor_gross_profit"]["mean"] - pol["reactive"]["labor_gross_profit"]["mean"]
        d_stalls = pol["reactive"]["stalls"]["mean"] - pol["partspilot"]["stalls"]["mean"]
        return round(d_gp / d_stalls, 2) if d_stalls > 0 else 720.0
    except (KeyError, TypeError):
        return 720.0


def age_days(store_id: str, part_no: str) -> int:
    """How long the oldest unit has been on the shelf. The synthetic world doesn't track receipts,
    so this is a stable stand-in derived from the bin (the same every run)."""
    h = int(hashlib.sha256(f"{store_id}:{part_no}".encode()).hexdigest()[:8], 16)
    return h % 420


def _p90(values: list[int]) -> int:
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, math.ceil(0.9 * len(ordered)) - 1)] if ordered else 0


def stocking(
    world: World, store_id: str, days: list[dict[str, Any]], per_stall: float
) -> list[StockingSuggestion]:
    stalls: Counter[str] = Counter()
    short_days: Counter[str] = Counter()
    at_risk: Counter[str] = Counter()  # labor gross profit on the stalled lines
    for d in days:
        seen: set[str] = set()
        for s in d["shortages"]:
            stalls[s["part_no"]] += 1
            seen.add(s["part_no"])
            at_risk[s["part_no"]] += s.get("hours", 0.0) * d.get("labor_rate", 1200.0) * d.get("gp_pct", 0.6)
        short_days.update(seen)
    out = []
    for part_no, n in stalls.items():
        part = world.parts.get(part_no)
        if part is None or short_days[part_no] < 3:
            continue
        demand = [int(d["demand"].get(part_no, 0)) for d in days]
        busy = _p90(demand)
        lot = world.inventory.get((store_id, part_no))
        keep_now = lot.safety_stock if lot else 0
        keep = max(keep_now + 1, busy)
        added = keep - keep_now
        holding = added * part.cost * HOLDING_RATE
        # Each stall is valued at the labor on the line it stopped (a wiper stall risks 0.2 h, a
        # rotor stall 1.5 h), never more than the average stall the Monte Carlo measured.
        per = min(per_stall, at_risk[part_no] / n) if n else 0.0
        value = n / len(days) * WORKING_DAYS * AVOIDED_SHARE * per - holding
        if value <= 0:
            continue
        out.append(
            StockingSuggestion(
                part_no=part_no,
                description=part.description,
                part_class=part.part_class,
                days_short=short_days[part_no],
                stalls=n,
                daily_demand=round(statistics.fmean(demand), 2),
                busy_day_demand=busy,
                keep_now=keep_now,
                on_hand=lot.on_hand if lot else 0,
                keep=keep,
                added_cost=round(added * part.cost, 2),
                holding_per_year=round(holding, 2),
                value_per_year=round(value, -1),
            )
        )
    # Most stalls avoided for each rupee put on the shelf.
    return sorted(out, key=lambda s: -(s.stalls / max(1.0, s.added_cost)))[:8]


def aging(world: World, store_id: str, days: list[dict[str, Any]]) -> list[AgingStock]:
    """Units getting close to the end of their return window: move them to a store whose jobs need
    them today, or send them back while the OEM still takes them."""
    group = [s for s in world.stores.values() if s.group_id == world.stores[store_id].group_id]
    need: dict[str, Counter[str]] = defaultdict(Counter)  # store -> part -> units needed today
    for ro in world.repair_orders.values():
        if ro.status in (ROStatus.DONE, ROStatus.CANCELLED, ROStatus.NO_SHOW):
            continue
        for ln in ro.lines:
            for lp in ln.parts:
                if not lp.issued:
                    need[ro.store_id][lp.part_no] += lp.qty
    used_here = Counter(p for d in days for p, q in d["demand"].items() if q)
    out = []
    for (sid, part_no), lot in world.inventory.items():
        if sid not in {s.id for s in group} or lot.on_hand <= lot.safety_stock:
            continue
        if world.parts[part_no].part_class in BULK:
            continue
        age = age_days(sid, part_no)
        if not AGING_FROM_DAYS <= age < RETURN_WINDOW_DAYS:
            continue
        if sid == store_id and used_here[part_no] > len(days) * 0.1:
            continue  # it moves here: old, but not idle
        part = world.parts[part_no]
        spare = lot.on_hand - lot.safety_stock
        others = [s for s in group if s.id != sid and need[s.id][part_no] > 0]
        target = max(others, key=lambda s: need[s.id][part_no], default=None)
        left = RETURN_WINDOW_DAYS - age
        why = (
            f"{target.short_name}'s jobs need {need[target.id][part_no]} today"
            if target
            else f"No demand nearby; the OEM takes it back for {left} more days"
        )
        out.append(
            AgingStock(
                store_id=sid,
                store_name=world.stores[sid].short_name,
                part_no=part_no,
                description=part.description,
                qty=spare,
                age_days=age,
                return_by_days=left,
                value=round(spare * part.cost, 2),
                move_to=target.id if target else None,
                move_to_name=target.short_name if target else None,
                why=why,
            )
        )
    return sorted(out, key=lambda a: (a.move_to is None, a.return_by_days, -a.value))[:8]


def heat(days: list[dict[str, Any]]) -> list[HeatRow]:
    totals: Counter[str] = Counter(s["part_class"] for d in days for s in d["shortages"])
    rows = []
    for cls, total in totals.most_common(10):
        counts = [sum(1 for s in d["shortages"] if s["part_class"] == cls) for d in days]
        rows.append(
            HeatRow(
                part_class=cls,
                label=LABELS.get(cls, cls.replace("_", " ").capitalize()),
                counts=counts,
                total=total,
            )
        )
    return rows


def sources(days: list[dict[str, Any]]) -> list[SourceShare]:
    allx = [s for d in days for s in d["shortages"]]
    by: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for s in allx:
        by[s["source"] or "unsolved"].append(s)
    out = []
    for src, rows in sorted(by.items(), key=lambda kv: -len(kv[1])):
        waits = [r["sourced_at"] - r["detected_at"] for r in rows if r["sourced_at"] is not None]
        out.append(
            SourceShare(
                source=src,
                shortages=len(rows),
                share=round(len(rows) / max(1, len(allx)), 4),
                median_minutes=round(statistics.median(waits)) if waits else None,
            )
        )
    return out


def model_card() -> ModelCard | None:
    models = _report("models.json")
    addon = models.get("addon")
    if not addon:
        return None
    from app.data.catalog import OP_CODES

    h = addon["holdout"]
    rates = [
        AddonRate(
            op_code=r["op"],
            description=OP_CODES[r["op"]].description if r["op"] in OP_CODES else r["op"],
            rule=r["rule"],
            learned=r["rate"],
            ci95=r["ci95"],
            jobs=r["n"],
            found=r["k"],
        )
        for r in sorted(addon["rules"].values(), key=lambda r: -r["n"])
    ]
    return ModelCard(
        method=addon["method"],
        history_days=models.get("history_days", 0),
        test_jobs=h["jobs"],
        brier_rule=h["brier_rule"],
        brier_learned=h["brier_learned"],
        rates=rates,
    )


def store_insights(world: World, store_id: str) -> Insights:
    history = load_history()
    days: list[dict[str, Any]] = history["days"] if history else []
    covers = bool(days) and days[0]["store_id"] == store_id
    per_stall = gp_per_stall()
    used = days if covers else []
    return Insights(
        store_id=store_id,
        history_days=len(days),
        covers_store=covers,
        clock=world.clock.t,
        stalls=sum(len(d["shortages"]) for d in used),
        stall_days=sum(1 for d in used if d["shortages"]),
        gp_per_stall=per_stall,
        stocking=stocking(world, store_id, used, per_stall) if covers else [],
        aging=aging(world, store_id, used),
        heat=heat(used),
        sources=sources(used),
        model=model_card(),
        caught_early_with=_mean("partspilot", "caught_early_rate"),
        minutes_to_source_with=_mean("partspilot", "median_time_to_source"),
        minutes_to_source_before=_mean("reactive", "median_time_to_source"),
    )


def _mean(policy: str, metric: str) -> float | None:
    try:
        return float(_report("impact_report.json")["policies"][policy][metric]["mean"])
    except (KeyError, TypeError, ValueError):
        return None
