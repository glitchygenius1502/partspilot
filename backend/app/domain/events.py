"""ARC-shaped event envelope. The simulator and a real ARC integration feed the same ingestion path."""

from __future__ import annotations

from enum import StrEnum
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field

from app.domain.base import ApiModel
from app.domain.models import Minute


class EventType(StrEnum):
    APPOINTMENT_BOOKED = "APPOINTMENT_BOOKED"
    VEHICLE_ARRIVED = "VEHICLE_ARRIVED"
    RO_OPENED = "RO_OPENED"
    RO_LINE_ADDED = "RO_LINE_ADDED"
    PART_PICKED = "PART_PICKED"
    PICK_SHORT = "PICK_SHORT"
    PART_RECEIVED = "PART_RECEIVED"
    VENDOR_ETA_CHANGED = "VENDOR_ETA_CHANGED"
    TECH_UNAVAILABLE = "TECH_UNAVAILABLE"
    WALK_IN = "WALK_IN"
    NO_SHOW = "NO_SHOW"
    JOB_STARTED = "JOB_STARTED"
    JOB_COMPLETED = "JOB_COMPLETED"
    CUSTOMER_REPLIED = "CUSTOMER_REPLIED"
    AUTHORIZATION_RECORDED = "AUTHORIZATION_RECORDED"  # the customer answered by phone or in person
    TRANSFER_DISPATCHED = "TRANSFER_DISPATCHED"
    TRANSFER_ARRIVED = "TRANSFER_ARRIVED"
    BACKORDER_NOTICE = "BACKORDER_NOTICE"
    LOT_UPDATE = "LOT_UPDATE"  # a car on the lot walk: seen, moved, needs work
    # PartsPilot actions written back to ARC (same pipeline, so they're logged and broadcast).
    TRANSFER_REQUESTED = "TRANSFER_REQUESTED"
    TRANSFER_DECIDED = "TRANSFER_DECIDED"
    PURCHASE_ORDER_PLACED = "PURCHASE_ORDER_PLACED"
    SUPERSEDED_RESERVED = "SUPERSEDED_RESERVED"
    PLAN_APPLIED = "PLAN_APPLIED"
    ACTION_DECIDED = "ACTION_DECIDED"
    ACTION_UNDONE = "ACTION_UNDONE"
    CUSTOMER_MESSAGE_SENT = "CUSTOMER_MESSAGE_SENT"
    COUNT_REQUESTED = "COUNT_REQUESTED"
    COUNT_VERIFIED = "COUNT_VERIFIED"
    POLICY_UPDATED = "POLICY_UPDATED"


EventSource = Literal["arc", "sim", "user", "agent"]


class Event(ApiModel):
    model_config = ConfigDict(extra="forbid", json_schema_serialization_defaults_required=True)

    id: str = Field(default_factory=lambda: f"evt_{uuid4().hex[:12]}")
    type: EventType
    store_id: str
    t: Minute
    payload: dict[str, object] = Field(default_factory=dict)
    source: EventSource = "arc"


class EventIn(BaseModel):
    """Ingestion body. `t` defaults to the world's current clock when omitted."""

    model_config = ConfigDict(extra="forbid")

    type: EventType
    store_id: str
    t: Minute | None = None
    payload: dict[str, object] = Field(default_factory=dict)
    source: EventSource = "arc"
