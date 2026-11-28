"""Who can do a job and where: skills, certifications, bay equipment, and job duration."""

from __future__ import annotations

import math

from app.data.catalog import OP_CODES
from app.domain.models import Bay, BayType, RepairOrder, TechLevel, Technician

_LEVEL = {TechLevel.C: 0, TechLevel.B: 1, TechLevel.A: 2}


def ro_hours(ro: RepairOrder) -> float:
    return sum(line.flat_rate_hours for line in ro.lines if line.status != "done")


def duration_minutes(hours: float, efficiency: float) -> int:
    """Clock time for flat-rate hours at this tech's efficiency, rounded up to 5 minutes."""
    return max(5, math.ceil(hours * 60 / max(efficiency, 0.5) / 5) * 5)


def bay_types_for(ro: RepairOrder) -> set[BayType]:
    allowed: set[BayType] | None = None
    for line in ro.lines:
        types = set(OP_CODES[line.op_code].bay_types)
        allowed = types if allowed is None else allowed & types
    return allowed or {BayType.GENERAL}


def tech_can_do(tech: Technician, ro: RepairOrder) -> bool:
    for line in ro.lines:
        op = OP_CODES[line.op_code]
        if _LEVEL[tech.level] < _LEVEL[op.min_level]:
            return False
        if not set(op.required_certs) <= set(tech.certs):
            return False
    return True


def bay_fits(bay: Bay, ro: RepairOrder) -> bool:
    return bay.type in bay_types_for(ro)
