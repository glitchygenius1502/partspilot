"""Impact: this session's day with and without PartsPilot, and the Monte Carlo report."""

from __future__ import annotations

import asyncio
import json
from typing import Any

from fastapi import APIRouter, HTTPException, status

from app.api.deps import Ctx
from app.data.generator import build_world
from app.domain.base import ApiModel
from app.domain.events import EventType
from app.domain.models import Minute, Role
from app.domain.sim import Kpis
from app.engine.kpi import compute
from app.sim.disruptions import Trigger
from app.sim.headless import Copilot, People, Reactive, run_day
from app.sim.montecarlo import REPORT

router = APIRouter(prefix="/api/impact", tags=["impact"])

# What the floor did today (not decisions): these replay identically under either way of working.
REPLAYED = {
    EventType.APPOINTMENT_BOOKED,
    EventType.WALK_IN,
    EventType.RO_LINE_ADDED,
    EventType.NO_SHOW,
    EventType.VENDOR_ETA_CHANGED,
    EventType.PICK_SHORT,
    EventType.TECH_UNAVAILABLE,
}


class Sample(ApiModel):
    t: Minute
    flagged_hours: float
    idle_tech_hours: float
    waiting_on_parts: int
    promises_due: int
    promises_kept: int


class DayRun(ApiModel):
    kpis: Kpis
    hourly: list[Sample]


class TodayOut(ApiModel):
    store_id: str
    clock: Minute
    events_replayed: int
    scripted_ahead: int
    reactive: DayRun
    partspilot: DayRun
    live: Kpis  # what actually happened in this session so far


_cache: dict[tuple[str, int], TodayOut] = {}


def _today(
    session_id: str, scenario: str, seed: int, triggers: list[dict[str, Any]]
) -> tuple[DayRun, DayRun]:
    runs = []
    for policy in (Reactive(People(seed)), Copilot(People(seed))):  # deterministic: same day, same numbers
        world = build_world(scenario, seed)
        hourly: list[dict[str, float]] = []
        kpis = run_day(world, policy, [Trigger(**t) for t in triggers], samples=hourly)
        runs.append(DayRun(kpis=kpis, hourly=[Sample.model_validate(h) for h in hourly]))
    return runs[0], runs[1]


@router.post("/today", response_model=TodayOut)
async def today(ctx: Ctx) -> TodayOut:
    """Replay this session's day (what has happened plus the moments still scripted) both ways."""
    if ctx.persona.role == Role.CUSTOMER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "impact numbers are for store staff")
    w = ctx.session.world
    happened = [e for e in w.events if e.type in REPLAYED and e.store_id == w.main_store_id]
    ahead = [s for s in w.script if not s.done]
    key = (ctx.session.id, len(happened) * 1000 + len(ahead))
    if key in _cache:
        cached = _cache[key]
        return cached.model_copy(update={"clock": w.clock.t, "live": compute(w, w.main_store_id)})
    triggers = [{"kind": e.type.value, "at": e.t, "payload": dict(e.payload)} for e in happened]
    triggers += [{"kind": s.type, "at": s.at, "payload": dict(w.script_payloads[s.id])} for s in ahead]
    reactive, partspilot = await asyncio.to_thread(_today, ctx.session.id, w.scenario, w.seed, triggers)
    out = TodayOut(
        store_id=w.main_store_id,
        clock=w.clock.t,
        events_replayed=len(happened),
        scripted_ahead=len(ahead),
        reactive=reactive,
        partspilot=partspilot,
        live=compute(w, w.main_store_id),
    )
    if len(_cache) > 64:
        _cache.clear()
    _cache[key] = out
    return out


@router.get("/report")
async def report(ctx: Ctx) -> dict[str, Any]:
    """The Monte Carlo report (`python -m app.sim.montecarlo`), with per-day rows trimmed."""
    if ctx.persona.role == Role.CUSTOMER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "impact numbers are for store staff")
    if not REPORT.exists():
        raise HTTPException(status.HTTP_404_NOT_FOUND, "no Monte Carlo report yet; run app.sim.montecarlo")
    data: dict[str, Any] = json.loads(REPORT.read_text())
    days = data.get("per_day", [])
    data["per_day"] = [
        {
            "seed": d["seed"],
            **{
                f"{p}_{m}": d[p][m]
                for p in ("reactive", "partspilot")
                for m in ("labor_gross_profit", "idle_tech_hours", "promise_kept_rate", "stalls")
            },
        }
        for d in days
    ]
    return data
