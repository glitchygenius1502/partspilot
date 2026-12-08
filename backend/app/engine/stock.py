"""Shared helpers: when a line needs its parts, and how much to trust a shelf count."""

from __future__ import annotations

import math

from app.domain.models import InventoryLot, Minute, RepairOrder, ROLine

SETUP_MINUTES = 10  # parts are needed shortly after the job starts


def need_time(ro: RepairOrder, line: ROLine) -> Minute:
    """When this line's parts must be in the tech's hands."""
    if line.added_at is not None and (ro.start is None or ro.start <= line.added_at):
        return line.added_at  # found on the lift: needed now
    if ro.start is not None:  # booked, or found before the job starts: needed when it starts
        return ro.start + SETUP_MINUTES
    return ro.arrival_time + 30


def phantom_risk(lot: InventoryLot | None) -> float:
    """Chance the shelf doesn't actually hold what the system says (stale count x history of corrections)."""
    if lot is None or lot.on_hand <= 0:
        return 0.0
    staleness = 1 + lot.last_cycle_count_days / 60
    return min(0.6, lot.adjustment_rate * staleness)


def stock_confidence(lot: InventoryLot | None) -> float:
    return round(1 - phantom_risk(lot), 3)


def normal_cdf(z: float) -> float:
    return 0.5 * (1 + math.erf(z / math.sqrt(2)))


def p_late(eta_p50: Minute, eta_p80: Minute, need: Minute) -> float:
    """Probability a delivery lands after `need`, treating arrival as ~Normal(p50, sigma from p80)."""
    sigma = max(5.0, (eta_p80 - eta_p50) / 0.8416)
    return round(1 - normal_cdf((need - eta_p50) / sigma), 3)
