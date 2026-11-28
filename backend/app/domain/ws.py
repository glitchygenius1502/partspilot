"""Messages pushed to the browser over the session WebSocket."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import Field

from app.domain.base import ApiModel
from app.domain.events import Event
from app.domain.models import Minute, Role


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


class WsPong(ApiModel):
    kind: Literal["pong"] = "pong"


class WsResync(ApiModel):
    """The client fell behind; it should re-fetch state over REST."""

    kind: Literal["resync"] = "resync"


WsMessage = Annotated[WsHello | WsEvent | WsClock | WsPong | WsResync, Field(discriminator="kind")]
