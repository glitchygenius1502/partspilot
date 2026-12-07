"""KPIs for one store's day, computed from what actually happened (definitions: plan §5.6)."""

from __future__ import annotations

import statistics

from app.domain.models import Minute, ROStatus
from app.domain.sim import Kpis
from app.sim.world import World

LABOR_GP_RATE = 0.60  # labour gross profit share at an Indian authorised workshop (assumption)
EARLY = {"booking", "write_up", "monitor"}


def _overlap(a0: Minute, a1: Minute, b0: Minute, b1: Minute) -> int:
    return max(0, min(a1, b1) - max(a0, b0))


def idle_tech_minutes(world: World, store_id: str, start: Minute, end: Minute) -> int:
    """On shift, not on a break, and no job in progress: the capacity a shortage actually wastes."""
    idle = 0
    for tech in world.technicians_for(store_id):
        if not tech.available:
            continue  # out today: not idle capacity, just absent
        s0, s1 = max(start, tech.shift.start), min(end, tech.shift.end)
        if s1 <= s0:
            continue
        on_shift = s1 - s0 - sum(_overlap(b.start, b.end, s0, s1) for b in tech.shift.breaks)
        worked = sum(
            _overlap(seg.start, seg.end if seg.end is not None else end, s0, s1)
            for seg in world.work_log
            if seg.tech_id == tech.id
        )
        idle += max(0, on_shift - worked)
    return idle


def compute(world: World, store_id: str, end: Minute | None = None) -> Kpis:
    store = world.stores[store_id]
    start = store.open_time
    end = min(end if end is not None else world.clock.t, store.close_time)
    ros = world.ros_for(store_id)
    done = [r for r in ros if r.status == ROStatus.DONE and (r.completed_at or 0) <= end]
    flagged = round(sum(ln.flat_rate_hours for r in done for ln in r.lines), 2)
    due = [
        r
        for r in ros
        if not r.is_flex and r.status not in (ROStatus.NO_SHOW, ROStatus.CANCELLED) and r.promise_time <= end
    ]
    kept = [r for r in due if r.status == ROStatus.DONE and (r.completed_at or 10_000) <= r.promise_time]
    episodes = [e for e in world.shortages if e.store_id == store_id and e.detected_at <= end]
    early = [
        e for e in episodes if e.checkpoint in EARLY and (e.job_start is None or e.detected_at < e.job_start)
    ]
    to_source = [e.sourced_at - e.detected_at for e in episodes if e.sourced_at is not None]
    freight = sum(
        x.freight for x in world.transfers.values() if x.to_store == store_id and x.status != "cancelled"
    )
    freight += sum(
        po.freight
        for po in world.purchase_orders.values()
        if po.store_id == store_id
        and (inb := world.inbound.get(po.inbound_id)) is not None
        and inb.status != "cancelled"
    )
    stuck_now = sum(max(0, end - (r.stalled_at or end)) for r in ros if r.status == ROStatus.WAITING_ON_PARTS)
    fill: dict[str, int] = {}
    for e in episodes:
        key = e.source_kind or "not sourced"
        fill[key] = fill.get(key, 0) + 1
    metric = world.metrics.get
    return Kpis(
        window_start=start,
        window_end=end,
        idle_tech_hours=round(idle_tech_minutes(world, store_id, start, end) / 60, 2),
        flagged_hours=flagged,
        labor_gross_profit=round(flagged * store.labor_rate * LABOR_GP_RATE, 2),
        promises_due=len(due),
        promises_kept=len(kept),
        promise_kept_rate=round(len(kept) / len(due), 4) if due else 1.0,
        stalls=metric(f"stalls:{store_id}", 0),
        stall_minutes=metric(f"stall_minutes:{store_id}", 0) + stuck_now,
        shortages=len(episodes),
        caught_early=len(early),
        caught_early_rate=round(len(early) / len(episodes), 4) if episodes else 1.0,
        median_time_to_source=float(statistics.median(to_source)) if to_source else None,
        expedite_freight=round(freight, 2),
        unplanned_pushes=metric(f"unplanned_pushes:{store_id}", 0),
        replanned_moves=metric(f"replanned_moves:{store_id}", 0),
        customer_moves=metric(f"customer_moves:{store_id}", 0),
        fill_by_source=fill,
        jobs_done=len(done),
    )
