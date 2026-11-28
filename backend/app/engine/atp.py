"""Available-to-promise: how many units of a part a store can still commit at a given time.

Projected balance P(t) = on_hand + inbound arriving by t (at its P80 ETA) - reservations due by t.
A new demand at t may take a unit only if no later commitment would go short, so
ATP(t) = min over every breakpoint >= t of P.
"""

from __future__ import annotations

from app.domain.models import Inbound, InboundStatus, Minute
from app.sim.world import World

_ACTIVE = (InboundStatus.ORDERED, InboundStatus.IN_TRANSIT)


def general_inbound(world: World, store_id: str, part_no: str) -> list[Inbound]:
    """Open orders that aren't earmarked for one specific RO, earliest first."""
    rows = [
        i
        for i in world.inbound.values()
        if i.store_id == store_id and i.part_no == part_no and i.status in _ACTIVE and i.ro_id is None
    ]
    return sorted(rows, key=lambda i: i.eta_p80)


def on_hand(world: World, store_id: str, part_no: str) -> int:
    lot = world.inventory.get((store_id, part_no))
    return lot.on_hand if lot else 0


def _balance(world: World, store_id: str, part_no: str, t: Minute, exclude_ro: str | None) -> int:
    supply = sum(i.qty for i in general_inbound(world, store_id, part_no) if i.eta_p80 <= t)
    demand = sum(
        r.qty
        for r in world.reservations.values()
        if r.store_id == store_id and r.part_no == part_no and r.need_by <= t and r.ro_id != exclude_ro
    )
    return on_hand(world, store_id, part_no) + supply - demand


def _breakpoints(world: World, store_id: str, part_no: str, t: Minute) -> list[Minute]:
    pts = {t}
    pts.update(i.eta_p80 for i in general_inbound(world, store_id, part_no) if i.eta_p80 > t)
    pts.update(
        r.need_by
        for r in world.reservations.values()
        if r.store_id == store_id and r.part_no == part_no and r.need_by > t
    )
    pts.add(10_000)  # far future: every commitment counted
    return sorted(pts)


def atp(world: World, store_id: str, part_no: str, t: Minute, exclude_ro: str | None = None) -> int:
    return max(
        0,
        min(
            _balance(world, store_id, part_no, tau, exclude_ro)
            for tau in _breakpoints(world, store_id, part_no, t)
        ),
    )


def earliest_atp(
    world: World, store_id: str, part_no: str, qty: int, from_t: Minute, exclude_ro: str | None = None
) -> tuple[Minute | None, Inbound | None]:
    """First time `qty` units can be promised, and the delivery that makes it possible."""
    if atp(world, store_id, part_no, from_t, exclude_ro) >= qty:
        return from_t, None
    for inbound in general_inbound(world, store_id, part_no):
        if inbound.eta_p80 > from_t and atp(world, store_id, part_no, inbound.eta_p80, exclude_ro) >= qty:
            return inbound.eta_p80, inbound
    return None, None
