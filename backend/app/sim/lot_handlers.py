"""LOT_UPDATE: one car on the lot walk.

The car is marked seen (and moved, if it moved). Findings become reconditioning work on a flex,
internal-pay RO, using the service department's own op codes, so its parts are reserved and checked
like any other job, and the dispatcher can put it into an idle bay.
"""

from __future__ import annotations

from typing import Any

from app.data.catalog import OP_CODES, PLATFORMS
from app.domain.events import Event, EventType
from app.domain.insight import Checkpoint
from app.domain.lot import ZONES, LotNote, LotStatus, LotUnit
from app.domain.models import Customer, PayType, RepairOrder, ROLine, Vehicle
from app.engine.fitment import bom_for
from app.engine.lot import LOT_OPS, recon_ro
from app.engine.reservations import reserve_ro
from app.sim.effects import Effects
from app.sim.world import World

FIRST_RECON_RO = 2001
INTERNAL = {"used": ("cus-lot-used", "Used inventory"), "new": ("cus-lot-new", "New inventory")}


class LotError(ValueError):
    pass


def _items(v: object) -> list[object]:
    return list(v) if isinstance(v, (list, tuple)) else []


def _ints(p: dict[str, object], key: str) -> int | None:
    v = p.get(key)
    return int(v) if isinstance(v, (int, str)) and str(v).isdigit() else None


def _vehicle(world: World, unit: LotUnit) -> Vehicle:
    if unit.vin not in world.vehicles:
        plat = PLATFORMS[unit.platform_id]
        world.vehicles[unit.vin] = Vehicle(
            vin=unit.vin,
            year=unit.year,
            make=unit.make,
            model=unit.model,
            engine=plat.engine,
            trim=unit.trim,
            mileage=unit.mileage,
            is_ev=plat.powertrain == "ev",
        )
    return world.vehicles[unit.vin]


def _internal_customer(world: World, unit: LotUnit) -> tuple[str, str]:
    label = INTERNAL[unit.kind][1]
    existing = next(
        (
            r.customer_id
            for r in world.repair_orders.values()
            if r.pay_type == PayType.INTERNAL and r.customer_label == label
        ),
        None,
    )
    if existing is not None:
        return existing, label
    cid = INTERNAL[unit.kind][0]
    world.customers.setdefault(cid, Customer(id=cid, first_name=label.split()[0], language="en"))
    return cid, label


def _next_number(world: World) -> str:
    used = {ro.number for ro in world.repair_orders.values()}
    n = FIRST_RECON_RO
    while f"I-{n}" in used:
        n += 1
    return f"I-{n}"


def _new_recon_ro(world: World, unit: LotUnit, ops: list[str], t: int, by: str, store_id: str) -> RepairOrder:
    vehicle = _vehicle(world, unit)
    customer_id, label = _internal_customer(world, unit)
    number = _next_number(world)
    rid = f"ro-{store_id[:2]}-{number}".lower()
    ro = RepairOrder(
        id=rid,
        number=number,
        store_id=store_id,
        customer_id=customer_id,
        vehicle_vin=unit.vin,
        vehicle_label=unit.label,
        customer_label=label,
        lines=[
            ROLine(
                id=f"{rid}-l{i}",
                op_code=code,
                description=OP_CODES[code].description,
                flat_rate_hours=OP_CODES[code].flat_rate_hours,
                parts=bom_for(world, code, vehicle),
            )
            for i, code in enumerate(ops, start=1)
        ],
        pay_type=PayType.INTERNAL,
        is_flex=True,
        arrival_time=t,
        promise_time=world.stores[store_id].close_time,
        opened_at=t,
        booked_at=t,
        channel="lot",
        note=f"Lot walk: stock {unit.stock_no}, {unit.color.lower()}",
    )
    world.repair_orders[ro.id] = ro
    world.note(ro.id, t, "booking", f"{by} found it on the lot walk ({unit.place}).", actor="staff")
    for n in reserve_ro(world, ro, t):
        world.note(ro.id, t, "reserve", n)
    return ro


def apply_lot_update(world: World, event: Event, fx: Effects) -> dict[str, Any]:
    p = event.payload
    unit = world.lot.get(str(p.get("stock_no", "")).upper())
    if unit is None:
        raise LotError(f"there's no stock number {p.get('stock_no')} on this lot")
    by = str(p.get("by", "Lot associate"))
    t = event.t
    # Check everything first: a refused update leaves the car exactly as it was.
    zone, row, spot = p.get("zone"), _ints(p, "row"), _ints(p, "spot")
    target: tuple[str, int, int] | None = None
    if zone is not None or row is not None or spot is not None:
        z = str(zone or unit.zone).upper()
        if z not in ("A", "B") or row is None or spot is None:
            raise LotError("a move needs a zone (A or B), a row and a spot")
        _, rows, per_row = ZONES[z]
        if not (1 <= row <= rows and 1 <= spot <= per_row):
            raise LotError(f"zone {z} has rows 1-{rows} and spots 1-{per_row}")
        other = next(
            (u for u in world.lot.values() if u is not unit and (u.zone, u.row, u.spot) == (z, row, spot)),
            None,
        )
        if other is not None:
            raise LotError(f"{z}{row}-{spot:02d} is taken by {other.stock_no}")
        target = (z, row, spot)
    ops = list(dict.fromkeys(str(o) for o in _items(p.get("ops"))))  # "wipers, wipers" is one line of work
    bad = [o for o in ops if o not in LOT_OPS]
    if bad:
        raise LotError(f"{', '.join(bad)} isn't lot work")
    # Seen, and where.
    moved = ""
    if target is not None and target != (unit.zone, unit.row, unit.spot):
        moved = f"moved {unit.place} → {target[0]}{target[1]}-{target[2]:02d}"
        unit.zone, unit.row, unit.spot = target  # type: ignore[assignment]
    unit.seen_days_ago, unit.seen_by = 0, by
    if p.get("hold") is True and unit.status != LotStatus.HOLD:
        unit.before_hold, unit.status = unit.status, LotStatus.HOLD
    elif p.get("hold") is False and unit.status == LotStatus.HOLD:
        unit.status, unit.before_hold = (
            unit.before_hold or LotStatus.FRONT_LINE,
            None,
        )  # a sold car stays sold
    cosmetic = [str(c) for c in _items(p.get("cosmetic"))][:4]
    for c in cosmetic:
        if c not in unit.cosmetic:
            unit.cosmetic.append(c)
    note = str(p.get("note", "")).strip()[:280]
    # Work.
    ro = recon_ro(world, unit)
    created = False
    follow_ups: list[Event] = []
    added: list[str] = []
    if ops:
        if ro is None:
            ro = _new_recon_ro(world, unit, ops, t, by, event.store_id)
            unit.recon_ro_id, created, added = ro.id, True, ops
            fx.touch(ro, Checkpoint.BOOKING)
        else:
            have = {ln.op_code for ln in ro.lines}
            added = [o for o in ops if o not in have]
            follow_ups = [
                Event(
                    type=EventType.RO_LINE_ADDED,
                    store_id=event.store_id,
                    t=t,
                    source=event.source,
                    payload={"ro_id": ro.id, "op": o, "note": "From the lot walk.", "by": by},
                )
                for o in added
            ]
        if unit.status == LotStatus.FRONT_LINE:
            unit.status = LotStatus.NEEDS_RECON
    bits = [
        b
        for b in (
            moved,
            f"needs {', '.join(OP_CODES[o].description.lower() for o in added)}" if added else "",
            "; ".join(cosmetic),
            note,
        )
        if b
    ]
    entry = LotNote(t=t, by=by, text=f"{unit.stock_no}: {'; '.join(bits) if bits else 'seen'} ({unit.place})")
    if bits:  # the person's own words when they gave them, else what PartsPilot recorded
        unit.notes.append(LotNote(t=t, by=by, text=note or "; ".join(bits)))
    world.lot_log.append(entry)
    fx.stores.add(event.store_id)
    return {
        "stock_no": unit.stock_no,
        "ro_id": ro.id if ro else None,
        "created": created,
        "added": added,
        "result": entry.text,
        "follow_ups": follow_ups,
        # Seen, moved or noted, with no new work: nothing about the schedule changed, so plans and
        # quotes made a moment ago stay valid.
        "schedule_neutral": not created and not added,
    }
