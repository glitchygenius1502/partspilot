"""Walk-in and same-day intake quotes (see app.engine.intake)."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from app.domain.base import ApiModel
from app.domain.models import Minute


class QuotePart(ApiModel):
    part_no: str
    description: str
    qty: int
    status: Literal["on_shelf", "transfer", "order", "unavailable"]
    ready: Minute | None = None  # when it can be at the bench (now for on-shelf)
    source: str = ""


class QuoteLine(ApiModel):
    op_code: str
    description: str
    hours: float
    parts: list[QuotePart] = Field(default_factory=list)


class QuoteOption(ApiModel):
    id: Literal["soonest", "least"]
    label: str
    start: Minute
    end: Minute
    promise: Minute
    tech_id: str
    tech_name: str
    bay_id: str
    bay_name: str
    bumps: list[str] = Field(default_factory=list)  # backlog jobs that yield (RO numbers)
    note: str = ""


class QuoteIn(ApiModel):
    model: str = Field(min_length=2, max_length=40)
    year: int = Field(ge=2010, le=2027)
    concern: str = Field("", max_length=280)
    ops: list[str] = Field(default_factory=list, max_length=6)
    waiter: bool = True
    arrive: Minute | None = None  # default: now (a walk-in)


class Quote(ApiModel):
    id: str
    store_id: str
    created_at: Minute
    version: int
    request: QuoteIn
    platform_id: str
    vehicle_label: str
    matched: str  # how the concern was read, in words
    lines: list[QuoteLine]
    parts_ready: Minute
    options: list[QuoteOption]
    warnings: list[str] = Field(default_factory=list)
