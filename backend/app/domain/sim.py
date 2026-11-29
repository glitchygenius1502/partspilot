"""Simulation bookkeeping: what actually happened on the shop floor, for honest KPIs."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from app.domain.base import ApiModel
from app.domain.models import Minute, Model


class WorkSegment(Model):
    """A technician actually working on a job (open while `end` is None)."""

    tech_id: str
    ro_id: str
    bay_id: str | None = None
    start: Minute
    end: Minute | None = None


Checkpoint = Literal["booking", "write_up", "monitor", "stall"]


class ShortageEpisode(Model):
    """One part one job needed that wasn't there: when it was seen, how it was sourced, when it came."""

    id: str
    store_id: str
    ro_id: str
    ro_number: str
    line_id: str
    part_no: str
    detected_at: Minute
    checkpoint: Checkpoint
    job_start: Minute | None = None  # when the job was due to start at the moment it was found
    sourced_at: Minute | None = None
    source_kind: str | None = None  # sister_store, network_store, vendor, oem, superseded
    method: str | None = None
    freight: float = 0.0
    arrived_at: Minute | None = None


class ClockState(ApiModel):
    t: Minute
    running: bool
    speed: float
    paused_for: str | None = None  # why PartsPilot paused the clock (e.g. a plan under review)
    disruptions: bool = False  # random disruptions play while the clock runs
    day_over: bool = False


class Kpis(ApiModel):
    """The numbers for one store's day (definitions in docs/IMPLEMENTATION_PLAN.md §5.6)."""

    window_start: Minute
    window_end: Minute
    idle_tech_hours: float  # on shift, not on lunch, no job in progress
    flagged_hours: float  # flat-rate hours on finished work
    labor_gross_profit: float
    promises_due: int
    promises_kept: int
    promise_kept_rate: float
    stalls: int
    stall_minutes: int  # committed jobs (started, or due to start) sitting waiting for parts
    shortages: int
    caught_early: int  # found at booking, write-up or while watching, before the bay was committed
    caught_early_rate: float
    median_time_to_source: float | None
    expedite_freight: float
    unplanned_pushes: int  # jobs that slid because a tech or lift wasn't free
    replanned_moves: int
    customer_moves: int = (
        0  # of those, ones a customer feels: "not today", a wait 15+ min longer, or past the promise
    )
    fill_by_source: dict[str, int] = Field(default_factory=dict)
    jobs_done: int = 0
