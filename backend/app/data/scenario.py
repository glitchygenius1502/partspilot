"""Builds a fresh World for a session. M0: static group shape; M1 adds the generated day."""

from __future__ import annotations

from app.data import seed_static
from app.sim.world import World

SCENARIOS = ("demo_day",)


def build_world(scenario: str = "demo_day", seed: int = 42) -> World:
    if scenario not in SCENARIOS:
        raise ValueError(f"unknown scenario '{scenario}'")
    world = World(seed=seed, scenario=scenario)
    world.stores = {s.id: s.model_copy(deep=True) for s in seed_static.STORES}
    world.bays = {b.id: b.model_copy(deep=True) for b in seed_static.BAYS}
    world.technicians = {t.id: t.model_copy(deep=True) for t in seed_static.TECHNICIANS}
    return world
