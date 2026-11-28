from __future__ import annotations

from fastapi import APIRouter, HTTPException, status
from pydantic import ValidationError

from app.api.deps import Ctx
from app.domain.events import Event, EventIn
from app.domain.models import Bay, Store, Technician
from app.sim.handlers import EventError

router = APIRouter(prefix="/api", tags=["world"])


def _store_or_404(ctx: Ctx, store_id: str) -> Store:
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


@router.post("/events", response_model=Event, status_code=status.HTTP_202_ACCEPTED)
async def ingest_event(body: EventIn, ctx: Ctx) -> Event:
    """ARC-shaped event ingestion. The simulator publishes through this same path."""
    _store_or_404(ctx, body.store_id)
    world = ctx.session.world
    event = Event(
        type=body.type,
        store_id=body.store_id,
        t=body.t if body.t is not None else world.clock.t,
        payload=body.payload,
        source=body.source,
    )
    try:
        return ctx.session.arc.ingest(event)
    except (EventError, ValidationError) as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"event rejected: {exc}") from exc
