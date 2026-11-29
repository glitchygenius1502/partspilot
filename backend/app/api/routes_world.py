from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from pydantic import ValidationError

from app.api.deps import Ctx, SessionContext
from app.domain.events import Event, EventIn, EventType
from app.domain.models import Bay, Role, Store, Technician
from app.sim.handlers import EventError

router = APIRouter(prefix="/api", tags=["world"])


def _store_or_404(ctx: SessionContext, store_id: str) -> Store:
    store = ctx.session.world.stores.get(store_id)
    if store is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"unknown store '{store_id}'")
    return store


@router.get("/stores", response_model=list[Store])
async def list_stores(ctx: Ctx) -> list[Store]:
    return ctx.session.arc.list_stores()


@router.get("/stores/{store_id}/bays", response_model=list[Bay])
async def list_bays(store_id: str, ctx: Ctx) -> list[Bay]:
    _store_or_404(ctx, store_id)
    return ctx.session.arc.list_bays(store_id)


@router.get("/stores/{store_id}/technicians", response_model=list[Technician])
async def list_technicians(store_id: str, ctx: Ctx) -> list[Technician]:
    _store_or_404(ctx, store_id)
    return ctx.session.arc.list_technicians(store_id)


# What happens on the shop floor (as Tekion ARC would report it). Decisions — approvals, undo,
# policy, customer replies, counts, transfer answers, plans — have their own routes with role checks.
BOOKINGS = {EventType.APPOINTMENT_BOOKED, EventType.WALK_IN}
BOOKERS = {Role.SERVICE_MANAGER, Role.ADVISOR}  # the same seats as walk-in intake
SHOP_EVENTS = {
    EventType.APPOINTMENT_BOOKED,
    EventType.WALK_IN,
    EventType.RO_OPENED,
    EventType.RO_LINE_ADDED,
    EventType.JOB_STARTED,
    EventType.JOB_COMPLETED,
    EventType.NO_SHOW,
    EventType.PART_RECEIVED,
    EventType.VENDOR_ETA_CHANGED,
    EventType.PICK_SHORT,
    EventType.TECH_UNAVAILABLE,
}
STAFF = {Role.SERVICE_MANAGER, Role.ADVISOR, Role.PARTS_MANAGER, Role.TECHNICIAN}


@router.post("/events", response_model=Event, status_code=status.HTTP_202_ACCEPTED)
async def ingest_event(body: EventIn, ctx: Ctx) -> Event:
    """ARC-shaped shop-floor events. The simulator publishes through this same path."""
    return report(ctx, body)


def report(ctx: SessionContext, body: EventIn, by: str | None = None) -> Event:
    """A shop-floor event from this person (a spoken confirm labels `by`, e.g. "(by voice)")."""
    _store_or_404(ctx, body.store_id)
    if ctx.persona.role not in STAFF or ctx.persona.store_id != body.store_id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, f"{ctx.persona.title} can't report events for {body.store_id}"
        )
    if body.type not in SHOP_EVENTS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{body.type.value} has its own endpoint")
    if body.type in BOOKINGS and ctx.persona.role not in BOOKERS:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"{ctx.persona.title} can't book visits")
    world = ctx.session.world
    payload = {**body.payload, "by": by or ctx.persona.name}  # who reported it: the session, not the body
    event = Event(
        type=body.type,
        store_id=body.store_id,
        t=body.t if body.t is not None else world.clock.t,
        payload=payload,
        source="user" if body.source == "agent" else body.source,
    )
    try:
        return ctx.session.arc.ingest(event)
    except (EventError, ValidationError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"event rejected: {exc}") from exc
