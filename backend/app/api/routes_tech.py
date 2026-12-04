"""The technician's day, from the bay: my jobs, start and finish, scan to confirm a pick.

Everything here acts only on the signed-in technician's own jobs at their own store. Starting,
finishing and an empty bin go through the same shop events the simulator and Tekion ARC use, so
the board, the radar and the customer page react exactly as they would to the real thing.
"""

from __future__ import annotations

import re
from typing import Literal

from fastapi import APIRouter, HTTPException, status
from pydantic import BaseModel, Field

from app.api.deps import Ctx, SessionContext
from app.domain.base import ApiModel
from app.domain.events import Event, EventType
from app.domain.models import LineStatus, Minute, RepairOrder, RiskLevel, Role, ROStatus
from app.engine.audit import record
from app.engine.fitment import equivalents, interchangeable
from app.engine.reservations import reserved_for_line
from app.sim.handlers import EventError, publish_changes, snapshot
from app.sim.world import World
from app.time_fmt import clock

router = APIRouter(prefix="/api/tech", tags=["tech"])

TODAY = {
    ROStatus.SCHEDULED,
    ROStatus.CHECKED_IN,
    ROStatus.IN_PROGRESS,
    ROStatus.WAITING_ON_PARTS,
    ROStatus.DONE,
}

PartState = Literal["in_hand", "staged", "on_order", "short", "waiting_ok"]


class TechPart(ApiModel):
    part_no: str
    description: str
    qty: int
    state: PartState
    bin: str | None = None
    eta: Minute | None = None  # on order: when it's likely here (P50)
    eta_late: Minute | None = None  # ...and the P80
    verified: bool = False


class TechLine(ApiModel):
    id: str
    op_code: str
    description: str
    status: LineStatus
    authorized: bool
    found_mid_repair: bool
    hours: float
    parts: list[TechPart]


NextKind = Literal[
    "done",
    "waiting_part",
    "sourcing",
    "waiting_ok",
    "keep_going",
    "due",
    "arrives",
    "parts_coming",
    "pick",
    "ready",
]


class TechNext(ApiModel):
    """The one thing to know next, as data (the app phrases it in the technician's language)."""

    kind: NextKind
    part: str | None = None
    at: Minute | None = None
    bins: list[str] = Field(default_factory=list)
    line: str | None = None
    pinned: bool = False


class TechJob(ApiModel):
    ro_id: str
    ro_number: str
    vehicle: str
    bay_id: str | None
    bay_name: str | None
    start: Minute | None
    end: Minute | None
    promise_time: Minute
    arrival_time: Minute
    status: ROStatus
    waiter: bool
    pinned: bool
    lines: list[TechLine]
    next: TechNext
    note: str  # the same, in English
    can_start: bool
    can_finish: bool
    risk: RiskLevel | None = None


class TechDay(ApiModel):
    tech_id: str
    name: str
    store_id: str
    bay_name: str | None
    shift_start: Minute
    shift_end: Minute
    clock: Minute
    languages: list[str]
    current: TechJob | None
    queue: list[TechJob]
    done: list[TechJob]
    flagged_hours: float


def _me(ctx: SessionContext) -> str:
    if ctx.persona.role != Role.TECHNICIAN or not ctx.persona.technician_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "the technician app is for technicians")
    return ctx.persona.technician_id


def _my_job(ctx: SessionContext, ro_id: str) -> RepairOrder:
    me = _me(ctx)
    ro = ctx.session.world.repair_orders.get(ro_id)
    if ro is None or ro.store_id != ctx.persona.store_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown repair order")
    if ro.tech_id != me:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"RO {ro.number} isn't one of your jobs")
    return ro


def _part_state(w: World, ro: RepairOrder, line_id: str, authorized: bool, lp_index: int) -> TechPart:
    line = next(ln for ln in ro.lines if ln.id == line_id)
    lp = line.parts[lp_index]
    part = w.parts.get(lp.part_no)
    lot = w.inventory.get((ro.store_id, lp.part_no))
    base = TechPart(
        part_no=lp.part_no,
        description=part.description if part else lp.part_class,
        qty=lp.qty,
        state="short",
        bin=lot.bin if lot else None,
        verified=lp.verified,
    )
    inbound = w.inbound.get(lp.inbound_id) if lp.inbound_id else None
    if lp.issued:
        base.state = "in_hand"
    elif not authorized:
        base.state = "waiting_ok"
    elif reserved_for_line(w, ro.id, line_id, lp.part_no) >= lp.qty:
        base.state = "staged"
    elif inbound is not None:
        base.state, base.eta, base.eta_late = "on_order", inbound.eta_p50, inbound.eta_p80
    return base


def _job(w: World, ro: RepairOrder) -> TechJob:
    bay = w.bays.get(ro.bay_id or "")
    lines = [
        TechLine(
            id=ln.id,
            op_code=ln.op_code,
            description=ln.description,
            status=ln.status,
            authorized=ln.authorized,
            found_mid_repair=ln.added_mid_repair,
            hours=ln.flat_rate_hours,
            parts=[_part_state(w, ro, ln.id, ln.authorized, i) for i in range(len(ln.parts))],
        )
        for ln in ro.lines
        if ln.op_code not in ro.declined
    ]
    parts = [p for ln in lines for p in ln.parts]
    nxt = _next(ro, lines, parts, w.clock.t)
    risk = w.risks.get(ro.id)
    return TechJob(
        ro_id=ro.id,
        ro_number=ro.number,
        vehicle=ro.vehicle_label,
        bay_id=ro.bay_id,
        bay_name=bay.name if bay else None,
        start=ro.start,
        end=ro.end,
        promise_time=ro.promise_time,
        arrival_time=ro.arrival_time,
        status=ro.status,
        waiter=ro.waiter,
        pinned=ro.pinned,
        lines=lines,
        next=nxt,
        note=_say(nxt),
        can_start=ro.status in (ROStatus.SCHEDULED, ROStatus.CHECKED_IN) and ro.arrival_time <= w.clock.t,
        can_finish=ro.status == ROStatus.IN_PROGRESS
        and all(ln.status != LineStatus.WAITING_ON_PARTS for ln in ro.lines),
        risk=risk.level if risk is not None else None,
    )


def _next(ro: RepairOrder, lines: list[TechLine], parts: list[TechPart], t: Minute) -> TechNext:
    if ro.status == ROStatus.DONE:
        return TechNext(kind="done")
    if ro.status == ROStatus.WAITING_ON_PARTS:
        waiting = [p for p in parts if p.state in ("on_order", "short")]
        first = min(waiting, key=lambda p: p.eta or 10**6, default=None)
        if first is not None:
            kind: NextKind = "waiting_part" if first.eta is not None else "sourcing"
            return TechNext(kind=kind, part=first.description, at=first.eta, pinned=ro.pinned)
        pending = next((ln for ln in lines if not ln.authorized), None)
        return TechNext(kind="waiting_ok", line=pending.description if pending else None, pinned=ro.pinned)
    if ro.status == ROStatus.IN_PROGRESS:
        pending = next((ln for ln in lines if not ln.authorized), None)
        if pending is not None:
            return TechNext(kind="keep_going", line=pending.description)
        return TechNext(kind="due", at=ro.end)
    if ro.arrival_time > t:
        return TechNext(kind="arrives", at=ro.arrival_time)
    coming = next((p for p in parts if p.state in ("short", "on_order")), None)
    if coming is not None:
        return TechNext(kind="parts_coming", part=coming.description, at=coming.eta)
    bins = sorted({p.bin for p in parts if p.state == "staged" and p.bin})
    return TechNext(kind="pick", bins=bins) if bins else TechNext(kind="ready")


def _say(n: TechNext) -> str:
    at = clock(n.at) if n.at is not None else ""
    part = (n.part or "a part").lower()
    line = (n.line or "the new work").lower()
    text = {
        "done": "Done.",
        "waiting_part": f"Waiting on {part}: here about {at}.",
        "sourcing": f"Waiting on {part}: the parts desk is sourcing it.",
        "waiting_ok": f"Waiting for the customer's OK on {line}.",
        "keep_going": f"Waiting for the customer's OK on {line}; keep going on the rest.",
        "due": f"Due {at}." if at else "In progress.",
        "arrives": f"Car arrives {at}.",
        "parts_coming": f"Not all parts are here yet: {part} is still coming.",
        "pick": "Pick from bin " + ", ".join(n.bins) + ".",
        "ready": "Ready to start.",
    }[n.kind]
    return text + (" The car stays on the lift." if n.pinned else "")


@router.get("/day", response_model=TechDay)
async def my_day(ctx: Ctx) -> TechDay:
    me = _me(ctx)
    w = ctx.session.world
    tech = w.technicians[me]
    mine = sorted(
        (ro for ro in w.ros_for(tech.store_id) if ro.tech_id == me and ro.status in TODAY),
        key=lambda ro: (ro.start if ro.start is not None else 10**6, ro.number),
    )
    jobs = [_job(w, ro) for ro in mine]
    current = next((j for j in jobs if j.status == ROStatus.IN_PROGRESS), None) or next(
        (j for j in jobs if j.status == ROStatus.WAITING_ON_PARTS and j.pinned), None
    )
    home = w.bays.get(tech.home_bay_id or "")
    done = [j for j in jobs if j.status == ROStatus.DONE]
    return TechDay(
        tech_id=me,
        name=tech.name,
        store_id=tech.store_id,
        bay_name=home.name if home else None,
        shift_start=tech.shift.start,
        shift_end=tech.shift.end,
        clock=w.clock.t,
        languages=tech.languages,
        current=current,
        queue=[j for j in jobs if j.status != ROStatus.DONE and j is not current],
        done=done,
        flagged_hours=round(sum(ln.hours for j in done for ln in j.lines if ln.authorized), 1),
    )


def _event(ctx: SessionContext, ro: RepairOrder, kind: EventType, **payload: object) -> None:
    try:
        ctx.session.arc.ingest(
            Event(
                type=kind,
                store_id=ro.store_id,
                t=ctx.session.world.clock.t,
                source="user",
                payload={"ro_id": ro.id, "by": ctx.persona.name, **payload},
            )
        )
    except EventError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


@router.post("/jobs/{ro_id}/start", response_model=TechJob)
async def start(ro_id: str, ctx: Ctx) -> TechJob:
    ro = _my_job(ctx, ro_id)
    if ro.status not in (ROStatus.SCHEDULED, ROStatus.CHECKED_IN):
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"RO {ro.number} is {ro.status.value.replace('_', ' ')}"
        )
    if ro.arrival_time > ctx.session.world.clock.t:
        raise HTTPException(status.HTTP_409_CONFLICT, "the car isn't here yet")
    _event(ctx, ro, EventType.JOB_STARTED)
    return _job(ctx.session.world, ro)


@router.post("/jobs/{ro_id}/finish", response_model=TechJob)
async def finish(ro_id: str, ctx: Ctx) -> TechJob:
    ro = _my_job(ctx, ro_id)
    if ro.status != ROStatus.IN_PROGRESS:
        raise HTTPException(status.HTTP_409_CONFLICT, f"RO {ro.number} isn't in progress")
    if any(ln.status == LineStatus.WAITING_ON_PARTS for ln in ro.lines):
        raise HTTPException(status.HTTP_409_CONFLICT, "some of the work is still waiting on parts")
    _event(ctx, ro, EventType.JOB_COMPLETED)
    return _job(ctx.session.world, ro)


class ScanIn(BaseModel):
    code: str = Field(min_length=3, max_length=40)


class ScanOut(ApiModel):
    result: Literal["right", "equivalent", "other_job", "wrong", "unknown"]
    message: str  # in English; the app phrases it from the fields below
    part_no: str | None = None
    part: str | None = None  # what was scanned
    line_id: str | None = None
    line: str | None = None  # the work it's for
    other_ro: str | None = None
    needs: list[str] = Field(default_factory=list)


def _clean(code: str) -> str:
    return re.sub(r"[^0-9A-Z-]", "", code.upper())


@router.post("/jobs/{ro_id}/scan", response_model=ScanOut)
async def scan(ro_id: str, body: ScanIn, ctx: Ctx) -> ScanOut:
    """A scanned part barcode, checked against what this job needs (supersessions and approved
    equivalents count). The right part is marked verified; a wrong one is flagged before it goes in."""
    ro = _my_job(ctx, ro_id)
    w = ctx.session.world
    code = _clean(body.code)
    part = w.parts.get(code)
    if part is None:  # labels often print the number without its dashes
        bare = code.replace("-", "")
        part = next((p for p in w.parts.values() if p.part_no.replace("-", "") == bare), None)
        code = part.part_no if part is not None else code
    if part is None:
        return ScanOut(result="unknown", message=f"{code} isn't a part number we know. Scan the label again.")
    seen = snapshot(w)
    for line in ro.lines:
        for lp in line.parts:
            exact = code in interchangeable(w, lp.part_no)
            if exact or code in equivalents(w, lp.part_no):
                lp.verified = True
                record(
                    w,
                    w.clock.t,
                    ctx.persona.name,
                    "pick.verified",
                    f"Scanned {code} for {line.description.lower()} on RO {ro.number}",
                    store_id=ro.store_id,
                    ro_id=ro.id,
                )
                publish_changes(w, seen, ro.store_id)
                return ScanOut(
                    result="right" if exact else "equivalent",
                    message=(
                        f"Right part: {part.description} for {line.description.lower()}."
                        if exact
                        else f"Approved equivalent ({part.brand or part.type.value}) for "
                        f"{line.description.lower()}."
                    ),
                    part_no=lp.part_no,
                    part=part.description,
                    line_id=line.id,
                    line=line.description,
                )
    for other in w.ros_for(ro.store_id):
        mine = other.id != ro.id and other.tech_id == ro.tech_id and other.status != ROStatus.DONE
        if mine and any(code in interchangeable(w, lp.part_no) for ln in other.lines for lp in ln.parts):
            return ScanOut(
                result="other_job",
                message=f"That {part.description.lower()} is for your RO {other.number}, not this one.",
                part_no=code,
                part=part.description,
                other_ro=other.number,
            )
    record(
        w,
        w.clock.t,
        ctx.persona.name,
        "pick.mismatch",
        f"Scanned {code} ({part.description}) for RO {ro.number}: not a part on this job",
        store_id=ro.store_id,
        ro_id=ro.id,
    )
    publish_changes(w, seen, ro.store_id)
    wanted = sorted(
        {w.parts[lp.part_no].description for ln in ro.lines for lp in ln.parts if lp.part_no in w.parts}
    )
    needs = ", ".join(x.lower() for x in wanted[:3]) + (", …" if len(wanted) > 3 else "") or "no parts"
    return ScanOut(
        result="wrong",
        message=f"Wrong part: {part.description} isn't on RO {ro.number}. This job needs {needs}.",
        part=part.description,
        needs=wanted,
        part_no=code,
    )


class EmptyBinIn(BaseModel):
    part_no: str = Field(min_length=3, max_length=40)


@router.post("/jobs/{ro_id}/bin-empty", response_model=TechJob)
async def bin_empty(ro_id: str, body: EmptyBinIn, ctx: Ctx) -> TechJob:
    """The shelf said it was there; the bin is empty. The parts desk and PartsPilot take it from here."""
    ro = _my_job(ctx, ro_id)
    code = _clean(body.part_no)
    if not any(lp.part_no == code and not lp.issued for ln in ro.lines for lp in ln.parts):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"{code} isn't waiting to be picked for this job")
    lot = ctx.session.world.inventory.get((ro.store_id, code))
    if lot is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "that part isn't stocked here")
    # An empty bin is empty: none of what the system counted there is on the shelf. (Taking off
    # just one would let the same bin be picked again.) The count task that follows finds the truth.
    missing = max(1, lot.on_hand)
    try:
        ctx.session.arc.ingest(
            Event(
                type=EventType.PICK_SHORT,
                store_id=ro.store_id,
                t=ctx.session.world.clock.t,
                source="user",
                payload={"part_no": code, "missing": missing, "ro_id": ro.id, "by": ctx.persona.name},
            )
        )
    except EventError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    return _job(ctx.session.world, ro)
