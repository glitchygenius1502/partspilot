"""Session world factory (kept as the stable import path; the real work is in generator.py)."""

from __future__ import annotations

from app.data.generator import available_scenarios, build_world

SCENARIOS = tuple(available_scenarios())

__all__ = ["SCENARIOS", "build_world"]
