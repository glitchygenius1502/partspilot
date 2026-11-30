"""The dispatcher's longer try: a plan only a person could approve gets one more, longer solve
before it becomes a card (on a slow machine the first budget can stop short of one it could
make on its own), unless the clock would run past the heads-up while it waits."""

from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest

import app.agent.dispatcher as dispatcher_mod
from app.agent.dispatcher import LONGER, SOLVE_S
from app.engine.dispatch import job_moves
from app.engine.optimizer.run import replan_async
from tests.test_v3_dispatch import disrupt, seat


def _record(monkeypatch: pytest.MonkeyPatch, budgets: list[float], shop_moves: bool = False) -> None:
    """Solve for real, but report every solve as stopped on the clock (not proven optimal)."""

    async def solve(*args: Any, **kwargs: Any) -> Any:
        budgets.append(kwargs["seconds"])
        problem, solution = await replan_async(*args, **kwargs)
        if shop_moves and len(budgets) == 2:
            args[0].version += 1  # something happened in the shop while it solved
        return problem, replace(solution, status="feasible")

    monkeypatch.setattr(dispatcher_mod, "replan_async", solve)


@pytest.mark.anyio
async def test_a_plan_over_the_dispatchers_limits_gets_a_longer_try(monkeypatch: pytest.MonkeyPatch) -> None:
    sctx, _ = seat("sm-downtown")
    s, w = sctx.session, sctx.session.world
    w.policies["downtown"].dispatch.max_moves = 0  # any customer job it moves needs a person
    budgets: list[float] = []
    _record(monkeypatch, budgets)
    disrupt(s, "no_show")
    look = await s.dispatcher.look("downtown")
    assert budgets == [SOLVE_S, SOLVE_S * LONGER]
    assert look.outcome == "drafted" and look.action_id
    card = w.actions[look.action_id]
    kept = w.plans[str(card.executes["payload"]["plan_id"])]  # type: ignore[index]
    assert job_moves(w, kept)  # it really was over the limit, so this was a person's call
    ours = [p for p in w.plans.values() if p.store_id == "downtown" and p.created_at == kept.created_at]
    assert len(ours) == 2 and sum(p.status != "discarded" for p in ours) == 1  # one offered, one dropped
    dropped = next(p for p in ours if p is not kept)
    assert len(job_moves(w, kept)) <= len(job_moves(w, dropped))  # the one that asks less of people


@pytest.mark.anyio
async def test_a_customers_choice_is_answered_without_the_longer_try(monkeypatch: pytest.MonkeyPatch) -> None:
    sctx, _ = seat("sm-downtown")
    s, w = sctx.session, sctx.session.world
    w.policies["downtown"].dispatch.max_moves = 0
    budgets: list[float] = []
    _record(monkeypatch, budgets)
    disrupt(s, "no_show")
    look = await s.dispatcher.look("downtown", reason="Elena chose to wait.")
    assert budgets == [SOLVE_S] and look.outcome == "drafted"


@pytest.mark.anyio
async def test_if_the_shop_moves_during_the_longer_try_neither_plan_is_offered(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    sctx, _ = seat("sm-downtown")
    s, w = sctx.session, sctx.session.world
    w.policies["downtown"].dispatch.max_moves = 0
    budgets: list[float] = []
    _record(monkeypatch, budgets, shop_moves=True)
    disrupt(s, "no_show")
    before = set(w.plans)
    look = await s.dispatcher.look("downtown")
    assert look.outcome == "stale" and len(budgets) == 2
    assert all(w.plans[k].status == "discarded" for k in set(w.plans) - before)
    assert "downtown" in s.dispatcher._again  # it looks again in a moment


@pytest.mark.anyio
async def test_a_plan_inside_the_limits_is_made_without_waiting(monkeypatch: pytest.MonkeyPatch) -> None:
    sctx, _ = seat("sm-downtown")
    s = sctx.session
    budgets: list[float] = []
    _record(monkeypatch, budgets)
    disrupt(s, "no_show")
    look = await s.dispatcher.look("downtown")
    assert look.outcome == "applied" and budgets == [SOLVE_S]


@pytest.mark.anyio
async def test_with_the_clock_running_fast_it_asks_rather_than_waits(monkeypatch: pytest.MonkeyPatch) -> None:
    sctx, _ = seat("sm-downtown")
    s, w = sctx.session, sctx.session.world
    w.policies["downtown"].dispatch.max_moves = 0
    budgets: list[float] = []
    _record(monkeypatch, budgets)
    disrupt(s, "no_show")
    w.clock.running, w.clock.speed = True, 30.0  # the slowest speed: 8 s of solving is 4 shop minutes
    look = await s.dispatcher.look("downtown")
    assert budgets == [SOLVE_S] and look.outcome == "drafted"


@pytest.mark.anyio
async def test_after_the_longer_try_the_plan_that_asks_less_wins() -> None:
    sctx, _ = seat("sm-downtown")
    s, w = sctx.session, sctx.session.world
    disrupt(s, "no_show")
    problem, solution = await replan_async(w, "downtown", w.clock.t, seconds=SOLVE_S, heads_up=10)
    first = dispatcher_mod.make_plan(w, problem, solution)
    moved = job_moves(w, first)
    assert moved
    fewer = first.model_copy(deep=True, update={"diff": [c for c in first.diff if c is not moved[0]]})
    nothing = first.model_copy(deep=True, update={"diff": []})
    d = s.dispatcher
    assert d._keep_smaller("downtown", first, fewer, None) is fewer and first.status == "discarded"
    first.status = "proposed"
    assert d._keep_smaller("downtown", first, nothing, None) is first and nothing.status == "discarded"
