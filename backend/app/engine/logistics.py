"""Moving parts between stores: road distance, shuttle slots, hot-shots and couriers."""

from __future__ import annotations

import math

from app.domain.models import Minute, Store

ROAD_FACTOR = 1.3  # straight line -> road distance in town
CITY_KMPH = 28.0 * 1.609344  # about 45 km/h across town
PICK_MINUTES = 15  # pulling the part and logging the transfer
RUNNER_PER_KM = 4.0  # ₹ per km for a hot-shot: a two-wheeler runner (fuel and the rider's time)
COURIER_BASE = 250.0  # ₹ to call a local courier
COURIER_PER_KM = 10.0  # ₹ per km on top
COURIER_PICKUP_MINUTES = 40


def road_km(a: Store, b: Store) -> float:
    lat1, lon1, lat2, lon2 = map(math.radians, (a.lat, a.lng, b.lat, b.lng))
    h = math.sin((lat2 - lat1) / 2) ** 2 + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    return round(2 * 6371.0 * math.asin(math.sqrt(h)) * ROAD_FACTOR, 1)


def drive_minutes(km: float) -> int:
    return max(10, math.ceil(km / CITY_KMPH * 60 / 5) * 5)


def next_shuttle(times: list[Minute], now: Minute) -> Minute | None:
    """The group shuttle leaves at fixed times; parts must be pulled before it goes."""
    return next((t for t in sorted(times) if t - PICK_MINUTES >= now), None)
