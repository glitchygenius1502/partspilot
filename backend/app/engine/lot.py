"""The lot: what a walk finds, which stage each car is in, and how to find one.

Findings map onto the service department's existing op codes (no new catalog work), so the parts
check, the shortage resolver and the dispatcher treat recon exactly like any other job.
"""

from __future__ import annotations

import re

from app.data.catalog import OP_CODES
from app.domain.lot import (
    HOLDING_COST_PER_DAY,
    NOT_SEEN_DAYS,
    ZONES,
    LotCar,
    LotStage,
    LotStatus,
    LotSummary,
    LotUnit,
    LotView,
)
from app.domain.models import RepairOrder, ROStatus
from app.sim.world import World
from app.time_fmt import clock

# What a lot walk can turn into work (recall and customer-only ops are left out on purpose).
LOT_OPS = {
    "WIPER",
    "CAB-FLT",
    "AIR-FLT",
    "BATT-12V",
    "BRK-INSP",
    "BRK-F-PADS",
    "TIRE-ROT",
    "OIL-SYN",
    "TPMS",
    "MPI",
    "RECON",
    "PDI",
}
FINDINGS: list[tuple[str, str]] = [  # English, Spanish and Hindi, as people say them on the lot
    (r"wiper|streak|smear|limpiaparabrisas|plumilla|वाइपर", "WIPER"),
    (r"cabin|musty|smell|odou?r|filtro de cabina|olor|केबिन|बदबू", "CAB-FLT"),
    (r"engine air filter|air filter|filtro de aire|एयर फ़िल्टर|एयर फिल्टर", "AIR-FLT"),
    (r"battery|won'?t start|dead|jump|slow crank|batería|no arranca|बैटरी|स्टार्ट नहीं", "BATT-12V"),
    (r"pads?\b|grind|squeal|pastillas|chirr|पैड", "BRK-F-PADS"),
    (r"brake|frenos?|ब्रेक", "BRK-INSP"),
    (r"tire pressure|tpms|low tire|presión|llanta baja|टायर प्रेशर", "TPMS"),
    (r"rotat|rotación|टायर घुमा", "TIRE-ROT"),
    (r"\boil\b|lube|aceite|तेल", "OIL-SYN"),
    (r"inspect|check it over|look it over|revisar|revisión|जाँच|जांच", "MPI"),
    (r"detail|recon|clean|full prep|lavado|detallado|limpieza|सफ़ाई|सफाई", "RECON"),
    (r"\bpdi\b|pre-?delivery|delivery prep|entrega", "PDI"),
]
COSMETIC = (
    r"scratch|dent|ding|chip|curb|scuff|crack(ed)? (windshield|glass)|bumper|"
    r"abolladura|rayón|rayado|golpe|डेंट|खरोंच|स्क्रैच"
)
OPEN_RO = {ROStatus.SCHEDULED, ROStatus.CHECKED_IN, ROStatus.IN_PROGRESS, ROStatus.WAITING_ON_PARTS}
SERVICE_STATUSES = {ROStatus.CHECKED_IN, ROStatus.IN_PROGRESS, ROStatus.WAITING_ON_PARTS}
STOCK_RE = re.compile(r"\b([UN])-?\s?(\d{4})\b", re.IGNORECASE)


def read_findings(text: str) -> tuple[list[str], list[str]]:
    """(op codes, cosmetic notes) from the associate's words."""
    t = text.lower()
    ops: list[str] = []
    for pattern, code in FINDINGS:
        if code == "BRK-INSP" and "BRK-F-PADS" in ops:
            continue
        if re.search(pattern, t) and code not in ops:
            ops.append(code)
    cosmetic = [m.group(0) for m in re.finditer(COSMETIC, t)]
    return ops, list(dict.fromkeys(cosmetic))


def stock_number(text: str) -> str | None:
    m = STOCK_RE.search(text)
    return f"{m.group(1).upper()}{m.group(2)}" if m else None


def recon_ro(world: World, unit: LotUnit) -> RepairOrder | None:
    ro = world.repair_orders.get(unit.recon_ro_id or "")
    return ro if ro is not None and ro.status in OPEN_RO else None


def stage(world: World, unit: LotUnit) -> LotStage:
    if unit.status == LotStatus.SOLD:
        return "sold"
    if unit.status == LotStatus.HOLD:
        return "hold"
    ro = recon_ro(world, unit)
    if ro is not None:
        if ro.status == ROStatus.WAITING_ON_PARTS:
            return "waiting_parts"
        if ro.status == ROStatus.IN_PROGRESS:
            return "in_recon"
        return "recon_queued"
    if unit.status == LotStatus.NEEDS_RECON:
        return "needs_recon"
    return "front_line"


def _recon_note(world: World, ro: RepairOrder | None) -> str:
    if ro is None:
        return ""
    risk = world.risks.get(ro.id)
    short = next((pc for pc in (risk.parts if risk else []) if pc.coverage in ("short", "inbound")), None)
    if short is not None:
        when = f", {clock(short.eta_p80)}" if short.eta_p80 is not None else ""
        src = f" ({short.inbound_source}{when})" if short.inbound_source else ""
        return f"Waiting on {short.description.lower()}{src}"
    if ro.start is not None:
        tech = world.technicians.get(ro.tech_id or "")
        bay = world.bays.get(ro.bay_id or "")
        who = f" with {tech.name.split()[0]}" if tech else ""
        where = f" in {bay.name}" if bay else ""
        return f"Booked {clock(ro.start)}{who}{where}"
    return "In the recon queue: the dispatcher fills an idle bay with it"


def car(world: World, unit: LotUnit) -> LotCar:
    ro = recon_ro(world, unit)
    return LotCar(
        stock_no=unit.stock_no,
        vin=unit.vin,
        label=unit.label,
        color=unit.color,
        kind=unit.kind,
        zone=unit.zone,
        row=unit.row,
        spot=unit.spot,
        place=unit.place,
        stage=stage(world, unit),
        days_on_lot=unit.days_on_lot,
        seen_days_ago=unit.seen_days_ago,
        mileage=unit.mileage,
        recon_ro_id=ro.id if ro else unit.recon_ro_id,
        recon_ro_number=ro.number if ro else None,
        recon_ready=ro.end if ro else None,
        recon_note=_recon_note(world, ro),
        cosmetic=unit.cosmetic,
        last_note=unit.notes[-1].text if unit.notes else "",
    )


def _status(ro: RepairOrder) -> str:
    return ro.status.value.replace("_", " ").capitalize()


def service_cars(world: World, store_id: str) -> list[LotCar]:
    """Customer cars here for service today, parked in the service lot (derived from the ROs)."""
    _, rows, per_row = ZONES["S"]
    out: list[LotCar] = []
    ros = sorted(
        (r for r in world.ros_for(store_id) if not r.is_flex and r.status in SERVICE_STATUSES),
        key=lambda r: (r.arrival_time, r.number),
    )
    for i, ro in enumerate(ros[: rows * per_row]):
        row, spot = i // per_row + 1, i % per_row + 1
        out.append(
            LotCar(
                stock_no=f"RO {ro.number}",
                vin=ro.vehicle_vin,
                label=ro.vehicle_label,
                color="",
                kind="service",
                zone="S",
                row=row,
                spot=spot,
                place=f"S{row}-{spot:02d}",
                stage="service",
                days_on_lot=0,
                seen_days_ago=0,
                mileage=world.vehicles[ro.vehicle_vin].mileage if ro.vehicle_vin in world.vehicles else 0,
                recon_ro_id=ro.id,
                recon_ro_number=ro.number,
                recon_ready=ro.promise_time,
                recon_note=f"{_status(ro)}, promised {clock(ro.promise_time)}",
            )
        )
    return out


def summary(world: World, cars: list[LotCar]) -> LotSummary:
    stock = [c for c in cars if c.kind != "service"]
    by: dict[str, int] = {}
    for c in cars:
        by[c.stage] = by.get(c.stage, 0) + 1
    waiting = [
        c
        for c in stock
        if c.kind == "used" and c.stage in ("needs_recon", "recon_queued", "in_recon", "waiting_parts")
    ]
    return LotSummary(
        total=len(cars),
        by_stage=by,
        not_seen=sorted(
            (c for c in stock if c.seen_days_ago >= NOT_SEEN_DAYS), key=lambda c: -c.seen_days_ago
        ),
        recon_days=round(sum(c.days_on_lot for c in waiting) / len(waiting), 1) if waiting else 0.0,
        holding_cost_per_day=round(len(waiting) * HOLDING_COST_PER_DAY, 2),
    )


def view(world: World, store_id: str) -> LotView:
    cars = [car(world, u) for u in world.lot.values()] + service_cars(world, store_id)
    return LotView(
        store_id=store_id,
        zones=ZONES,
        cars=cars,
        summary=summary(world, cars),
        recent=list(reversed(world.lot_log[-12:])),
    )


def find(world: World, query: str, limit: int = 5) -> list[LotCar]:
    """Stock number, the last digits of a VIN, or words like "white Camry 2019"."""
    q = query.strip().lower()
    if not q:
        return []
    stock = stock_number(q)
    if stock and stock in world.lot:
        return [car(world, world.lot[stock])]
    words = [
        w
        for w in re.split(r"[^a-z0-9]+", q)
        if w and w not in ("the", "a", "an", "where", "is", "find", "car")
    ]
    scored: list[tuple[int, LotUnit]] = []
    for u in world.lot.values():
        hay = f"{u.stock_no} {u.vin} {u.year} {u.make} {u.model} {u.trim} {u.color} {u.place}".lower()
        # Whole words (or their start): "in" from "walk-in" mustn't match "white".
        hits = sum(
            1
            for w in words
            if (len(w) >= 3 or w.isdigit())
            and (re.search(rf"\b{re.escape(w)}", hay) or (len(w) >= 5 and u.vin.lower().endswith(w)))
        )
        if hits:
            scored.append((hits, u))
    scored.sort(key=lambda x: (-x[0], x[1].stock_no))
    best = scored[0][0] if scored else 0
    return [car(world, u) for hits, u in scored if hits == best][:limit]


def describe_ops(ops: list[str]) -> str:
    return ", ".join(OP_CODES[o].description.lower() for o in ops)
