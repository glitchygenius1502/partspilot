"""The lot: the map, one car, and the lot walk's updates (the same LOT_UPDATE event ARC would get)."""

from __future__ import annotations

from typing import Any, Protocol

from fastapi import APIRouter, HTTPException, status

from app.api.deps import Ctx
from app.data.catalog import OP_CODES
from app.domain.events import Event, EventType
from app.domain.lot import LotCar, LotUpdateIn, LotUpdateOut, LotView
from app.domain.models import Role
from app.engine import lot
from app.engine.actions import open_action
from app.engine.reservations import reserved_for_line
from app.security import Persona
from app.sim.handlers import EventError
from app.time_fmt import clock

router = APIRouter(prefix="/api", tags=["lot"])
VIEWERS = {Role.LOT_ASSOCIATE, Role.SERVICE_MANAGER, Role.ADVISOR, Role.PARTS_MANAGER}
UPDATERS = {Role.LOT_ASSOCIATE, Role.SERVICE_MANAGER, Role.ADVISOR}


class Seat(Protocol):
    @property
    def session(self) -> Any: ...
    @property
    def persona(self) -> Persona: ...


def _require(ctx: Seat, store_id: str, roles: set[Role], what: str) -> None:
    w = ctx.session.world
    if store_id not in w.stores:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown store")
    if store_id != w.main_store_id:
        name = w.stores[store_id].short_name
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{name}'s lot isn't part of this demo; Downtown's is")
    if ctx.persona.role not in roles:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"{ctx.persona.title} can't {what}")
    # The lot associate works their own store's lot; office staff may look across the group.
    same_group = w.stores[store_id].group_id == w.stores[ctx.persona.store_id].group_id
    if ctx.persona.role == Role.LOT_ASSOCIATE or roles is UPDATERS:
        if ctx.persona.store_id != store_id:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, f"{ctx.persona.title} works the {ctx.persona.store_id} lot"
            )
    elif not same_group:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "that lot belongs to another dealer group")


@router.get("/stores/{store_id}/lot", response_model=LotView)
async def lot_view(store_id: str, ctx: Ctx) -> LotView:
    _require(ctx, store_id, VIEWERS, "see the lot")
    return lot.view(ctx.session.world, store_id)


@router.get("/stores/{store_id}/lot/{stock_no}", response_model=LotCar)
async def lot_car(store_id: str, stock_no: str, ctx: Ctx) -> LotCar:
    _require(ctx, store_id, VIEWERS, "see the lot")
    unit = ctx.session.world.lot.get(stock_no.upper())
    if unit is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no stock number {stock_no} on this lot")
    return lot.car(ctx.session.world, unit)


def update(ctx: Seat, store_id: str, body: LotUpdateIn, by: str | None = None) -> LotUpdateOut:
    """The button and a spoken confirm both come here; `by` labels how (e.g. "Jordan Lee (by voice)")."""
    _require(ctx, store_id, UPDATERS, "log lot updates")
    w = ctx.session.world
    stock = body.stock_no.upper().replace("-", "").replace(" ", "")
    if stock not in w.lot:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"no stock number {body.stock_no} on this lot")
    ops, cosmetic = (list(dict.fromkeys(body.ops)), []) if body.ops else lot.read_findings(body.findings)
    payload: dict[str, object] = {
        "stock_no": stock,
        "ops": ops,
        "cosmetic": cosmetic,
        "note": body.findings.strip(),
        "by": by or ctx.persona.name,
    }
    if body.zone is not None or body.row is not None or body.spot is not None:
        payload |= {"zone": body.zone, "row": body.row, "spot": body.spot}
    if body.hold is not None:
        payload["hold"] = body.hold
    event = Event(type=EventType.LOT_UPDATE, store_id=store_id, t=w.clock.t, source="user", payload=payload)
    try:
        ctx.session.arc.ingest(event)
    except EventError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    unit = w.lot[stock]
    car = lot.car(w, unit)
    ro = w.repair_orders.get(car.recon_ro_id or "") if ops else None
    parts = part_lines(w, ro, ops) if ro is not None else []
    added = [OP_CODES[o].description for o in ops]
    if ro is not None:
        summary = (
            f"{unit.stock_no} ({unit.place}): {', '.join(a.lower() for a in added)} on recon RO {ro.number}."
        )
    elif body.hold is True:
        summary = f"{unit.stock_no} is on hold at {unit.place}."
    elif body.hold is False:
        summary = f"{unit.stock_no}'s hold is lifted ({unit.place})."
    else:
        summary = f"{unit.stock_no} seen at {unit.place}."
    if cosmetic:
        summary += f" Noted for the body shop: {', '.join(cosmetic)}."
    return LotUpdateOut(
        car=car,
        summary=summary,
        ro_id=ro.id if ro else None,
        ro_number=ro.number if ro else None,
        added=added,
        parts=parts,
    )


def part_lines(w: Any, ro: Any, ops: list[str]) -> list[str]:
    """Each part the lot work needs: held on the shelf, or where it's coming from and when."""
    risk = w.risks.get(ro.id)
    checks = {(pc.line_id, pc.part_no): pc for pc in (risk.parts if risk else [])}
    out: list[str] = []
    for line in ro.lines:
        if line.op_code not in ops:
            continue
        for lp in line.parts:
            desc = w.parts[lp.part_no].description
            pc = checks.get((line.id, lp.part_no))
            coverage = pc.coverage if pc is not None else None
            held = reserved_for_line(w, ro.id, line.id, lp.part_no) >= lp.qty
            if held or coverage in ("reserved", "issued"):
                out.append(f"{desc}: on the shelf, held for it")
            elif coverage == "available":
                out.append(f"{desc}: on the shelf (held once the job has a bay)")
            elif pc is not None and coverage == "inbound" and pc.inbound_source:
                eta = f", {clock(pc.eta_p80)}" if pc.eta_p80 is not None else ""
                out.append(f"{desc}: coming from {pc.inbound_source}{eta}")
            elif (draft := open_action(w, f"source:{ro.id}:{line.id}:{lp.part_no}")) is not None:
                out.append(f"{desc}: short; {draft.summary.split(' for ')[0].lower()} waits for approval")
            else:
                out.append(f"{desc}: short; PartsPilot sources it once the job has a bay")
    return out


@router.post("/stores/{store_id}/lot/updates", response_model=LotUpdateOut)
async def post_update(store_id: str, body: LotUpdateIn, ctx: Ctx) -> LotUpdateOut:
    return update(ctx, store_id, body)
