"""Messages pushed to the browser over the session WebSocket."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from app.domain.base import ApiModel
from app.domain.events import Event
from app.domain.governance import CustomerMessage, Notification, ShelfCheck, StorePolicy
from app.domain.insight import RiskItem
from app.domain.models import Action, Inbound, Minute, RepairOrder, Role
from app.domain.sourcing import TransferRequest


class WsHello(ApiModel):
    kind: Literal["hello"] = "hello"
    session_id: str
    persona: str
    role: Role
    store_id: str
    clock: Minute


class WsEvent(ApiModel):
    kind: Literal["event"] = "event"
    event: Event


class WsClock(ApiModel):
    kind: Literal["clock"] = "clock"
    clock: Minute
    running: bool
    speed: float
    paused_for: str | None = None
    disruptions: bool = False


class WsPong(ApiModel):
    kind: Literal["pong"] = "pong"


class WsDelta(ApiModel):
    """Everything that changed because of one event: merge into the client's cached board."""

    kind: Literal["delta"] = "delta"
    clock: Minute
    store_ids: list[str]
    repair_orders: list[RepairOrder]
    risks: list[RiskItem]
    removed_risks: list[str]
    transfers: list[TransferRequest]
    inbound: list[Inbound]
    actions: list[Action] = Field(default_factory=list)
    messages: list[CustomerMessage] = Field(default_factory=list)
    shelf_checks: list[ShelfCheck] = Field(default_factory=list)
    notifications: list[Notification] = Field(default_factory=list)
    policies: list[StorePolicy] = Field(default_factory=list)
    audit_seq: int = 0


class WsResync(ApiModel):
    """The client fell behind; it should re-fetch state over REST."""

    kind: Literal["resync"] = "resync"


WsMessage = Annotated[WsHello | WsEvent | WsDelta | WsClock | WsPong | WsResync, Field(discriminator="kind")]
