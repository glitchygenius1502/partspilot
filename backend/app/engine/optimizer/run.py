"""Re-planning entry point: one whole-day solve, cached per shop state, with a safe fallback."""

from __future__ import annotations

import asyncio
import weakref

from app.engine.optimizer.cpsat import Solution, fallback, solve
from app.engine.optimizer.problem import Pin, Problem, build_problem
from app.sim.world import World

SECONDS = 3.0
MAX_PARALLEL_SOLVES = 2  # more queue instead of starving the server's threads

_cache: dict[tuple[object, ...], tuple[Problem, Solution]] = {}
_caps: weakref.WeakKeyDictionary[asyncio.AbstractEventLoop, asyncio.Semaphore] = weakref.WeakKeyDictionary()


def _cap() -> asyncio.Semaphore:
    """One cap per event loop (a semaphore belongs to the loop it first waited on)."""
    loop = asyncio.get_running_loop()
    if loop not in _caps:
        _caps[loop] = asyncio.Semaphore(MAX_PARALLEL_SOLVES)
    return _caps[loop]


def _key(
    world: World,
    store_id: str,
    now: int,
    pins: list[Pin] | None,
    forced: dict[tuple[str, str, str], str] | None,
    seconds: float,
    deterministic: bool | None,
    heads_up: int = 0,
) -> tuple[object, ...]:
    return (
        world.uid,
        world.version,
        store_id,
        now,  # the same shop at a later minute is a different problem (nothing may start in the past)
        repr(sorted((p.ro_id, p.bay_id, p.tech_id, p.start) for p in pins or [])),
        repr(sorted((forced or {}).items())),
        seconds,
        deterministic,
        heads_up,
    )


def _solve(problem: Problem, seconds: float, deterministic: bool | None, pinned: bool) -> Solution:
    solution = solve(problem, seconds, deterministic)
    if solution.status in ("infeasible", "timeout") and not pinned:
        solution = fallback(problem)
    return solution


def _remember(key: tuple[object, ...], result: tuple[Problem, Solution]) -> tuple[Problem, Solution]:
    if len(_cache) > 256:
        _cache.clear()
    _cache[key] = result
    return result


def replan(
    world: World,
    store_id: str,
    now: int,
    pins: list[Pin] | None = None,
    forced: dict[tuple[str, str, str], str] | None = None,
    seconds: float = SECONDS,
    deterministic: bool | None = None,
    heads_up: int = 0,
) -> tuple[Problem, Solution]:
    """Same shop state in, same plan out (a second click doesn't reshuffle anything)."""
    key = _key(world, store_id, now, pins, forced, seconds, deterministic, heads_up)
    if key in _cache:
        return _cache[key]
    problem = build_problem(world, store_id, now, pins, forced, heads_up)
    return _remember(key, (problem, _solve(problem, seconds, deterministic, bool(pins))))


async def replan_async(
    world: World,
    store_id: str,
    now: int,
    pins: list[Pin] | None = None,
    forced: dict[tuple[str, str, str], str] | None = None,
    seconds: float = SECONDS,
    deterministic: bool | None = None,
    heads_up: int = 0,
) -> tuple[Problem, Solution]:
    """The live server's re-plan: the shop is read on the event loop (so the clock and people's
    clicks can't change it mid-read), and only the solve runs in a worker thread, a couple at a time."""
    key = _key(world, store_id, now, pins, forced, seconds, deterministic, heads_up)
    if key in _cache:
        return _cache[key]
    problem = build_problem(world, store_id, now, pins, forced, heads_up)
    async with _cap():
        solution = await asyncio.to_thread(_solve, problem, seconds, deterministic, bool(pins))
    return _remember(key, (problem, solution))


async def solve_async(problem: Problem, seconds: float = SECONDS) -> Solution:
    """A one-off solve of a problem built by the caller (what-if), under the same cap."""
    async with _cap():
        return await asyncio.to_thread(solve, problem, seconds)
