"""Search everywhere (⌘K): repair orders, parts, people and lot vehicles (stock number, VIN, model).

Staff see the group's shop floor, so ROs and people come from every group store, the signed-in
store first. Technicians search their own store; the lot associate searches the lot. Customers can't
search.
"""

from __future__ import annotations

import re

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import Field

from app.api.deps import Ctx
from app.domain.base import ApiModel
from app.domain.models import Role, ROStatus
from app.engine import lot
from app.engine.atp import on_hand

router = APIRouter(prefix="/api", tags=["search"])


class RoHit(ApiModel):
    id: str
    number: str
    store_id: str
    store_name: str
    vehicle: str
    status: ROStatus
    detail: str


class PartHit(ApiModel):
    part_no: str
    description: str
    on_hand_here: int


class PersonHit(ApiModel):
    id: str
    name: str
    store_id: str
    store_name: str
    detail: str


class VehicleHit(ApiModel):
    stock_no: str
    label: str
    color: str
    place: str
    stage: str
    vin_tail: str  # the last 8, which is what people read off a windshield


class SearchResults(ApiModel):
    query: str
    ros: list[RoHit]
    parts: list[PartHit]
    people: list[PersonHit]
    vehicles: list[VehicleHit] = Field(default_factory=list)


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9]", "", s.lower())


@router.get("/search", response_model=SearchResults)
async def search(
    ctx: Ctx, q: str = Query(min_length=1, max_length=60), limit: int = Query(6, ge=1, le=20)
) -> SearchResults:
    if ctx.persona.role == Role.CUSTOMER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "search is for store staff")
    w = ctx.session.world
    own = ctx.persona.store_id
    group = w.stores[own].group_id
    stores = [s for s in w.stores.values() if s.group_id == group]
    if ctx.persona.role in (Role.TECHNICIAN, Role.LOT_ASSOCIATE):
        stores = [w.stores[own]]
    order = {s.id: (s.id != own, s.short_name) for s in stores}
    needle = _norm(q.removeprefix("RO ").removeprefix("ro "))
    if not needle:
        return SearchResults(query=q, ros=[], parts=[], people=[])
    vehicles = [
        VehicleHit(
            stock_no=c.stock_no,
            label=c.label,
            color=c.color,
            place=c.place,
            stage=c.stage,
            vin_tail=c.vin[-8:],
        )
        for c in lot.find(w, q, limit)
        if own in order and len(_norm(q)) >= 2
    ]
    if ctx.persona.role == Role.LOT_ASSOCIATE:
        return SearchResults(query=q, ros=[], parts=[], people=[], vehicles=vehicles)

    ros: list[RoHit] = []
    for ro in sorted(
        (r for r in w.repair_orders.values() if r.store_id in order),
        key=lambda r: (order[r.store_id], r.number),
    ):
        fields = [ro.number, ro.vehicle_label, ro.customer_label, *(ln.description for ln in ro.lines)]
        if any(needle in _norm(f) for f in fields):
            ros.append(
                RoHit(
                    id=ro.id,
                    number=ro.number,
                    store_id=ro.store_id,
                    store_name=w.stores[ro.store_id].short_name,
                    vehicle=ro.vehicle_label,
                    status=ro.status,
                    detail=", ".join(ln.description for ln in ro.lines[:2]),
                )
            )
            if len(ros) >= limit:
                break

    parts: list[PartHit] = []
    for p in sorted(w.parts.values(), key=lambda p: p.part_no):
        if needle in _norm(p.part_no) or needle in _norm(p.description):
            parts.append(
                PartHit(part_no=p.part_no, description=p.description, on_hand_here=on_hand(w, own, p.part_no))
            )
            if len(parts) >= limit:
                break

    people: list[PersonHit] = []
    for t in sorted(
        (t for t in w.technicians.values() if t.store_id in order), key=lambda t: (order[t.store_id], t.name)
    ):
        if needle in _norm(t.name):
            bay = w.bays.get(t.home_bay_id or "")
            people.append(
                PersonHit(
                    id=t.id,
                    name=t.name,
                    store_id=t.store_id,
                    store_name=w.stores[t.store_id].short_name,
                    detail=f"Technician ({t.level.value}){' · ' + bay.name if bay else ''}",
                )
            )
            if len(people) >= limit:
                break
    return SearchResults(query=q, ros=ros, parts=parts, people=people, vehicles=vehicles)
