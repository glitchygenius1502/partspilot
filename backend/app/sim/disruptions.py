"""Disruptions: what goes wrong on a service day.

`random_agenda` plans a seeded day's surprises up front (the same surprises whichever way the shop
runs, so a with/without comparison is fair). `inject` turns a menu choice in the live demo into a
concrete ARC event against whatever is happening right now.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field
from typing import Any

from app.data.catalog import OP_CODES, PLATFORMS
from app.domain.events import Event, EventType
from app.domain.models import PayType, ROStatus, SourceKind
from app.engine.addons import likely_addons
from app.engine.eligibility import duration_minutes
from app.sim.world import World
from app.time_fmt import clock

WALK_IN_OPS = [
    ("OIL-SYN", 8),
    ("BATT-12V", 3),
    ("TIRE-ROT", 3),
    ("BRK-F-PADS", 2),
    ("DIAG", 2),
    ("CAB-FLT", 1),
]
NAMES = ["Ana", "Ben", "Chloe", "Dev", "Ezra", "Fay", "Gus", "Ivy", "Jon", "Lia", "Max", "Noor"]


@dataclass
class Trigger:
    kind: str
    at: int | None = None  # fire at this time ...
    ro: str | None = None  # ... or this far into the work on this RO
    after_start: int | None = None
    payload: dict[str, Any] = field(default_factory=dict)
    done: bool = False


def _clock(t: int) -> str:
    return f"{t // 60:02d}:{t % 60:02d}"


def walk_in_payload(rng: random.Random, ro_number: str, at: int) -> dict[str, Any]:
    ops, weights = zip(*WALK_IN_OPS, strict=True)
    code = rng.choices(ops, weights=weights)[0]
    plat = rng.choice([p for p in PLATFORMS.values() if p.powertrain != "ev"])
    year = rng.randint(max(plat.year_from, 2015), plat.year_to)
    waiter = rng.random() < 0.55
    promise = min(17 * 60 + 30, at + int(OP_CODES[code].flat_rate_hours * 60) + (75 if waiter else 180))
    return {
        "ro": ro_number,
        "cust": f"{rng.choice(NAMES)} {rng.choice(['Lee', 'Diaz', 'Khan', 'Hart', 'Ng', 'Roy'])}",
        "veh": [plat.id, year, "LE" if plat.model != "Tacoma" else "SR5", max(500, (2026 - year) * 12000)],
        "ops": [code],
        "waiter": waiter,
        "arrive": _clock(at),
        "promise": _clock(promise),
        "channel": "walk-in",
    }


# Share of likely findings that become extra work on the day (found, and the customer says yes):
# about 1 customer job in 12.
ADDON_SHARE = 0.25


def random_agenda(world: World, seed: int) -> list[Trigger]:
    """A seeded day of ordinary trouble at the main store. Also plants phantom stock."""
    rng = random.Random(f"agenda:{seed}")
    store = world.stores[world.main_store_id]
    out: list[Trigger] = []
    techs = [t for t in world.technicians_for(store.id) if t.available]
    if techs and rng.random() < 0.15:
        tech = rng.choice(techs)
        out.append(Trigger("tech_out", at=store.open_time, payload={"technician_id": tech.id}))
    for ro in world.ros_for(store.id):
        if ro.is_flex:
            continue
        if ro.arrival_time > store.open_time + 30 and rng.random() < 0.05:
            out.append(Trigger("no_show", at=ro.arrival_time - 5, payload={"ro_no": ro.number}))
            continue
        if ro.pay_type != PayType.CUSTOMER or ro.start is None or ro.end is None:
            continue
        vehicle = world.vehicles[ro.vehicle_vin]
        for guess in likely_addons(world, ro, vehicle, learned=False)[:2]:
            if rng.random() < guess.probability * ADDON_SHARE:
                into = max(15, int((ro.end - ro.start) * rng.uniform(0.25, 0.6)))
                out.append(
                    Trigger(
                        "addon",
                        ro=ro.number,
                        after_start=into,
                        payload={
                            "ro_no": ro.number,
                            "op": guess.op_code,
                            "note": f"Found during the inspection ({guess.basis.lower()}).",
                        },
                    )
                )
                break
    for n in range(min(6, max(0, int(rng.gauss(3, 1.2))))):
        at = store.open_time + 30 + rng.choice(range(0, 6 * 60, 15))
        out.append(Trigger("walk_in", at=at, payload=walk_in_payload(rng, f"W{7100 + n}", at)))
    for (store_id, part_no), lot in world.inventory.items():
        if (
            store_id != store.id
            or lot.on_hand <= 0
            or world.parts[part_no].part_class in ("oil", "coolant", "atf")
        ):
            continue
        stale = lot.last_cycle_count_days > 45 or lot.adjustment_rate >= 0.03
        if stale and rng.random() < 0.3:
            world.phantom[(store_id, part_no)] = 1
    return out


def trigger_event(world: World, trig: Trigger) -> Event:
    kind = (
        EventType(trig.kind)
        if trig.kind in EventType.__members__
        else {
            "tech_out": EventType.TECH_UNAVAILABLE,
            "no_show": EventType.NO_SHOW,
            "walk_in": EventType.WALK_IN,
            "addon": EventType.RO_LINE_ADDED,
            "vendor_slip": EventType.VENDOR_ETA_CHANGED,
        }[trig.kind]
    )  # scripted moments carry their ARC event type directly
    return Event(
        type=kind, store_id=world.main_store_id, t=world.clock.t, source="sim", payload=dict(trig.payload)
    )


# --- The live menu ------------------------------------------------------------------------------

MENU: dict[str, tuple[str, str]] = {
    "vendor_slip": ("Vendor delivery slips", "The next delivery a job depends on comes 1–3 hours late."),
    "oem_backorder": ("OEM backorder", "Toyota PDC pushes an order to tomorrow morning."),
    "no_show": ("Customer no-show", "A booked customer won't make it in today."),
    "walk_in": ("Walk-in customer", "Someone pulls in for quick work and wants to wait."),
    "tech_out": ("Technician out", "A tech goes home sick; their jobs need a new owner."),
    "phantom_stock": ("Part not on the shelf", "The bin for an upcoming job is short by one at the pick."),
    "inspection_addon": ("Inspection finding", "A tech finds more work on a car in a bay."),
}


class NoTarget(ValueError):
    pass


def _next_inbound(world: World, store_id: str, kinds: set[SourceKind]) -> Any:
    rows = [
        i
        for i in world.inbound.values()
        if i.store_id == store_id and i.status in ("ordered", "in_transit") and i.source_kind in kinds
    ]
    rows.sort(key=lambda i: (i.ro_id is None, i.eta_p50))
    return rows[0] if rows else None


def inject(world: World, kind: str, rng: random.Random) -> tuple[Event, str]:
    """A concrete event for this disruption right now, and a sentence saying what happened."""
    store_id = world.main_store_id
    t = world.clock.t
    store = world.stores[store_id]
    if kind in ("vendor_slip", "oem_backorder"):
        kinds = {SourceKind.OEM} if kind == "oem_backorder" else {SourceKind.VENDOR, SourceKind.OEM}
        inbound = _next_inbound(world, store_id, kinds)
        if inbound is None:
            raise NoTarget("no delivery is on its way right now")
        p50 = (
            24 * 60 + 9 * 60 if kind == "oem_backorder" else inbound.eta_p50 + rng.choice([60, 90, 120, 180])
        )
        part = world.parts[inbound.part_no].description
        what = "tomorrow 9:00 AM" if kind == "oem_backorder" else clock(p50)
        return (
            Event(
                type=EventType.VENDOR_ETA_CHANGED,
                store_id=store_id,
                t=t,
                source="sim",
                payload={"inbound_id": inbound.id, "eta_p50": p50, "eta_p80": p50 + 30},
            ),
            f"{part} now arrives {what} (was {clock(inbound.eta_p50)}).",
        )
    if kind == "no_show":
        upcoming = sorted(
            (
                r
                for r in world.ros_for(store_id)
                if r.status == ROStatus.SCHEDULED and not r.is_flex and r.arrival_time > t
            ),
            key=lambda r: r.arrival_time,
        )
        if not upcoming:
            raise NoTarget("nobody else is due in today")
        # A scenario can name who stays away first (the demo day picks a customer whose absence gives
        # the dispatcher room without touching the story's cars); otherwise, the next one due in.
        rank = {number: i for i, number in enumerate(world.no_show_first)}
        named = [r for r in upcoming if r.number in rank]
        ro = min(named, key=lambda r: rank[r.number]) if named else upcoming[0]
        return (
            Event(type=EventType.NO_SHOW, store_id=store_id, t=t, source="sim", payload={"ro_no": ro.number}),
            f"RO {ro.number} ({ro.customer_label}, due {clock(ro.arrival_time)}) won't make it.",
        )
    if kind == "walk_in":
        if t >= store.close_time - 90:
            raise NoTarget("too close to closing for a walk-in")
        number = f"W{7200 + sum(1 for r in world.repair_orders.values() if r.number.startswith('W'))}"
        payload = walk_in_payload(rng, number, t)
        return (
            Event(type=EventType.WALK_IN, store_id=store_id, t=t, source="sim", payload=payload),
            f"{payload['cust']} walked in for {OP_CODES[payload['ops'][0]].description.lower()}"
            f"{' and is waiting' if payload['waiter'] else ''}.",
        )
    if kind == "tech_out":
        busy = [
            tech
            for tech in world.technicians_for(store_id)
            if tech.available
            and any(
                r.tech_id == tech.id and r.status in (ROStatus.SCHEDULED, ROStatus.CHECKED_IN)
                for r in world.ros_for(store_id)
            )
        ]
        if not busy:
            raise NoTarget("no technician has work left to hand over")
        tech = rng.choice(busy)
        return (
            Event(
                type=EventType.TECH_UNAVAILABLE,
                store_id=store_id,
                t=t,
                source="sim",
                payload={"technician_id": tech.id},
            ),
            f"{tech.name} went home sick.",
        )
    if kind == "phantom_stock":
        for ro in sorted(world.ros_for(store_id), key=lambda r: r.start or 9999):
            if ro.status not in (ROStatus.SCHEDULED, ROStatus.CHECKED_IN) or ro.start is None or ro.start < t:
                continue
            for line in ro.lines:
                for lp in line.parts:
                    lot = world.inventory.get((store_id, lp.part_no))
                    cls = world.parts[lp.part_no].part_class
                    if lot and lot.on_hand > 0 and cls not in ("oil", "coolant", "atf", "brake_fluid"):
                        return (
                            Event(
                                type=EventType.PICK_SHORT,
                                store_id=store_id,
                                t=t,
                                source="sim",
                                payload={"part_no": lp.part_no, "missing": 1},
                            ),
                            f"Bin {lot.bin} is one {world.parts[lp.part_no].description.lower()} short; "
                            f"RO {ro.number} needs it at {clock(ro.start)}.",
                        )
        raise NoTarget("no upcoming job takes a part from the shelf")
    if kind == "inspection_addon":
        working = [r for r in world.ros_for(store_id) if r.status == ROStatus.IN_PROGRESS and not r.is_flex]
        rng.shuffle(working)
        for ro in working:
            vehicle = world.vehicles[ro.vehicle_vin]
            guesses = likely_addons(world, ro, vehicle, learned=False)
            if guesses:
                guess = guesses[0]
                return (
                    Event(
                        type=EventType.RO_LINE_ADDED,
                        store_id=store_id,
                        t=t,
                        source="sim",
                        payload={
                            "ro_no": ro.number,
                            "op": guess.op_code,
                            "found_by": ro.tech_id,
                            "note": f"Found during the inspection ({guess.basis.lower()}).",
                        },
                    ),
                    f"RO {ro.number}: the tech found it needs {guess.description.lower()}.",
                )
        raise NoTarget("no car in a bay right now has a likely finding")
    raise NoTarget(f"unknown disruption '{kind}'")


def menu_state(world: World) -> list[dict[str, Any]]:
    rng = random.Random(0)
    out = []
    for kind, (label, detail) in MENU.items():
        try:
            inject(world, kind, rng)
            available, why = True, ""
        except NoTarget as exc:
            available, why = False, str(exc)
        out.append({"kind": kind, "label": label, "detail": detail, "available": available, "why": why})
    return out


def duration_for(world: World, op_code: str, tech_eff: float = 1.0) -> int:
    return duration_minutes(OP_CODES[op_code].flat_rate_hours, tech_eff)
