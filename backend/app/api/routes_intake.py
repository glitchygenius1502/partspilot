"""Walk-in and same-day intake: quote first, then book (the same events ARC would raise)."""

from __future__ import annotations

from typing import Any, Literal, Protocol

from fastapi import APIRouter, HTTPException, status
from pydantic import Field

from app.api.deps import Ctx
from app.data.catalog import PLATFORMS
from app.domain.base import ApiModel
from app.domain.events import Event, EventType
from app.domain.intake import Quote, QuoteIn, QuoteOption
from app.domain.models import Minute, Role
from app.engine.intake import IntakeError, quote
from app.security import Persona
from app.sim.handlers import EventError
from app.time_fmt import clock

router = APIRouter(prefix="/api", tags=["intake"])
INTAKE_ROLES = {Role.SERVICE_MANAGER, Role.ADVISOR}
MAX_QUOTES = 20
FIRST_INTAKE_RO = 5001  # its own number series, so scripted demo bookings never collide


class Seat(Protocol):
    """Who is asking: a signed-in request or the agent acting for that same person."""

    @property
    def session(self) -> Any: ...
    @property
    def persona(self) -> Persona: ...


def _require(ctx: Seat, store_id: str) -> None:
    if store_id not in ctx.session.world.stores:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown store")
    if ctx.persona.role not in INTAKE_ROLES or ctx.persona.store_id != store_id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, f"{ctx.persona.title} can't book visits for {store_id}"
        )


def make_quote(ctx: Seat, store_id: str, body: QuoteIn) -> Quote:
    _require(ctx, store_id)
    w = ctx.session.world
    quotes = ctx.session.quotes
    try:
        q = quote(w, store_id, body, w.next_id("quo"))
    except IntakeError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(exc)) from exc
    quotes[q.id] = q
    while len(quotes) > MAX_QUOTES:
        quotes.pop(next(iter(quotes)))
    return q


class VehicleModel(ApiModel):
    label: str  # e.g. "RAV4 Hybrid"
    model: str  # what to send as QuoteIn.model
    years: list[int]


@router.get("/intake/vehicles", response_model=list[VehicleModel])
async def vehicles(ctx: Ctx) -> list[VehicleModel]:
    """The models this demo's synthetic catalog covers (what a quote can price)."""
    out: dict[str, VehicleModel] = {}
    for p in sorted(PLATFORMS.values(), key=lambda p: -p.popularity):
        label = p.model + (" Hybrid" if p.powertrain == "hybrid" and p.model in ("RAV4",) else "")
        years = list(range(p.year_from, p.year_to + 1))
        if label in out:
            out[label].years = sorted(set(out[label].years) | set(years))
        else:
            out[label] = VehicleModel(label=label, model=label, years=years)
    return sorted(out.values(), key=lambda v: v.label.lower())


@router.post("/stores/{store_id}/intake/quote", response_model=Quote)
async def quote_visit(store_id: str, body: QuoteIn, ctx: Ctx) -> Quote:
    """Which work it is, whether the parts are here, and up to two slots. Changes nothing."""
    return make_quote(ctx, store_id, body)


class BookIn(ApiModel):
    quote_id: str
    option_id: Literal["soonest", "least"]
    # Synthetic demo data only: a first name (and maybe a last) for the board, never contact details.
    customer: str = Field("Walk-in", min_length=1, max_length=40, pattern=r"^[A-Za-z][A-Za-z .'-]*$")
    lang: Literal["en", "es", "hi"] = "en"


class Booked(ApiModel):
    ro_id: str
    ro_number: str
    start: Minute
    promise: Minute
    tech_name: str
    bay_name: str
    summary: str  # what happened, in one sentence
    dispatcher: str = ""  # what the dispatcher did with the rest of the day, if anything


def _hhmm(t: Minute) -> str:
    return f"{t // 60}:{t % 60:02d}"


def _next_number(ctx: Seat) -> str:
    used = {ro.number for ro in ctx.session.world.repair_orders.values()}
    n = FIRST_INTAKE_RO
    while str(n) in used:
        n += 1
    return str(n)


def _current(ctx: Seat, q: Quote, option_id: str) -> QuoteOption:
    """The quoted option, re-checked against the shop as it is now. A slot that moved but still
    keeps the quoted promise is fine; one that would break it is refused with fresh options."""
    w = ctx.session.world
    option = next((o for o in q.options if o.id == option_id), None)
    if option is None:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "that option isn't part of this quote")
    if q.version == w.version and q.created_at == w.clock.t:
        return option  # nothing moved and no time passed: the quote stands as given
    fresh = quote(w, q.store_id, q.request, q.id)
    ctx.session.quotes[q.id] = fresh
    again = next((o for o in fresh.options if o.id == option_id), None)
    if again is not None and again.promise <= option.promise:
        return again
    offer = "; ".join(f"{o.label.lower()} {clock(o.start)} (ready {clock(o.promise)})" for o in fresh.options)
    raise HTTPException(
        status.HTTP_409_CONFLICT,
        f"The day changed since that quote. Now: {offer or 'no room left today'}.",
    )


async def book(ctx: Seat, store_id: str, body: BookIn, by: str | None = None) -> Booked:
    _require(ctx, store_id)
    w = ctx.session.world
    q = ctx.session.quotes.get(body.quote_id)
    if q is None or q.store_id != store_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "that quote has expired; quote it again")
    option = _current(ctx, q, body.option_id)
    number = _next_number(ctx)
    now = w.clock.t
    arrive = max(now, q.request.arrive or now)
    walk_in = arrive <= now + 5
    payload: dict[str, object] = {
        "ro": number,
        "cust": body.customer.strip(),
        "lang": body.lang,
        "veh": [q.platform_id, q.request.year, "", 40_000],
        "ops": [ln.op_code for ln in q.lines],
        "waiter": q.request.waiter,
        "arrive": _hhmm(arrive),
        "promise": _hhmm(option.promise),
        "tech": option.tech_id,
        "bay": option.bay_id,
        "start": _hhmm(option.start),
        "channel": "walk-in" if walk_in else "phone",
        "by": by or ctx.persona.name,
    }
    yielding = [r.id for n in option.bumps if (r := w.ro_by_number(n)) is not None]
    if yielding:
        payload["bump"] = yielding
    if walk_in:
        payload["opened"] = _hhmm(now)
    event = Event(
        type=EventType.WALK_IN if walk_in else EventType.APPOINTMENT_BOOKED,
        store_id=store_id,
        t=now,
        source="user",
        payload=payload,
    )
    try:
        ctx.session.arc.ingest(event)
    except EventError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    ctx.session.quotes.pop(q.id, None)
    ro = w.ro_by_number(number)
    assert ro is not None
    summary = (
        f"Booked RO {number}: {q.vehicle_label}, {option.tech_name} in {option.bay_name} at "
        f"{clock(option.start)}, ready by {clock(option.promise)}."
    )
    dispatcher = ""
    if option.bumps:  # backlog yields: the dispatcher moves it now, under the same guardrails
        look = await ctx.session.dispatcher.look(
            store_id, f"Walk-in RO {number} took the soonest slot ({', '.join(option.bumps)} yield)."
        )
        action = w.actions.get(look.action_id) if look.action_id else None
        if action is not None:
            done = "moved" if look.outcome == "applied" else "drafted a re-plan for approval:"
            dispatcher = f"The dispatcher {done} {action.summary.split(': ', 1)[-1]}."
    return Booked(
        ro_id=ro.id,
        ro_number=number,
        start=option.start,
        promise=option.promise,
        tech_name=option.tech_name,
        bay_name=option.bay_name,
        summary=summary,
        dispatcher=dispatcher,
    )


@router.post("/stores/{store_id}/intake/book", response_model=Booked)
async def book_visit(store_id: str, body: BookIn, ctx: Ctx) -> Booked:
    return await book(ctx, store_id, body)
