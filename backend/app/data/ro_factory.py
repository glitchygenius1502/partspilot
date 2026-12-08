"""Turning a repair-order spec (scenario file, booking or walk-in event) into a live RepairOrder."""

from __future__ import annotations

import random

from pydantic import BaseModel, ConfigDict

from app.data.catalog import OP_CODES, PLATFORMS
from app.data.vin import make_vin
from app.domain.models import Customer, CustomerContact, PayType, RepairOrder, ROLine, Vehicle
from app.engine.eligibility import duration_minutes
from app.engine.fitment import bom_for
from app.sim.world import World
from app.time_fmt import parse_clock


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ROSpec(_Strict):
    ro: str
    cust: str
    lang: str = "en"
    veh: tuple[str, int, str, int]
    ops: list[str]
    waiter: bool = False
    pay: PayType = PayType.CUSTOMER
    arrive: str
    opened: str | None = None
    promise: str
    tech: str | None = None
    bay: str | None = None
    start: str | None = None
    flex: bool = False
    locked: bool = False  # hold the booked slot through automatic re-plans
    note: str = ""
    store: str | None = None
    channel: str | None = None


def _customer(world: World, full_name: str, lang: str, store_id: str) -> Customer:
    first, _, last = full_name.partition(" ")
    cid = world.next_id("cus")
    customer = Customer(id=cid, first_name=first, language=lang, loaner_eligible=store_id == "downtown")
    world.customers[cid] = customer
    world.contacts[cid] = CustomerContact(
        customer_id=cid, last_name=last or "", phone=f"512-555-{len(world.contacts) % 100:04d}"
    )
    return customer


def _vehicle(world: World, plat_id: str, year: int, trim: str, miles: int, rng: random.Random) -> Vehicle:
    plat = PLATFORMS[plat_id]
    vin = make_vin(plat.model, year, rng)
    while vin in world.vehicles:
        vin = make_vin(plat.model, year, rng)
    vehicle = Vehicle(
        vin=vin,
        year=year,
        make=plat.make,
        model=plat.model,
        engine=plat.engine,
        trim=trim,
        mileage=round(miles * 1.609344),  # the scenario's odometers are written in miles; India reads km
        is_ev=plat.powertrain == "ev",
    )
    world.vehicles[vin] = vehicle
    return vehicle


def ro_from_spec(world: World, store_id: str, spec: ROSpec, rng: random.Random) -> RepairOrder:
    """Create a repair order (with resolved parts and optional pre-dispatched slot) from a spec."""
    plat_id, year, trim, miles = spec.veh
    vehicle = _vehicle(world, plat_id, year, trim, miles, rng)
    customer = _customer(world, spec.cust, spec.lang, store_id)
    ro_id = f"ro-{store_id[:2]}-{spec.ro}".lower()
    lines = []
    for i, code in enumerate(spec.ops, start=1):
        op = OP_CODES[code]
        lines.append(
            ROLine(
                id=f"{ro_id}-l{i}",
                op_code=code,
                description=op.description,
                flat_rate_hours=op.flat_rate_hours,
                parts=bom_for(world, code, vehicle),
            )
        )
    label = f"{vehicle.year} {vehicle.model} {vehicle.trim}".strip()
    is_internal = spec.pay == PayType.INTERNAL
    ro = RepairOrder(
        id=ro_id,
        number=spec.ro,
        store_id=store_id,
        customer_id=customer.id,
        vehicle_vin=vehicle.vin,
        vehicle_label=label,
        customer_label=spec.cust if is_internal else customer.first_name,
        lines=lines,
        pay_type=spec.pay,
        waiter=spec.waiter,
        is_flex=spec.flex,
        slot_locked=spec.locked,
        arrival_time=parse_clock(spec.arrive),
        promise_time=parse_clock(spec.promise),
        opened_at=parse_clock(spec.opened) if spec.opened else None,
        channel=spec.channel or ("walk-in" if spec.opened else "phone"),
        note=spec.note,
    )
    if spec.tech and spec.bay and spec.start:
        tech = world.technicians[spec.tech]
        bay_id = spec.bay if "-" in spec.bay else f"{store_id}-{spec.bay}"
        ro.tech_id, ro.bay_id = tech.id, bay_id
        ro.start = parse_clock(spec.start)
        ro.end = ro.start + duration_minutes(sum(ln.flat_rate_hours for ln in lines), tech.efficiency)
    world.repair_orders[ro.id] = ro
    return ro
