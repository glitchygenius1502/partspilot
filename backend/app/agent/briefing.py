"""Briefings: the morning brief and the end-of-day summary, composed straight from the shop state.

Deterministic on purpose: every number comes from the engines, so a briefing can't hallucinate.
"""

from __future__ import annotations

from typing import Literal

from app.domain.agent import Briefing, BriefingItem
from app.domain.models import ActionStatus, RiskLevel, ROStatus
from app.engine.kpi import compute
from app.money import rupees
from app.sim.world import World
from app.time_fmt import clock

LABOR_GP = 0.60


def _risks(world: World, store_id: str) -> list[tuple[RiskLevel, str, str, str]]:
    order = {RiskLevel.RED: 0, RiskLevel.AMBER: 1, RiskLevel.GREEN: 2}
    rows = sorted(
        (r for r in world.risks.values() if r.store_id == store_id and r.level != RiskLevel.GREEN),
        key=lambda r: (order[r.level], -r.cost_of_delay),
    )
    return [(r.level, world.repair_orders[r.ro_id].number, r.headline, r.ro_id) for r in rows]


def build(world: World, store_id: str, kind: Literal["morning", "end_of_day"]) -> Briefing:
    store = world.stores[store_id]
    now = world.clock.t
    if kind == "end_of_day":
        return _end_of_day(world, store_id, now)
    risks = _risks(world, store_id)
    mine = [a for a in world.actions.values() if a.store_id == store_id]
    handled = [a for a in mine if a.status == ActionStatus.EXECUTED and a.type.value != "verify_pick"]
    waiting = [a for a in mine if a.status == ActionStatus.PENDING_APPROVAL]
    counts = [a for a in mine if a.type.value == "verify_pick" and a.status == ActionStatus.EXECUTED]
    ros = world.ros_for(store_id)
    booked = [r for r in ros if not r.is_flex and r.status not in (ROStatus.NO_SHOW, ROStatus.CANCELLED)]
    waiters = sum(1 for r in booked if r.waiter)
    backlog = [r for r in ros if r.is_flex and r.start is None]
    backlog_gp = round(
        sum(ln.flat_rate_hours for r in backlog for ln in r.lines) * store.labor_rate * LABOR_GP * 0.5
    )
    red = sum(1 for r in risks if r[0] == RiskLevel.RED)
    headline = (
        f"{len(risks)} job{'s' if len(risks) != 1 else ''} at risk"
        + (f", {red} critical" if red else "")
        + (f"; {len(handled)} already handled" if handled else "")
        + (f"; {len(waiting)} waiting for you" if waiting else "")
        + "."
        if risks or handled or waiting
        else "Every booked job has its parts covered."
    )
    items = [
        BriefingItem(tone="danger" if lvl == RiskLevel.RED else "warn", text=f"RO {num}: {text}", ro_id=ro_id)
        for lvl, num, text, ro_id in risks[:4]
    ]
    if waiting:
        items.append(
            BriefingItem(
                tone="info",
                text=f"{len(waiting)} action{'s' if len(waiting) != 1 else ''} "
                "drafted for your approval in the inbox.",
            )
        )
    if counts:
        items.append(
            BriefingItem(
                tone="info",
                text=f"{len(counts)} shelf count{'s' if len(counts) != 1 else ''} "
                "sent to the parts counter before the jobs that need them.",
            )
        )
    items.append(
        BriefingItem(
            tone="ok",
            text=f"{len(booked)} jobs booked, {waiters} customers waiting at the store; "
            f"{len(backlog)} backlog jobs (about {rupees(backlog_gp)}) can fill gaps.",
        )
    )
    return Briefing(
        kind="morning", at=now, title=f"Good morning, {store.short_name}", headline=headline, items=items
    )


def _end_of_day(world: World, store_id: str, now: int) -> Briefing:
    store = world.stores[store_id]
    k = compute(world, store_id, max(now, store.open_time))
    mine = [a for a in world.actions.values() if a.store_id == store_id]
    auto = sum(1 for a in mine if a.status == ActionStatus.EXECUTED and a.decided_by == "PartsPilot (auto)")
    approved = sum(
        1 for a in mine if a.status == ActionStatus.EXECUTED and a.decided_by != "PartsPilot (auto)"
    )
    still = [r for r in world.ros_for(store_id) if r.status == ROStatus.WAITING_ON_PARTS]
    headline = (
        f"{k.jobs_done} jobs done, {k.promises_kept} of {k.promises_due} promises kept, "
        f"{rupees(k.labor_gross_profit)} labour gross profit."
    )
    items = [
        BriefingItem(
            tone="ok",
            text=f"{k.flagged_hours:.1f} flagged hours; {k.idle_tech_hours:.1f} technician hours idle.",
        ),
        BriefingItem(
            tone="ok" if k.caught_early == k.shortages else "info",
            text=f"{k.shortages} shortage{'s' if k.shortages != 1 else ''} seen, "
            f"{k.caught_early} before the bay"
            + (
                f"; parts sourced in a median {k.median_time_to_source:.0f} min."
                if k.median_time_to_source is not None
                else "."
            ),
        ),
        BriefingItem(
            tone="info",
            text=f"{auto} actions ran on their own within your rules; {approved} approved by people.",
        ),
    ]
    if k.stalls:
        items.append(
            BriefingItem(
                tone="warn", text=f"{k.stalls} job{'s' if k.stalls != 1 else ''} stalled for parts today."
            )
        )
    for r in still[:3]:
        items.append(
            BriefingItem(tone="danger", text=f"RO {r.number} is still waiting on parts.", ro_id=r.id)
        )
    return Briefing(
        kind="end_of_day", at=now, title=f"{store.short_name} at {clock(now)}", headline=headline, items=items
    )
