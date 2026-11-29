"""Sourcing, transfers between stores, vendor orders, and network stock lookup."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.api.deps import Ctx
from app.domain.base import ApiModel
from app.domain.events import Event, EventType
from app.domain.insight import Checkpoint
from app.domain.models import Action, ActionStatus, RepairOrder, Role
from app.domain.sourcing import NetworkAvailability, PurchaseOrder, SourcingResult, TransferRequest
from app.engine.actions import open_action, payload_of, propose, sourcing_action
from app.engine.atp import on_hand
from app.engine.detector import evaluate_ro
from app.engine.fitment import interchangeable
from app.engine.logistics import road_miles
from app.engine.sourcing import find_sources, shareable, visible_to
from app.sim.handlers import EventError

router = APIRouter(prefix="/api", tags=["sourcing"])

SOURCING_ROLES = {Role.SERVICE_MANAGER, Role.ADVISOR, Role.PARTS_MANAGER}
APPROVER_ROLES = {Role.PARTS_MANAGER, Role.SERVICE_MANAGER}


def _require(ctx: Ctx, roles: set[Role], store_id: str, what: str) -> None:
    if ctx.persona.role not in roles or ctx.persona.store_id != store_id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"{ctx.persona.title} at {ctx.persona.store_id} can't {what} for {store_id}",
        )


@router.get("/ros/{ro_id}/sources", response_model=list[SourcingResult])
async def ro_sources(ro_id: str, ctx: Ctx) -> list[SourcingResult]:
    w = ctx.session.world
    ro = w.repair_orders.get(ro_id)
    if ro is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown repair order")
    risk = evaluate_ro(w, ro, w.clock.t, Checkpoint.MONITOR)
    return [
        find_sources(w, ro, pc.line_id, pc.part_no, w.clock.t) for pc in risk.parts if pc.coverage == "short"
    ]


class ExecuteIn(BaseModel):
    line_id: str
    part_no: str
    option_id: str


class ExecuteOut(ApiModel):
    kind: Literal["transfer", "order", "reserved"]
    transfer: TransferRequest | None = None
    purchase_order: PurchaseOrder | None = None
    action: Action | None = None
    message: str


@router.post("/ros/{ro_id}/sources/execute", response_model=ExecuteOut)
async def execute_source(ro_id: str, body: ExecuteIn, ctx: Ctx) -> ExecuteOut:
    """A person picks a source. Transfers and orders become actions they approved with this click,
    so policy still applies (block rules) and the audit log and undo work the same as for drafts."""
    w = ctx.session.world
    ro = w.repair_orders.get(ro_id)
    if ro is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown repair order")
    _require(ctx, SOURCING_ROLES, ro.store_id, "source parts")
    if not any(ln.id == body.line_id and any(p.part_no == body.part_no for p in ln.parts) for ln in ro.lines):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "unknown line or part on this repair order")
    method = body.option_id.split(":")[2] if body.option_id.count(":") >= 3 else ""
    try:
        if method == "superseded":
            ctx.session.arc.ingest(
                Event(
                    type=EventType.SUPERSEDED_RESERVED,
                    store_id=ro.store_id,
                    t=w.clock.t,
                    source="user",
                    payload={**body.model_dump(), "ro_id": ro.id, "by": ctx.persona.name},
                )
            )
            return ExecuteOut(kind="reserved", message="Reserved superseded stock.")
        event = _human_sourcing_event(ctx, ro, body)
        ctx.session.arc.ingest(event)
    except EventError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    action = w.actions[str(event.payload["action_id"])]
    if action.status != ActionStatus.EXECUTED:
        raise HTTPException(status.HTTP_409_CONFLICT, action.result or "couldn't run that")
    xfer = w.transfers.get(str(action.undo.get("transfer_id", "")))
    if xfer is not None:
        last = xfer.messages[-1].text if xfer.messages else action.result
        return ExecuteOut(kind="transfer", transfer=xfer, action=action, message=last)
    po = w.purchase_orders.get(str(action.undo.get("po_id", "")))
    return ExecuteOut(kind="order", purchase_order=po, action=action, message=action.result)


def _human_sourcing_event(ctx: Ctx, ro: RepairOrder, body: ExecuteIn) -> Event:
    w = ctx.session.world
    t = w.clock.t
    action = sourcing_action(
        w, ro, body.line_id, body.part_no, t, option_id=body.option_id, by=ctx.persona.name
    )
    if action is None:
        raise EventError("that source is no longer available; refresh the options")
    draft = open_action(w, action.dedupe_key)
    if draft is not None and payload_of(draft).get("option_id") == body.option_id:
        # The person picked exactly what PartsPilot drafted: approve the draft rather than duplicate it.
        return Event(
            type=EventType.ACTION_DECIDED,
            store_id=ro.store_id,
            t=t,
            source="user",
            payload={"action_id": draft.id, "decision": "approve", "by": ctx.persona.name},
        )
    if draft is not None:
        draft.status, draft.decided_by, draft.decided_at = ActionStatus.EXPIRED, ctx.persona.name, t
        draft.result = f"Replaced: {ctx.persona.name} chose {action.summary.split(' for ')[0].lower()}."
    events = propose(w, action, t, human=ctx.persona.name)
    if not events:
        raise EventError(action.result or (action.policy.reason if action.policy else "blocked by policy"))
    return events[0]


class TransferBook(ApiModel):
    supplying: list[TransferRequest]  # other stores asking us for parts
    receiving: list[TransferRequest]  # what we've asked others for


@router.get("/stores/{store_id}/transfers", response_model=TransferBook)
async def store_transfers(store_id: str, ctx: Ctx) -> TransferBook:
    w = ctx.session.world
    if store_id not in w.stores:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown store")
    xs = sorted(w.transfers.values(), key=lambda x: -x.created_at)
    return TransferBook(
        supplying=[x for x in xs if x.from_store == store_id],
        receiving=[x for x in xs if x.to_store == store_id],
    )


class DecisionIn(BaseModel):
    decision: Literal["approve", "decline"]
    note: str = ""


@router.post("/transfers/{transfer_id}/decision", response_model=TransferRequest)
async def decide_transfer(transfer_id: str, body: DecisionIn, ctx: Ctx) -> TransferRequest:
    w = ctx.session.world
    xfer = w.transfers.get(transfer_id)
    if xfer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown transfer")
    _require(ctx, APPROVER_ROLES, xfer.from_store, "approve outgoing transfers")
    event = Event(
        type=EventType.TRANSFER_DECIDED,
        store_id=xfer.from_store,
        t=w.clock.t,
        source="user",
        payload={
            "transfer_id": xfer.id,
            "decision": body.decision,
            "by": ctx.persona.name,
            "note": body.note,
        },
    )
    try:
        ctx.session.arc.ingest(event)
    except EventError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return xfer


@router.get("/stores/{store_id}/orders", response_model=list[PurchaseOrder])
async def store_orders(store_id: str, ctx: Ctx) -> list[PurchaseOrder]:
    return sorted(
        (p for p in ctx.session.world.purchase_orders.values() if p.store_id == store_id),
        key=lambda p: -p.created_at,
    )


@router.get("/network/parts/{part_no}", response_model=list[NetworkAvailability])
async def network_parts(part_no: str, ctx: Ctx, for_store: str | None = None) -> list[NetworkAvailability]:
    w = ctx.session.world
    if part_no not in w.parts:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown part number")
    viewer = for_store or ctx.persona.store_id
    here = w.stores[viewer]
    out = []
    for store in w.stores.values():
        visible = store.id == viewer or visible_to(w, store.id, viewer)
        out.append(
            NetworkAvailability(
                store_id=store.id,
                store_name=store.name,
                group_id=store.group_id,
                distance_mi=0.0 if store.id == viewer else road_miles(store, here),
                part_no=part_no,
                on_hand=sum(on_hand(w, store.id, n) for n in interchangeable(w, part_no)) if visible else 0,
                shareable=sum(q for _, q in shareable(w, store.id, part_no))
                if visible and store.id != viewer
                else 0,
                visible=visible,
            )
        )
    return sorted(out, key=lambda a: a.distance_mi)
