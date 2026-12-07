"""The dealer lot (use case 3): new and used inventory on the ground, and what the lot walk finds.

A lot walk is how a dealership keeps its inventory honest: someone walks the rows, confirms each car
is where the system says, and notes what it needs before it can be sold. PartsPilot turns those
findings into reconditioning work (a flex RO) that its parts check and the dispatcher pick up.
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import Field

from app.domain.base import ApiModel
from app.domain.models import Minute, Model

Zone = Literal["A", "B", "S"]  # New, Used, Service lot
ZONES: dict[str, tuple[str, int, int]] = {  # zone -> (name, rows, spots per row)
    "A": ("New", 3, 8),
    "B": ("Used", 4, 9),
    "S": ("Service", 2, 10),
}
HOLDING_COST_PER_DAY = (
    400.0  # ₹ a day a used car costs while it isn't for sale: interest on a ₹8–10 lakh car plus depreciation
)
NOT_SEEN_DAYS = 7


class LotStatus(StrEnum):
    FRONT_LINE = "front_line"  # for sale
    NEEDS_RECON = "needs_recon"
    HOLD = "hold"  # title, damage review, manager hold
    SOLD = "sold"  # waiting for delivery prep


LotStage = Literal[
    "front_line", "needs_recon", "recon_queued", "in_recon", "waiting_parts", "hold", "sold", "service"
]


class LotNote(Model):
    t: Minute
    by: str
    text: str


class LotUnit(Model):
    stock_no: str  # U#### used, N#### new
    vin: str
    year: int
    make: str
    model: str
    trim: str = ""
    color: str
    kind: Literal["new", "used"]
    platform_id: str
    mileage: int
    zone: Zone
    row: int
    spot: int
    status: LotStatus
    days_on_lot: int
    seen_days_ago: int  # 0 = seen today
    seen_by: str = ""
    notes: list[LotNote] = Field(default_factory=list)
    cosmetic: list[str] = Field(default_factory=list)  # dents, chips: noted, sent to the body shop
    recon_ro_id: str | None = None
    before_hold: LotStatus | None = None  # what it goes back to when the hold is lifted

    @property
    def label(self) -> str:
        return f"{self.year} {self.model} {self.trim}".strip()

    @property
    def place(self) -> str:
        return f"{self.zone}{self.row}-{self.spot:02d}"


class LotCar(ApiModel):
    """A unit as the screens show it: where it is, what stage it's in, and its recon job."""

    stock_no: str
    vin: str
    label: str
    color: str
    kind: Literal["new", "used", "service"]
    zone: Zone
    row: int
    spot: int
    place: str
    stage: LotStage
    days_on_lot: int
    seen_days_ago: int
    mileage: int
    recon_ro_id: str | None = None
    recon_ro_number: str | None = None
    recon_ready: Minute | None = None  # when its recon job is planned to finish today
    recon_note: str = ""  # e.g. "Waiting on a cabin filter (Northgate, 10:40 AM)"
    cosmetic: list[str] = Field(default_factory=list)
    last_note: str = ""


class LotSummary(ApiModel):
    total: int
    by_stage: dict[str, int]
    not_seen: list[LotCar]  # not confirmed on a walk for NOT_SEEN_DAYS or more
    recon_days: float  # average days on lot for units still in recon (used cars)
    holding_cost_per_day: float  # what the recon queue costs every day it waits


class LotView(ApiModel):
    store_id: str
    zones: dict[str, tuple[str, int, int]]
    cars: list[LotCar]
    summary: LotSummary
    recent: list[LotNote]


class LotUpdateIn(ApiModel):
    """One car on the walk: it's here (seen), maybe moved, and maybe needs work."""

    stock_no: str = Field(min_length=5, max_length=8)
    zone: Zone | None = None
    row: int | None = Field(None, ge=1, le=9)
    spot: int | None = Field(None, ge=1, le=20)
    findings: str = Field("", max_length=280)  # in the associate's words
    ops: list[str] = Field(default_factory=list, max_length=6)  # op codes, if already known
    hold: bool | None = None


class LotUpdateOut(ApiModel):
    car: LotCar
    summary: str  # what happened, in one sentence
    ro_id: str | None = None
    ro_number: str | None = None
    added: list[str] = Field(default_factory=list)  # work added to the recon RO
    parts: list[str] = Field(default_factory=list)  # part status lines, e.g. "Cabin filter: on the shelf"
