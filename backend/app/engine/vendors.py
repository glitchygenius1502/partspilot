"""Vendor ordering rules: delivery runs, cut-offs, emergency orders, and what each vendor carries."""

from __future__ import annotations

from dataclasses import dataclass

from app.domain.models import Minute, Part, PartType, Vendor, VendorType
from app.money import rupees

NEXT_DAY = 1440


@dataclass(frozen=True)
class VendorQuote:
    method: str  # delivery_run | emergency | stock_order
    ready_p50: Minute
    ready_p80: Minute
    unit_cost: float
    freight: float
    reliability: float
    note: str


RELIABILITY = {"v-toyota-pdc": 0.95, "v-lonestar": 0.90, "v-metro": 0.93, "v-quickparts": 0.72}
PRICE_FACTOR = {"v-toyota-pdc": 1.0, "v-lonestar": 1.08, "v-metro": 1.0, "v-quickparts": 0.92}
FREIGHT = {"v-toyota-pdc": 0.0, "v-lonestar": 12.0, "v-metro": 0.0, "v-quickparts": 0.0}
EMERGENCY_CUTOFF = 720  # PDC same-day emergency orders must be in by noon


def carries(vendor: Vendor, part: Part) -> bool:
    if vendor.type == VendorType.OEM:
        return part.type == PartType.OEM and part.superseded_by is None and part.cost > 0
    return part.type in (PartType.AFTERMARKET, PartType.REMAN)


def _spread(vendor: Vendor, p50: Minute) -> Minute:
    return p50 + max(10, round(vendor.lateness_sigma * 60))


def quotes(vendor: Vendor, part: Part, now: Minute) -> list[VendorQuote]:
    """Every way this vendor can get the part to the store, from `now`."""
    cost = round(part.cost * PRICE_FACTOR.get(vendor.id, 1.0), 2)
    freight = FREIGHT.get(vendor.id, 0.0)
    rel = RELIABILITY.get(vendor.id, 0.85)
    out: list[VendorQuote] = []
    if vendor.id == "v-toyota-pdc":
        if vendor.emergency_lead_minutes and now <= EMERGENCY_CUTOFF:
            p50 = now + vendor.emergency_lead_minutes
            out.append(
                VendorQuote(
                    "emergency",
                    p50,
                    _spread(vendor, p50),
                    cost,
                    vendor.emergency_surcharge,
                    rel,
                    f"Emergency order, +{rupees(vendor.emergency_surcharge)}. Same-day cut-off is noon.",
                )
            )
        if vendor.stock_order_cutoff is not None and vendor.next_day_arrival is not None:
            day = 0 if now <= vendor.stock_order_cutoff else 1
            p50 = NEXT_DAY * (day + 1) + vendor.next_day_arrival
            out.append(
                VendorQuote(
                    "stock_order",
                    p50,
                    p50 + 30,
                    cost,
                    0.0,
                    rel,
                    "Regular stock order: arrives on tomorrow morning's truck.",
                )
            )
        return out
    for run in sorted(vendor.delivery_runs):
        if run - vendor.run_lead_minutes >= now:
            out.append(
                VendorQuote(
                    "delivery_run",
                    run,
                    _spread(vendor, run),
                    cost,
                    freight,
                    rel,
                    f"Next delivery run; order by {_hhmm(run - vendor.run_lead_minutes)}.",
                )
            )
            break
    return out


def _hhmm(t: Minute) -> str:
    h, m = divmod(t % NEXT_DAY, 60)
    return f"{(h % 12) or 12}:{m:02d} {'AM' if h < 12 else 'PM'}"
