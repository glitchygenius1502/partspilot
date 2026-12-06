from __future__ import annotations

import os

from fastapi import APIRouter, Request

from app import __version__
from app.config import get_settings
from app.domain import models as m
from app.domain.agent import AgentEvent, VoiceEvent
from app.domain.base import ApiModel
from app.domain.events import Event, EventIn
from app.domain.sourcing import SharePolicy
from app.domain.ws import WsClock, WsDelta, WsEvent, WsHello, WsPong, WsResync
from app.security import PERSONAS, Persona

router = APIRouter(prefix="/api", tags=["meta"])


class Health(ApiModel):
    status: str
    version: str
    llm_enabled: bool
    llm_models: list[str]
    live_model: str
    sandboxes_open: int = 0  # private demo days in use right now
    sandboxes_max: int = 0  # how many fit in this server's memory
    commit: str = ""  # the build that's running (Render sets RENDER_GIT_COMMIT)


@router.get("/health", response_model=Health)
async def health(request: Request) -> Health:
    s = get_settings()
    sessions = request.app.state.sessions
    return Health(
        sandboxes_open=len(sessions),
        sandboxes_max=sessions.capacity,
        commit=os.environ.get("RENDER_GIT_COMMIT", "")[:7],
        status="ok",
        version=__version__,
        llm_enabled=s.llm_enabled,
        llm_models=s.llm_models,
        live_model=s.live_model,
    )


@router.get("/personas", response_model=list[Persona])
async def personas() -> list[Persona]:
    return list(PERSONAS.values())


class SchemaBundle(ApiModel):
    """Not called at runtime; exists so every shared model is emitted into OpenAPI for TS codegen."""

    store: m.Store
    bay: m.Bay
    technician: m.Technician
    vehicle: m.Vehicle
    customer: m.Customer
    op_code: m.OpCode
    part: m.Part
    inventory_lot: m.InventoryLot
    reservation: m.Reservation
    inbound: m.Inbound
    vendor: m.Vendor
    repair_order: m.RepairOrder
    plan: m.Plan
    action: m.Action
    audit_entry: m.AuditEntry
    risk_level: m.RiskLevel
    autonomy_tier: m.AutonomyTier
    event: Event
    event_in: EventIn
    agent_event: AgentEvent
    voice_event: VoiceEvent
    ws_hello: WsHello
    ws_event: WsEvent
    ws_clock: WsClock
    ws_pong: WsPong
    ws_resync: WsResync
    ws_delta: WsDelta
    share_policy: SharePolicy


@router.get("/schema/models", response_model=SchemaBundle, include_in_schema=True)
async def schema_models() -> SchemaBundle:  # pragma: no cover - codegen anchor only
    raise NotImplementedError
