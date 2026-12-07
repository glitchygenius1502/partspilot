"""Sourcing: ranked ways to get a part, transfers between stores, and orders to vendors."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import Field

from app.domain.models import Minute, Model, NetworkVisibility, PartType, SourceKind

Method = Literal["superseded", "shuttle", "hot_shot", "courier", "delivery_run", "emergency", "stock_order"]


class SourceOption(Model):
    id: str
    kind: SourceKind
    method: Method
    source_id: str
    source_name: str
    part_no: str
    part_type: PartType
    brand: str
    qty: int
    available_qty: int
    ready_p50: Minute
    ready_p80: Minute
    unit_cost: float
    freight: float
    landed_cost: float
    billable: float  # what the repair recovers for this part (customer price, warranty reimbursement, or 0)
    parts_gp: float  # billable - landed
    delay_minutes: int
    delay_cost: float
    friction: float  # customer consent or supplier approval overhead
    net_value: float  # parts_gp - delay_cost - friction: what this choice is worth to the shop
    confidence: float
    distance_km: float | None = None
    allowed: bool = True
    blocked_reason: str | None = None
    needs_consent: bool = False
    needs_supplier_approval: bool = False
    notes: list[str] = Field(default_factory=list)
    rank: int = 0


class SourcingResult(Model):
    ro_id: str
    ro_number: str
    line_id: str
    part_no: str
    part_class: str
    description: str
    qty: int
    need_by: Minute
    options: list[SourceOption]
    recommended_id: str | None
    summary: str
    generated_at: Minute
    in_flight: str | None = None  # a transfer or order already covering this line, if any


class TransferStatus(StrEnum):
    REQUESTED = "requested"
    PENDING_APPROVAL = "pending_approval"
    APPROVED = "approved"
    DISPATCHED = "dispatched"
    ARRIVED = "arrived"
    DECLINED = "declined"
    CANCELLED = "cancelled"


class AgentMessage(Model):
    t: Minute
    store_id: str
    actor: Literal["agent", "human", "system"]
    author: str
    kind: Literal[
        "request", "counter", "accept", "decline", "policy", "approve", "dispatch", "arrive", "note"
    ]
    text: str


class TransferRequest(Model):
    id: str
    from_store: str  # supplier
    to_store: str  # requester
    part_no: str
    description: str
    qty_requested: int
    qty: int
    ro_id: str
    ro_number: str
    line_id: str
    method: Literal["shuttle", "hot_shot", "courier"]
    status: TransferStatus
    unit_cost: float
    freight: float
    dispatch_at: Minute
    ready_p50: Minute
    ready_p80: Minute
    created_at: Minute
    requires_approval: bool = False
    decided_by: str | None = None
    decided_at: Minute | None = None
    inbound_id: str | None = None
    supplier_reservation_id: str | None = None
    messages: list[AgentMessage] = Field(default_factory=list)


class PurchaseOrder(Model):
    id: str
    vendor_id: str
    vendor_name: str
    store_id: str
    part_no: str
    description: str
    qty: int
    method: Literal["delivery_run", "emergency", "stock_order"]
    unit_cost: float
    freight: float
    ro_id: str | None
    line_id: str | None
    inbound_id: str
    created_at: Minute
    substituted_for: str | None = None


class SharePolicy(Model):
    """How a store shares stock with others (part of each store's PartsPilot policy)."""

    store_id: str
    share_with: NetworkVisibility
    auto_approve_limit: float  # transfers worth at most this go out without a human
    keep_safety_stock: bool = True
    shuttle_times: list[Minute] = Field(default_factory=lambda: [570, 750, 930])
    hot_shot_fee: float = 300.0  # ₹ to send a two-wheeler runner, plus the distance there and back
    approver_name: str = "Parts manager"


class NetworkAvailability(Model):
    store_id: str
    store_name: str
    group_id: str
    distance_km: float
    part_no: str
    on_hand: int
    shareable: int
    visible: bool
