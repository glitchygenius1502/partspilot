"""Fitment: which exact part number a vehicle needs for an op code."""

from __future__ import annotations

from app.data.catalog import OP_CODES, PLATFORMS, Platform, platform_for
from app.domain.models import LinePart, Vehicle
from app.sim.world import World


def platform_of(vehicle: Vehicle) -> Platform | None:
    return platform_for(vehicle.make, vehicle.model, vehicle.year, vehicle.engine)


def resolve_part(world: World, part_class: str, vehicle: Vehicle) -> str | None:
    """Current OEM number for this class on this vehicle (follows supersessions)."""
    plat = platform_of(vehicle)
    if plat is None:
        return None
    return world.part_index.get((part_class, plat.id))


def interchangeable(world: World, part_no: str) -> list[str]:
    """The number itself plus older numbers it supersedes (old stock can be used)."""
    out = [part_no]
    part = world.parts.get(part_no)
    while part is not None and part.supersedes:
        out.append(part.supersedes)
        part = world.parts.get(part.supersedes)
    return out


def equivalents(world: World, part_no: str) -> list[str]:
    """Aftermarket or reman alternatives to an OEM number."""
    return [p.part_no for p in world.parts.values() if p.equivalent_of == part_no]


def bom_for(world: World, op_code: str, vehicle: Vehicle) -> list[LinePart]:
    op = OP_CODES[op_code]
    parts: list[LinePart] = []
    for item in op.bom:
        part_no = resolve_part(world, item.part_class, vehicle)
        if part_no is not None:
            parts.append(LinePart(part_no=part_no, part_class=item.part_class, qty=item.qty))
    return parts


__all__ = ["PLATFORMS", "bom_for", "equivalents", "interchangeable", "platform_of", "resolve_part"]
