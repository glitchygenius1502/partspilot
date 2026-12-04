"""Sourcing, transfers between stores, vendor orders, and network stock lookup."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel

from app.api.deps import Ctx
from app.domain.base import ApiModel
from app.domain.events import Event, EventType
from app.domain.insight import Checkpoint
from app.domain.models import Action, ActionStatus, InboundStatus, Minute, Role, SourceKind
from app.domain.sourcing import (
    NetworkAvailability,
    PurchaseOrder,
    SourcingResult,
    TransferRequest,
    TransferStatus,
)
from app.engine.actions import human_sourcing, source_key, sourcing_state
from app.engine.atp import on_hand
from app.engine.detector import evaluate_ro
from app.engine.fitment import interchangeable
from app.engine.logistics import road_miles
from app.engine.sourcing import find_sources, shareable, visible_to
from app.sim.handlers import EventError, publish_changes, snapshot
from app.sim.world import World
from app.time_fmt import clock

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
    results = []
    for pc in risk.parts:
        # A short part, or one that's on its way but likely late: both can be sourced again.
        if pc.coverage != "short" and not (pc.coverage == "inbound" and pc.p_not_ready >= 0.5):
            continue
        result = find_sources(w, ro, pc.line_id, pc.part_no, w.clock.t)
        if pc.coverage == "inbound" and pc.eta_p80 is not None:
            result.summary = (
                f"On order, but it now arrives {clock(pc.eta_p80)}, after it's needed at "
                f"{clock(pc.need_by)}. {result.summary}"
            )
        # A store that already said no to this need isn't offered again as if it hadn't.
        _, _, refused = sourcing_state(w, f"source:{ro.id}:{pc.line_id}:{pc.part_no}")
        for o in result.options:
            if source_key(o.id) in refused:
                o.allowed, o.blocked_reason = False, f"{o.source_name} declined this request today."
        top = next((o for o in result.options if o.id == result.recommended_id), None)
        if top is not None and not top.allowed:
            result.recommended_id = next((o.id for o in result.options if o.allowed), None)
        results.append(result)
    return results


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
    if method == "superseded":
        try:
            ctx.session.arc.ingest(
                Event(
                    type=EventType.SUPERSEDED_RESERVED,
                    store_id=ro.store_id,
                    t=w.clock.t,
                    source="user",
                    payload={**body.model_dump(), "ro_id": ro.id, "by": ctx.persona.name},
                )
            )
        except EventError as exc:
            raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
        return ExecuteOut(kind="reserved", message="Reserved superseded stock.")
    seen = snapshot(w)
    try:
        action, events = human_sourcing(
            w, ro, body.line_id, body.part_no, body.option_id, ctx.persona.name, w.clock.t
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    if not events:  # refused by a block rule: say why, and let everyone see the blocked action
        publish_changes(w, seen, ro.store_id)
        raise HTTPException(status.HTTP_409_CONFLICT, action.result or "blocked by this store's policy")
    try:
        ctx.session.arc.ingest(events[0], seen)
    except EventError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    if action.status != ActionStatus.EXECUTED:
        raise HTTPException(status.HTTP_409_CONFLICT, action.result or "couldn't run that")
    xfer = w.transfers.get(str(action.undo.get("transfer_id", "")))
    if xfer is not None:
        last = xfer.messages[-1].text if xfer.messages else action.result
        return ExecuteOut(kind="transfer", transfer=xfer, action=action, message=last)
    po = w.purchase_orders.get(str(action.undo.get("po_id", "")))
    return ExecuteOut(kind="order", purchase_order=po, action=action, message=action.result)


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


def _staff_only(ctx: Ctx) -> None:
    if ctx.persona.role == Role.CUSTOMER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "the parts network is for store staff")


@router.get("/network/parts/{part_no}", response_model=list[NetworkAvailability])
async def network_parts(part_no: str, ctx: Ctx, for_store: str | None = None) -> list[NetworkAvailability]:
    """Who has this part, as a store sees it (yours by default; `for_store` previews what another
    store would see of the network, never more than your own store may see)."""
    _staff_only(ctx)
    w = ctx.session.world
    if part_no not in w.parts:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown part number")
    own = ctx.persona.store_id
    viewer = for_store if for_store in w.stores else own
    here = w.stores[viewer]
    out = []
    for store in w.stores.values():
        if store.id == own:
            visible = True
        elif store.id == viewer:  # previewing as that store: its own shelf only if it shares with us
            visible = visible_to(w, store.id, own)
        else:
            visible = visible_to(w, store.id, viewer)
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


class MapStore(ApiModel):
    id: str
    name: str
    short_name: str
    city: str
    lat: float
    lng: float
    in_group: bool  # one of our own stores (vs. an opt-in Tekion network partner)
    shares: bool  # its stock is visible to us
    is_you: bool
    distance_mi: float
    inbound: int  # vendor deliveries on their way to this store
    next_delivery: Minute | None


class MapTransfer(ApiModel):
    id: str
    from_store: str
    to_store: str
    part_no: str
    description: str
    qty: int
    ro_number: str
    status: TransferStatus
    method: str
    dispatch_at: Minute
    ready_p50: Minute
    ready_p80: Minute


class ShortPart(ApiModel):
    part_no: str
    description: str
    ro_id: str
    ro_number: str
    store_id: str


class Trip(ApiModel):
    """Transfers on the same route and run travel together (one driver, one set of miles)."""

    from_store: str
    to_store: str
    method: str
    dispatch_at: Minute
    transfer_ids: list[str]
    ro_numbers: list[str]
    miles: float


class Consolidation(ApiModel):
    transfers: int
    trips: int
    miles: float
    miles_saved: float
    co2_kg_saved: float  # at 0.404 kg CO2 per mile (EPA, average passenger vehicle)


class NetworkMap(ApiModel):
    clock: Minute
    stores: list[MapStore]
    transfers: list[MapTransfer]
    short: list[ShortPart]
    trips: list[Trip]
    consolidation: Consolidation


LIVE = {
    TransferStatus.REQUESTED,
    TransferStatus.PENDING_APPROVAL,
    TransferStatus.APPROVED,
    TransferStatus.DISPATCHED,
}


@router.get("/network/map", response_model=NetworkMap)
async def network_map(ctx: Ctx) -> NetworkMap:
    """The group and its network partners on a map: who shares with us, what's moving between
    stores right now (and what just arrived), and the parts our stores are short of."""
    _staff_only(ctx)
    w = ctx.session.world
    me = w.stores[ctx.persona.store_id]
    t = w.clock.t
    stores = []
    for store in w.stores.values():
        coming = [
            i
            for i in w.inbound.values()
            if i.store_id == store.id
            and i.status in (InboundStatus.ORDERED, InboundStatus.IN_TRANSIT)
            and i.source_kind in (SourceKind.VENDOR, SourceKind.OEM)
        ]
        stores.append(
            MapStore(
                id=store.id,
                name=store.name,
                short_name=store.short_name,
                city=store.city,
                lat=store.lat,
                lng=store.lng,
                in_group=store.group_id == me.group_id,
                shares=store.id == me.id or visible_to(w, store.id, me.id),
                is_you=store.id == me.id,
                distance_mi=0.0 if store.id == me.id else road_miles(store, me),
                inbound=len(coming) if store.group_id == me.group_id else 0,
                next_delivery=min((i.eta_p50 for i in coming), default=None)
                if store.group_id == me.group_id
                else None,
            )
        )
    group = {s.id for s in w.stores.values() if s.group_id == me.group_id}
    transfers = [
        MapTransfer(
            id=x.id,
            from_store=x.from_store,
            to_store=x.to_store,
            part_no=x.part_no,
            description=x.description,
            qty=x.qty,
            ro_number=x.ro_number,
            status=x.status,
            method=x.method,
            dispatch_at=x.dispatch_at,
            ready_p50=x.ready_p50,
            ready_p80=x.ready_p80,
        )
        for x in w.transfers.values()
        if (x.from_store in group or x.to_store in group)
        and (x.status in LIVE or (x.status == TransferStatus.ARRIVED and t - x.ready_p50 <= 60))
    ]
    seen: set[str] = set()
    short: list[ShortPart] = []
    for risk in sorted(w.risks.values(), key=lambda r: (r.store_id != me.id, -r.p_not_ready)):
        if risk.store_id not in group:
            continue
        for pc in risk.parts:
            if pc.coverage == "short" and pc.part_no not in seen:
                seen.add(pc.part_no)
                short.append(
                    ShortPart(
                        part_no=pc.part_no,
                        description=pc.description,
                        ro_id=risk.ro_id,
                        ro_number=risk.ro_number,
                        store_id=risk.store_id,
                    )
                )
    trips = consolidate(w, [x for x in w.transfers.values() if x.from_store in group or x.to_store in group])
    moved = sum(len(tr.transfer_ids) for tr in trips)
    solo = sum(tr.miles * len(tr.transfer_ids) for tr in trips)
    driven = sum(tr.miles for tr in trips)
    return NetworkMap(
        clock=t,
        stores=stores,
        transfers=sorted(transfers, key=lambda x: x.ready_p50),
        short=short[:8],
        trips=trips,
        consolidation=Consolidation(
            transfers=moved,
            trips=len(trips),
            miles=round(driven, 1),
            miles_saved=round(solo - driven, 1),
            co2_kg_saved=round((solo - driven) * CO2_KG_PER_MILE, 1),
        ),
    )


CO2_KG_PER_MILE = 0.404
RIDE_TOGETHER_MIN = 30  # a hot shot or courier leaving within this window takes both


def consolidate(w: World, xs: list[TransferRequest]) -> list[Trip]:
    """Today's transfers that are going (or went) out, grouped into the trips that carry them: the
    same shuttle run, or hot shots on the same route leaving within half an hour of each other."""
    moving = sorted(
        (x for x in xs if x.status in (*LIVE, TransferStatus.ARRIVED)),
        key=lambda x: (x.from_store, x.to_store, x.dispatch_at),
    )
    trips: list[Trip] = []
    for x in moving:
        last = trips[-1] if trips else None
        same_route = last is not None and (last.from_store, last.to_store) == (x.from_store, x.to_store)
        window = 0 if x.method == "shuttle" else RIDE_TOGETHER_MIN
        if last is not None and same_route and abs(x.dispatch_at - last.dispatch_at) <= window:
            last.transfer_ids.append(x.id)
            last.ro_numbers.append(x.ro_number)
            continue
        trips.append(
            Trip(
                from_store=x.from_store,
                to_store=x.to_store,
                method=x.method,
                dispatch_at=x.dispatch_at,
                transfer_ids=[x.id],
                ro_numbers=[x.ro_number],
                miles=road_miles(w.stores[x.from_store], w.stores[x.to_store]),
            )
        )
    return trips
