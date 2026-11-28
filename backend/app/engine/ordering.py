"""Placing vendor orders (and using superseded stock) for a specific repair order line."""

from __future__ import annotations

from app.domain.models import Inbound, InboundStatus, Minute, RepairOrder, SourceKind
from app.domain.sourcing import PurchaseOrder, SourceOption
from app.engine.fitment import interchangeable
from app.engine.reservations import reserve_ro
from app.sim.world import World
from app.time_fmt import clock


class OrderError(ValueError):
    pass


def place_order(
    world: World, ro: RepairOrder, line_id: str, option: SourceOption, now: Minute, by: str
) -> PurchaseOrder:
    if option.kind not in (SourceKind.VENDOR, SourceKind.OEM):
        raise OrderError("not a vendor option")
    if not option.allowed:
        raise OrderError(option.blocked_reason or "option not allowed")
    line = next(ln for ln in ro.lines if ln.id == line_id)
    original = next(
        (
            p
            for p in line.parts
            if p.part_no == option.part_no
            or world.parts[option.part_no].equivalent_of == p.part_no
            or option.part_no in interchangeable(world, p.part_no)
        ),
        None,
    )
    if original is None:
        raise OrderError("option doesn't match a part on this line")
    vendor = world.vendors[option.source_id]
    po_id = world.next_id("po")
    inbound = Inbound(
        id=f"in-{po_id}",
        store_id=ro.store_id,
        part_no=option.part_no,
        qty=option.qty,
        source_kind=option.kind,
        source_id=vendor.id,
        eta_p50=option.ready_p50,
        eta_p80=option.ready_p80,
        status=InboundStatus.ORDERED,
        ro_id=ro.id,
    )
    world.inbound[inbound.id] = inbound
    substituted = None
    if option.part_no != original.part_no and world.parts[option.part_no].equivalent_of == original.part_no:
        substituted = original.part_no
        original.substituted_for = original.part_no
        original.part_no = option.part_no
    original.inbound_id = inbound.id
    po = PurchaseOrder(
        id=po_id,
        vendor_id=vendor.id,
        vendor_name=vendor.name,
        store_id=ro.store_id,
        part_no=option.part_no,
        description=world.parts[option.part_no].description,
        qty=option.qty,
        method=option.method,
        unit_cost=option.unit_cost,
        freight=option.freight,
        ro_id=ro.id,
        line_id=line.id,
        inbound_id=inbound.id,
        created_at=now,
        substituted_for=substituted,
    )
    world.purchase_orders[po.id] = po
    swap = f" ({world.parts[option.part_no].brand} equivalent)" if substituted else ""
    world.note(
        ro.id,
        now,
        "order",
        f"{by} ordered {option.qty} × {option.part_no}{swap} from {vendor.name}; "
        f"ETA {clock(option.ready_p50)}.",
    )
    return po


def use_superseded(world: World, ro: RepairOrder, now: Minute, by: str) -> list[str]:
    notes = reserve_ro(world, ro, now)
    if not notes:
        raise OrderError("no superseded stock could be reserved")
    world.note(ro.id, now, "reserve", f"{by}: " + "; ".join(notes))
    return notes
