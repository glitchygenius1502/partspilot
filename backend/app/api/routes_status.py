"""The customer's status page (opened from a text): their car, the work, when it'll be ready, and
the texts that need an answer.

Built for the customer on purpose, field by field: nothing internal (costs, technicians, other
customers, drafts, risk scores) is in it, only what the service team already told them or would.
"""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, status

from app.api.deps import Ctx
from app.domain.base import ApiModel
from app.domain.governance import MessageIntent
from app.domain.models import LineStatus, Minute, RepairOrder, Role, ROStatus
from app.engine.comms import PART_NAMES
from app.engine.reservations import reserved_for_line
from app.sim.world import World

router = APIRouter(prefix="/api", tags=["status"])

Step = Literal["received", "working", "parts", "ready"]
LineState = Literal["done", "in_progress", "planned", "needs_ok", "declined", "waiting_part"]


class StatusLine(ApiModel):
    id: str
    description: str
    state: LineState
    found_today: bool


class StatusMessage(ApiModel):
    id: str
    intent: MessageIntent
    body: str
    options: list[str]
    status: Literal["delivered", "replied"]
    reply: str | None
    reply_index: int | None
    sent_at: Minute | None


class CustomerStatus(ApiModel):
    ro_id: str
    ro_number: str
    first_name: str
    language: str
    vehicle: str
    store_name: str
    store_phone: str
    status: ROStatus
    step: Step
    clock: Minute
    promise_time: Minute
    expected_ready: Minute | None
    late: bool
    reason: Literal["waiting_part", "needs_ok"] | None
    reason_part: str | None  # in the customer's language
    reason_eta: Minute | None
    lines: list[StatusLine]
    messages: list[StatusMessage]
    loaner: bool
    rescheduled_to: Minute | None


def _line_state(ro: RepairOrder, status_: LineStatus, authorized: bool, op: str) -> LineState:
    if op in ro.declined:
        return "declined"
    if not authorized:
        return "needs_ok"
    if status_ == LineStatus.DONE or ro.status == ROStatus.DONE:
        return "done"
    if status_ == LineStatus.WAITING_ON_PARTS:
        return "waiting_part"
    if status_ == LineStatus.IN_PROGRESS:
        return "in_progress"
    return "planned"


def _view(w: World, ro: RepairOrder) -> CustomerStatus:
    customer = w.customers[ro.customer_id]
    lang = customer.language if customer.language in PART_NAMES else "en"
    store = w.stores[ro.store_id]
    messages = sorted(
        (m for m in w.messages.values() if m.ro_id == ro.id and m.status in ("delivered", "replied")),
        key=lambda m: (m.sent_at or m.created_at, m.id),
    )
    lines = [
        StatusLine(
            id=ln.id,
            description=ln.description,
            state=_line_state(ro, ln.status, ln.authorized, ln.op_code),
            found_today=ln.added_mid_repair,
        )
        for ln in ro.lines
    ]
    # What's holding it up, in the customer's words: a part on its way, or their own OK.
    reason: Literal["waiting_part", "needs_ok"] | None = None
    part_name: str | None = None
    eta: Minute | None = None
    if any(ln.state == "needs_ok" for ln in lines):
        reason = "needs_ok"
    elif ro.status == ROStatus.WAITING_ON_PARTS:
        # The part that's actually missing (not on the shelf for this job), latest to arrive first.
        missing = [
            (w.inbound.get(lp.inbound_id) if lp.inbound_id else None, lp)
            for ln in ro.lines
            if ln.status == LineStatus.WAITING_ON_PARTS
            for lp in ln.parts
            if not lp.issued and reserved_for_line(w, ro.id, ln.id, lp.part_no) < lp.qty
        ]
        if missing:
            inbound, lp = max(missing, key=lambda m: m[0].eta_p80 if m[0] is not None else 10**6)
            reason = "waiting_part"
            part_name = PART_NAMES[lang].get(lp.part_class) or w.parts[lp.part_no].description.lower()
            eta = inbound.eta_p80 if inbound is not None else None
    quoted = next((m.ready_by for m in reversed(messages) if m.ready_by is not None), None)
    if ro.status == ROStatus.DONE:
        expected: Minute | None = ro.completed_at
    elif ro.rescheduled_to is not None:
        expected = ro.rescheduled_to
    elif ro.status == ROStatus.WAITING_ON_PARTS and ro.resume_at is None:
        expected = quoted  # not back on the lift yet: what we told them is the best we know
    else:
        expected = ro.end if ro.end is not None else quoted
    step: Step = (
        "ready"
        if ro.status == ROStatus.DONE
        else "parts"
        if ro.status == ROStatus.WAITING_ON_PARTS
        else "working"
        if ro.status == ROStatus.IN_PROGRESS
        else "received"
    )
    return CustomerStatus(
        ro_id=ro.id,
        ro_number=ro.number,
        first_name=customer.first_name,
        language=lang,
        vehicle=ro.vehicle_label,
        store_name=store.name,
        store_phone=store.phone,
        status=ro.status,
        step=step,
        clock=w.clock.t,
        promise_time=ro.promise_time,
        expected_ready=expected,
        late=expected is not None and expected > ro.promise_time and ro.rescheduled_to is None,
        reason=reason,
        reason_part=part_name,
        reason_eta=eta,
        lines=lines,
        messages=[
            StatusMessage(
                id=m.id,
                intent=m.intent,
                body=m.body,
                options=m.options,
                status=m.status,
                reply=m.reply,
                reply_index=m.reply_index,
                sent_at=m.sent_at,
            )
            for m in messages
        ],
        loaner=ro.loaner,
        rescheduled_to=ro.rescheduled_to,
    )


@router.get("/status", response_model=CustomerStatus)
async def my_status(ctx: Ctx) -> CustomerStatus:
    if ctx.persona.role != Role.CUSTOMER or not ctx.persona.ro_number:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "the status page is for the customer")
    ro = ctx.session.world.ro_by_number(ctx.persona.ro_number)
    if ro is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "we couldn't find your repair order")
    return _view(ctx.session.world, ro)
