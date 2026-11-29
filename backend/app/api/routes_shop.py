"""Shop views: the Control Tower board, risks, repair-order detail, catalog, and the demo script."""

from __future__ import annotations

from fastapi import APIRouter, HTTPException, status

from app.api.deps import Ctx
from app.domain.events import Event, EventType
from app.domain.insight import Board, Checkpoint, RiskItem, RODetail, ScriptStep
from app.domain.models import OpCode, RiskLevel, Role, Store
from app.engine.addons import likely_addons
from app.engine.detector import evaluate_ro
from app.sim.handlers import EventError

router = APIRouter(prefix="/api", tags=["shop"])

_LEVEL_ORDER = {RiskLevel.RED: 0, RiskLevel.AMBER: 1, RiskLevel.GREEN: 2}


def _store(ctx: Ctx, store_id: str) -> Store:
    if ctx.persona.role == Role.CUSTOMER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "customers see their own repair order only")
    store = ctx.session.world.stores.get(store_id)
    if store is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"unknown store '{store_id}'")
    return store


def _flagged(ctx: Ctx, store_id: str) -> list[RiskItem]:
    items = [
        r for r in ctx.session.world.risks.values() if r.store_id == store_id and r.level != RiskLevel.GREEN
    ]
    return sorted(items, key=lambda r: (_LEVEL_ORDER[r.level], -r.cost_of_delay, r.need_by or 0))


@router.get("/stores/{store_id}/board", response_model=Board)
async def board(store_id: str, ctx: Ctx) -> Board:
    w = ctx.session.world
    store = _store(ctx, store_id)
    return Board(
        store=store,
        bays=w.bays_for(store_id),
        technicians=w.technicians_for(store_id),
        repair_orders=w.ros_for(store_id),
        risks=_flagged(ctx, store_id),
        inbound=[i for i in w.inbound.values() if i.store_id == store_id],
        clock=w.clock.t,
    )


@router.get("/stores/{store_id}/risks", response_model=list[RiskItem])
async def risks(store_id: str, ctx: Ctx) -> list[RiskItem]:
    _store(ctx, store_id)
    return _flagged(ctx, store_id)


def customer_view(d: RODetail) -> RODetail:
    """A customer sees their car, their work and the texts sent to them; nothing internal (costs,
    other customers' jobs in risk reasons, staff drafts, transfers or upsell guesses)."""
    return d.model_copy(
        update={
            "risk": None,
            "parts": [],
            "addons": [],
            "transfers": [],
            "orders": [],
            "actions": [],
            "shelf_checks": [],
            "messages": [m for m in d.messages if m.status in ("delivered", "replied")],
            "timeline": [
                e
                for e in d.timeline
                if e.kind in {"booking", "write_up", "start", "done", "message", "authorization", "parts"}
            ],
        }
    )


@router.get("/ros/{ro_id}", response_model=RODetail)
async def ro_detail(ro_id: str, ctx: Ctx) -> RODetail:
    w = ctx.session.world
    ro = w.repair_orders.get(ro_id)
    if ro is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"unknown repair order '{ro_id}'")
    if ctx.persona.role == Role.CUSTOMER and ctx.persona.ro_number != ro.number:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "that repair order isn't yours")
    vehicle = w.vehicles[ro.vehicle_vin]
    stored = w.risks.get(ro.id)
    fresh = evaluate_ro(w, ro, w.clock.t, stored.checkpoint if stored else Checkpoint.MONITOR)
    detail = RODetail(
        ro=ro,
        vehicle=vehicle,
        customer=w.customers[ro.customer_id],
        risk=stored if stored and stored.level != RiskLevel.GREEN else None,
        parts=fresh.parts,
        addons=likely_addons(w, ro, vehicle),
        timeline=w.timelines.get(ro.id, []),
        transfers=sorted((x for x in w.transfers.values() if x.ro_id == ro.id), key=lambda x: x.created_at),
        orders=sorted(
            (p for p in w.purchase_orders.values() if p.ro_id == ro.id), key=lambda p: p.created_at
        ),
        actions=sorted(
            (a for a in w.actions.values() if a.ro_id == ro.id),
            key=lambda a: (a.created_at, a.id),
            reverse=True,
        ),
        messages=sorted(
            (m for m in w.messages.values() if m.ro_id == ro.id and m.status != "discarded"),
            key=lambda m: (m.sent_at or m.created_at, m.id),
        ),
        shelf_checks=[c for c in w.shelf_checks.values() if c.ro_id == ro.id],
    )
    return customer_view(detail) if ctx.persona.role == Role.CUSTOMER else detail


@router.get("/catalog/op-codes", response_model=list[OpCode])
async def op_codes(ctx: Ctx) -> list[OpCode]:
    return sorted(ctx.session.world.op_codes.values(), key=lambda o: (o.category, o.code))


@router.get("/scenario/script", response_model=list[ScriptStep])
async def script(ctx: Ctx) -> list[ScriptStep]:
    return ctx.session.world.script


@router.post("/scenario/script/{step_id}", response_model=ScriptStep)
async def run_script_step(step_id: str, ctx: Ctx) -> ScriptStep:
    if ctx.persona.role == Role.CUSTOMER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "demo moments are played from a staff seat")
    w = ctx.session.world
    step = next((s for s in w.script if s.id == step_id), None)
    if step is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"unknown script step '{step_id}'")
    if step.done:
        raise HTTPException(status.HTTP_409_CONFLICT, "this moment already happened in this session")
    event = Event(
        type=EventType(step.type),
        store_id=w.main_store_id,
        t=step.at,
        payload=w.script_payloads[step.id],
        source="sim",
    )
    try:
        ctx.session.arc.ingest(event)
    except EventError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    step.done = True
    return step
