"""What PartsPilot concludes about the shop: parts checks, risk items, and the payloads that carry them."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import Field

from app.domain.governance import CustomerMessage, ShelfCheck
from app.domain.models import (
    Action,
    Bay,
    Customer,
    Inbound,
    InventoryLot,
    Minute,
    Model,
    Part,
    RepairOrder,
    RiskLevel,
    Store,
    Technician,
    Vehicle,
)
from app.domain.sourcing import PurchaseOrder, TransferRequest


class Checkpoint(StrEnum):
    BOOKING = "booking"
    WRITE_UP = "write_up"
    MONITOR = "monitor"
    STALL = "stall"


Coverage = Literal["issued", "reserved", "inbound", "available", "short"]


class PartCheck(Model):
    """One required part on one RO line, evaluated against stock at the time it's needed."""

    line_id: str
    op_code: str
    part_no: str
    part_class: str
    description: str
    qty: int
    need_by: Minute
    coverage: Coverage
    reserved_qty: int = 0
    on_hand: int = 0
    atp_at_need: int = 0
    bin: str | None = None
    stock_confidence: float = 1.0
    p_not_ready: float = 0.0
    earliest_ready: Minute | None = None
    inbound_id: str | None = None
    inbound_source: str | None = None
    eta_p50: Minute | None = None
    eta_p80: Minute | None = None
    superseded_on_hand: int = 0
    unit_cost: float = 0.0


class RiskReason(Model):
    code: str
    text: str
    severity: RiskLevel
    part_no: str | None = None


class RiskItem(Model):
    ro_id: str
    ro_number: str
    store_id: str
    level: RiskLevel
    p_not_ready: float
    headline: str
    reasons: list[RiskReason]
    parts: list[PartCheck]
    checkpoint: Checkpoint
    detected_at: Minute
    evaluated_at: Minute
    need_by: Minute | None = None
    lead_minutes: int | None = None
    expected_delay_minutes: int = 0
    cost_of_delay: float = 0.0
    stalled: bool = False


class AddonGuess(Model):
    """Work that's likely to be found once the car is on the lift: the rule of thumb, or the rate
    learned from this store's history when there's enough of it (app.learning)."""

    op_code: str
    description: str
    probability: float
    part_class: str | None = None
    part_no: str | None = None
    on_hand: int = 0
    basis: str
    rule_key: str = ""
    rule_probability: float = 0.0  # what the rule of thumb says, for comparison
    learned_from: int = 0  # jobs the learned rate is based on (0 = rule of thumb only)


class ScriptStep(Model):
    id: str
    label: str
    detail: str
    at: Minute
    type: str
    done: bool = False


class Board(Model):
    store: Store
    bays: list[Bay]
    technicians: list[Technician]
    repair_orders: list[RepairOrder]
    risks: list[RiskItem]
    inbound: list[Inbound]
    clock: Minute


class PartDetail(Model):
    part: Part
    lot: InventoryLot | None = None


class RODetail(Model):
    ro: RepairOrder
    vehicle: Vehicle
    customer: Customer
    risk: RiskItem | None
    parts: list[PartCheck]
    addons: list[AddonGuess]
    timeline: list[TimelineEntry] = Field(default_factory=list)
    transfers: list[TransferRequest] = Field(default_factory=list)
    orders: list[PurchaseOrder] = Field(default_factory=list)
    actions: list[Action] = Field(default_factory=list)
    messages: list[CustomerMessage] = Field(default_factory=list)
    shelf_checks: list[ShelfCheck] = Field(default_factory=list)


class TimelineEntry(Model):
    t: Minute
    kind: str
    text: str
    actor: str = "system"


RODetail.model_rebuild()
