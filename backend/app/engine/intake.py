"""Walk-in and same-day intake: quote a visit before booking it (use case 1).

An advisor (or the agent, by voice) describes the car and the concern. The quote says which work
that is, whether each part is on the shelf (or when it can be here), and offers up to two slots:

- *Least disruption*: the first gap where every booked job stays exactly where it is.
- *Soonest*: the first gap if internal backlog work (recon, prep) yields, offered only when it's
  meaningfully earlier. Customer jobs never move for a quote; backlog moves are the dispatcher's.

Nothing is written to the shop until the visit is booked, and booking re-checks the quote first.
"""

from __future__ import annotations

import math
import re
from typing import Literal

from app.data.catalog import OP_CODES, PLATFORMS, Platform
from app.domain.intake import Quote, QuoteIn, QuoteLine, QuoteOption, QuotePart
from app.domain.models import Interval, LinePart, Minute, RepairOrder, ROLine, ROStatus, SourceKind, Vehicle
from app.engine.atp import atp
from app.engine.detector import OPEN_STATUSES
from app.engine.eligibility import duration_minutes
from app.engine.fitment import bom_for
from app.engine.greedy import greedy_schedule
from app.engine.sourcing import find_sources
from app.sim.world import World

QUOTABLE = {code for code, op in OP_CODES.items() if op.category not in ("internal", "recall")}
SOONER_BY = 15  # "soonest" must beat "least disruption" by at least this many minutes
WAITER_HANDBACK = 10  # wash, invoice, keys
DROPOFF_HANDBACK = 30

# Words a customer uses → the op code an advisor would write. Checked in order; first match wins
# per family, so "brakes grinding, and an oil change" becomes two lines.
# English, Spanish and Hindi: a walk-in is described however the customer says it.
CONCERNS: list[tuple[str, str]] = [
    (r"check engine|engine light|\bcel\b|diagnos|luz del motor|testigo|इंजन लाइट|चेक इंजन", "DIAG"),
    (r"rotor|\bdiscos?\b|रोटर", "BRK-F-PR"),
    (r"grind|squeal|squeak|brake|pads?\b|\bfrenos?\b|frenar|pastillas?|rechin|ब्रेक|पैड", "BRK-F-PADS"),
    (r"\boil\b|oil change|lube|aceite|ऑयल|तेल", "OIL-SYN"),
    (r"rotat|rotaci|टायर रोटेशन", "TIRE-ROT"),
    (r"battery|won'?t start|dead|jump|bater[ií]a|no arranca|no prende|बैटरी|स्टार्ट नहीं", "BATT-12V"),
    (r"wiper|streak|limpiaparabrisas|plumas|वाइपर", "WIPER"),
    (r"cabin|musty|smell|filtro de cabina|\bolor\b|केबिन|बदबू", "CAB-FLT"),
    (r"engine air filter|air filter|filtro de aire|एयर फ़िल्टर|एयर फिल्टर", "AIR-FLT"),
    (r"align|pulls|pulling|alinea|se va (hacia|para)|अलाइनमेंट", "ALIGN-4W"),
    (
        r"\ba/?c\b|air ?con|not cold|blow(s|ing) warm|aire acondicionado|no enfr[ií]a|एसी|ठंडा नहीं",
        "AC-RECHARGE",
    ),
    (r"tpms|tire pressure|presi[oó]n de (las )?llantas?|टायर प्रेशर", "TPMS"),
    (r"coolant|overheat|refrigerante|anticongelante|se calienta|sobrecalient|कूलेंट", "COOL-FLUSH"),
    (r"spark|misfire|buj[ií]as?|स्पार्क प्लग|मिसफ़ायर", "SPARK"),
    (r"30k|30,000|30000", "MAINT-30K"),
    (r"60k|60,000|60000", "MAINT-60K"),
    (r"inspect|look at|check it|noise|inspecci|revis|ruido|जाँच|जांच|आवाज़|आवाज", "MPI"),
]


class IntakeError(ValueError):
    pass


def resolve_platform(model: str, year: int) -> Platform:
    """'2019 Camry' → the Camry 2.5L platform; 'RAV4 hybrid' → the hybrid. Synthetic catalog only."""
    text = model.lower().replace(" ", "").replace("-", "")
    wants_hybrid = "hybrid" in text
    candidates = [
        p
        for p in PLATFORMS.values()
        if p.model.lower().replace(" ", "") in text and p.year_from <= year <= p.year_to
    ]
    if wants_hybrid:
        candidates = [p for p in candidates if p.powertrain == "hybrid"] or candidates
    if not candidates:
        known = ", ".join(sorted({p.model for p in PLATFORMS.values()}))
        raise IntakeError(f"This demo's catalog doesn't cover a {year} {model.strip()}. Try one of: {known}.")
    return max(candidates, key=lambda p: ((p.powertrain == "hybrid") == wants_hybrid, p.popularity))


def read_concern(concern: str, ops: list[str]) -> tuple[list[str], str]:
    """The op codes for the visit, and how we read the request (shown to the advisor)."""
    if ops:
        bad = [o for o in ops if o not in QUOTABLE]
        if bad:
            raise IntakeError(f"Unknown or internal op codes: {', '.join(bad)}.")
        return list(dict.fromkeys(ops)), "As entered."
    text = concern.lower()
    found: list[str] = []
    for pattern, code in CONCERNS:
        if code == "BRK-F-PADS" and "BRK-F-PR" in found:
            continue
        if re.search(pattern, text) and code not in found:
            found.append(code)
    if not found:
        return ["DIAG"], "No exact match, so it starts with a diagnostic."
    words = ", ".join(OP_CODES[c].description.lower() for c in found)
    return found, f"Read as: {words}."


def _round_up(t: Minute, step: int) -> Minute:
    return int(math.ceil(t / step) * step)


def _promise(end: Minute, waiter: bool) -> Minute:
    return _round_up(end + WAITER_HANDBACK, 5) if waiter else _round_up(end + DROPOFF_HANDBACK, 15)


def _ephemeral_ro(
    world: World, store_id: str, plat: Platform, year: int, ops: list[str], body: QuoteIn
) -> RepairOrder:
    vehicle = Vehicle(
        vin="QUOTE",
        year=year,
        make=plat.make,
        model=plat.model,
        engine=plat.engine,
        mileage=64_000,  # km
        is_ev=plat.powertrain == "ev",
    )
    rid = "ro-quote"
    lines = [
        ROLine(
            id=f"{rid}-l{i}",
            op_code=code,
            description=OP_CODES[code].description,
            flat_rate_hours=OP_CODES[code].flat_rate_hours,
            parts=bom_for(world, code, vehicle),
        )
        for i, code in enumerate(ops, start=1)
    ]
    now = world.clock.t
    return RepairOrder(
        id=rid,
        number="QUOTE",
        store_id=store_id,
        customer_id="quote",
        vehicle_vin="QUOTE",
        vehicle_label=f"{year} {plat.model}",
        lines=lines,
        waiter=body.waiter,
        arrival_time=max(now, body.arrive or now),
        promise_time=24 * 60,
    )


def _part_status(world: World, ro: RepairOrder, line: ROLine, lp: LinePart, need: Minute) -> QuotePart:
    part = world.parts[lp.part_no]
    common = {"part_no": lp.part_no, "description": part.description, "qty": lp.qty}
    if atp(world, ro.store_id, lp.part_no, need) >= lp.qty:
        return QuotePart(**common, status="on_shelf", ready=world.clock.t, source="On the shelf")
    result = find_sources(world, ro, line.id, lp.part_no, world.clock.t)
    best = next((o for o in result.options if o.id == result.recommended_id and o.allowed), None)
    if best is None:
        return QuotePart(**common, status="unavailable", source="No source today")
    kind: Literal["transfer", "order"] = (
        "transfer" if best.kind in (SourceKind.SISTER_STORE, SourceKind.NETWORK_STORE) else "order"
    )
    return QuotePart(**common, status=kind, ready=best.ready_p80, source=best.source_name)


def _busy(
    world: World, store_id: str, now: Minute, with_backlog: bool
) -> tuple[dict[str, list[Interval]], dict[str, list[Interval]], dict[str, list[RepairOrder]]]:
    """Who and which bay is taken when (the same view the advisor's squeeze-in uses). Without
    backlog, internal flex work is treated as movable: it yields to a customer."""
    tech: dict[str, list[Interval]] = {}
    bay: dict[str, list[Interval]] = {}
    flex_by_bay: dict[str, list[RepairOrder]] = {}
    for other in world.ros_for(store_id):
        if other.status not in OPEN_STATUSES:
            continue
        start = other.resume_at if other.status == ROStatus.WAITING_ON_PARTS else other.start
        movable_flex = other.is_flex and other.status == ROStatus.SCHEDULED
        if movable_flex and other.bay_id:
            flex_by_bay.setdefault(other.bay_id, []).append(other)
        if movable_flex and not with_backlog:
            continue
        if other.tech_id and start is not None and other.end is not None:
            tech.setdefault(other.tech_id, []).append(Interval(start=start, end=other.end))
        if other.bay_id and other.status == ROStatus.WAITING_ON_PARTS and other.pinned:
            bay.setdefault(other.bay_id, []).append(Interval(start=now, end=other.end or 24 * 60))
        elif other.bay_id and start is not None and other.end is not None:
            bay.setdefault(other.bay_id, []).append(Interval(start=start, end=other.end))
    return tech, bay, flex_by_bay


def _slot(
    world: World, ro: RepairOrder, not_before: Minute, with_backlog: bool
) -> tuple[RepairOrder, list[str]] | None:
    trial = ro.model_copy(deep=True)
    tech_busy, bay_busy, flex_by_bay = _busy(world, ro.store_id, world.clock.t, with_backlog)
    techs = [x for x in world.technicians_for(ro.store_id) if x.available]
    greedy_schedule([trial], techs, world.bays_for(ro.store_id), tech_busy, bay_busy, not_before=not_before)
    if trial.start is None or trial.end is None or trial.bay_id is None:
        return None
    bumps = sorted(
        f.number
        for flex in flex_by_bay.values()
        for f in flex
        if f.start is not None
        and f.end is not None
        and (f.bay_id == trial.bay_id or f.tech_id == trial.tech_id)
        and f.start < trial.end
        and trial.start < f.end
    )
    if with_backlog:
        bumps = []
    return trial, bumps


def _option(
    world: World, kind: Literal["soonest", "least"], trial: RepairOrder, bumps: list[str], waiter: bool
) -> QuoteOption:
    assert trial.start is not None and trial.end is not None and trial.tech_id and trial.bay_id
    tech, bay = world.technicians[trial.tech_id], world.bays[trial.bay_id]
    if kind == "soonest":
        label = "Soonest"
        note = f"Backlog work yields ({', '.join(bumps)}); the dispatcher moves it." if bumps else ""
    else:
        label = "Least disruption"
        note = "Nobody else's job moves."
    return QuoteOption(
        id=kind,
        label=label,
        start=trial.start,
        end=trial.end,
        promise=_promise(trial.end, waiter),
        tech_id=tech.id,
        tech_name=tech.name,
        bay_id=bay.id,
        bay_name=bay.name,
        bumps=bumps,
        note=note,
    )


def quote(world: World, store_id: str, body: QuoteIn, quote_id: str) -> Quote:
    plat = resolve_platform(body.model, body.year)
    ops, matched = read_concern(body.concern, body.ops)
    ro = _ephemeral_ro(world, store_id, plat, body.year, ops, body)
    lines: list[QuoteLine] = []
    ready = ro.arrival_time
    warnings: list[str] = []
    for line in ro.lines:
        parts = [_part_status(world, ro, line, lp, ro.arrival_time) for lp in line.parts]
        for p in parts:
            if p.status == "unavailable":
                warnings.append(f"No source today for {p.description.lower()} ({p.part_no}).")
            elif p.ready is not None:
                ready = max(ready, p.ready)
        lines.append(
            QuoteLine(
                op_code=line.op_code, description=line.description, hours=line.flat_rate_hours, parts=parts
            )
        )
    close = world.stores[store_id].close_time
    options: list[QuoteOption] = []
    least = _slot(world, ro, ready, with_backlog=True)
    soon = _slot(world, ro, ready, with_backlog=False)
    if (
        soon is not None
        and soon[1]
        and (
            least is None
            or least[0].start is None
            or (soon[0].start or 0) <= (least[0].start or 0) - SOONER_BY
        )
    ):
        options.append(_option(world, "soonest", soon[0], soon[1], body.waiter))
    if least is not None:
        options.append(_option(world, "least", least[0], [], body.waiter))
    options = [o for o in options if o.end <= close + 60]
    if not options:
        warnings.append("No room left today. Book it for tomorrow, or drop it off and we'll fit it in.")
    hours = sum(ln.hours for ln in lines)
    if options and body.waiter and duration_minutes(hours, 1.0) > 120:
        warnings.append("That's more than two hours of work: a loaner or a drop-off may suit them better.")
    return Quote(
        id=quote_id,
        store_id=store_id,
        created_at=world.clock.t,
        version=world.version,
        request=body,
        platform_id=plat.id,
        vehicle_label=f"{body.year} {plat.make} {plat.model}",
        matched=matched,
        lines=lines,
        parts_ready=ready,
        options=options,
        warnings=warnings,
    )
