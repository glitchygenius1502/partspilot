"""Re-planning entry point: one whole-day solve, cached per shop state, with a safe fallback."""

from __future__ import annotations

from app.engine.optimizer.cpsat import Solution, fallback, solve
from app.engine.optimizer.problem import Pin, Problem, build_problem
from app.sim.world import World

SECONDS = 3.0

_cache: dict[tuple[object, ...], tuple[Problem, Solution]] = {}


def replan(
    world: World,
    store_id: str,
    now: int,
    pins: list[Pin] | None = None,
    forced: dict[tuple[str, str, str], str] | None = None,
    seconds: float = SECONDS,
    deterministic: bool | None = None,
) -> tuple[Problem, Solution]:
    """Same shop state in, same plan out (a second click doesn't reshuffle anything)."""
    key = (
        world.uid,
        world.version,
        store_id,
        repr(sorted((p.ro_id, p.bay_id, p.tech_id, p.start) for p in pins or [])),
        repr(sorted((forced or {}).items())),
        seconds,
        deterministic,
    )
    if key in _cache:
        return _cache[key]
    problem = build_problem(world, store_id, now, pins, forced)
    solution = solve(problem, seconds, deterministic)
    if solution.status in ("infeasible", "timeout") and not pins:
        solution = fallback(problem)
    if len(_cache) > 256:
        _cache.clear()
    _cache[key] = (problem, solution)
    return problem, solution
