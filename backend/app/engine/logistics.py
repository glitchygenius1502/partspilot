"""Moving parts between stores: road distance, shuttle slots, hot-shots and couriers."""

from __future__ import annotations

import math

from app.domain.models import Minute, Store

ROAD_FACTOR = 1.3  # straight line -> road miles in town
CITY_MPH = 28.0
PICK_MINUTES = 15  # pulling the part and logging the transfer
COST_PER_MILE = 0.70
COURIER_BASE = 28.0
COURIER_PICKUP_MINUTES = 40


def road_miles(a: Store, b: Store) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a.lat, a.lng, b.lat, b.lng))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return round(2 * 3958.8 * math.asin(math.sqrt(h)) * ROAD_FACTOR, 1)


def drive_minutes(miles: float) -> int:
    return max(10, math.ceil(miles / CITY_MPH * 60 / 5) * 5)


def next_shuttle(times: list[Minute], now: Minute) -> Minute | None:
    """The group shuttle leaves at fixed times; parts must be pulled before it goes."""
    return next((t for t in sorted(times) if t - PICK_MINUTES >= now), None)
