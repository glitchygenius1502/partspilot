"""The agent's tools: thin, authorized wrappers over the engines.

Every tool checks the signed-in persona (never anything the model says about who is asking),
returns compact data with no customer names, phone numbers or message bodies, and hands UI cards
back on a side channel the model never sees. Tools that would change the shop only prepare a card:
approval is not a tool, and a person's click is the only thing that executes.
"""

from __future__ import annotations

import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any, Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field, ValidationError

from app.api.routes_intake import make_quote
from app.data.catalog import OP_CODES
from app.domain.agent import (
    ActionCard,
    AgentCard,
    BookingCard,
    ConfirmLineCard,
    LotUpdateCard,
    NavigateCard,
    PlanCard,
)
from app.domain.governance import MessageIntent
from app.domain.insight import Checkpoint
from app.domain.intake import QuoteIn
from app.domain.lot import LotUpdateIn
from app.domain.models import (
    Action,
    ActionStatus,
    PolicyMode,
    RepairOrder,
    RiskLevel,
    Role,
    ROStatus,
)
from app.engine import lot as lot_engine
from app.engine.actions import OPEN, message_action, open_action, sourcing_action
from app.engine.atp import on_hand
from app.engine.audit import record
from app.engine.detector import evaluate_ro
from app.engine.fitment import bom_for, interchangeable
from app.engine.impact import delay_impact
from app.engine.kpi import compute
from app.engine.logistics import road_km
from app.engine.optimizer.planner import PlanError, make_plan
from app.engine.optimizer.run import replan_async
from app.engine.optimizer.whatif import WhatIfError, evaluate
from app.engine.policy import decide
from app.engine.sourcing import find_sources, shareable, visible_to
from app.money import rupees
from app.security import PERSONAS, Persona
from app.sim.world import World
from app.time_fmt import clock

StoreId = Literal["downtown", "northgate", "westside"]
STAFF = {Role.SERVICE_MANAGER, Role.ADVISOR, Role.PARTS_MANAGER}
FLOOR = STAFF | {Role.TECHNICIAN}
PLANNERS = {Role.SERVICE_MANAGER, Role.ADVISOR}
LOT_VIEW = {Role.LOT_ASSOCIATE, Role.SERVICE_MANAGER, Role.ADVISOR, Role.PARTS_MANAGER}
LOT_LOG = {Role.LOT_ASSOCIATE, Role.SERVICE_MANAGER, Role.ADVISOR}
GROUP = {"downtown", "northgate", "westside"}
FORBIDDEN_KEYS = {
    "customer",
    "customer_label",
    "first_name",
    "last_name",
    "phone",
    "email",
    "contact",
    "body",
}


class ToolError(ValueError):
    """The request can't be served (unknown RO, not allowed): told to the model as an error."""


@dataclass
class ToolContext:
    world: World
    persona: Persona
    session: Any  # app.sessions.Session (runner for pausing the clock)


@dataclass
class ToolResult:
    data: dict[str, Any]
    summary: str
    cards: list[AgentCard] = field(default_factory=list)


Handler = Callable[[ToolContext, Any], Awaitable[ToolResult]]


@dataclass
class Tool:
    name: str
    label: str  # what the UI shows while it runs ("Checking the radar")
    description: str
    args: type[BaseModel]
    run: Handler
    roles: set[Role]

    def schema(self) -> dict[str, Any]:
        return _clean_schema(self.args.model_json_schema())


def _clean_schema(node: Any) -> Any:
    """Plain JSON schema the model APIs accept: no titles, no null unions, no defaults."""
    if isinstance(node, dict):
        if "anyOf" in node:
            options = [o for o in node["anyOf"] if o.get("type") != "null"]
            if len(options) == 1:
                merged = {**{k: v for k, v in node.items() if k != "anyOf"}, **options[0]}
                return _clean_schema(merged)
        return {k: _clean_schema(v) for k, v in node.items() if k not in ("title", "default")}
    if isinstance(node, list):
        return [_clean_schema(v) for v in node]
    return node


def customer_names(world: World) -> re.Pattern[str] | None:
    """Customer first and last names as whole words, minus anyone who is also staff (so "Sam" the
    advisor stays "Sam"). Cached per world and number of customers."""
    key = (world.uid, len(world.customers))
    if _NAMES.get("key") != key:
        staff = {n for p in PERSONAS.values() for n in p.name.split()} | {
            n for t in world.technicians.values() for n in t.name.split()
        }
        names = {c.first_name for c in world.customers.values()} | {
            c.last_name for c in world.contacts.values() if c.last_name
        }
        names = {n for n in names if len(n) > 1 and n not in staff}
        _NAMES["key"] = key
        _NAMES["re"] = (
            re.compile(r"\b(" + "|".join(map(re.escape, sorted(names, key=len, reverse=True))) + r")\b")
            if names
            else None
        )
    pattern: re.Pattern[str] | None = _NAMES["re"]
    return pattern


_NAMES: dict[str, Any] = {}


def scrub(value: Any, names: re.Pattern[str] | None = None) -> Any:
    """Last line of defence: drop fields that could carry customer identity, and replace customer
    names inside free text with "the customer"."""
    if isinstance(value, dict):
        return {k: scrub(v, names) for k, v in value.items() if k not in FORBIDDEN_KEYS}
    if isinstance(value, list):
        return [scrub(v, names) for v in value]
    if isinstance(value, str) and names is not None:
        return names.sub("the customer", value)
    return value


# --- authorization helpers -------------------------------------------------------------------


def _need(ctx: ToolContext, roles: set[Role], what: str) -> None:
    if ctx.persona.role not in roles:
        raise ToolError(f"a {ctx.persona.title.lower()} can't {what}")


def _store(ctx: ToolContext, store_id: str | None, own: bool = False) -> str:
    sid = store_id or ctx.persona.store_id
    if sid not in ctx.world.stores:
        raise ToolError(f"unknown store '{sid}'")
    if own and sid != ctx.persona.store_id:
        raise ToolError(f"that has to be done by {ctx.world.stores[sid].short_name}'s own staff")
    if ctx.persona.role == Role.TECHNICIAN and sid != ctx.persona.store_id:
        raise ToolError("technicians see their own store only")
    if sid not in GROUP:
        raise ToolError("that store is a network partner; only its shared stock is visible")
    return sid


def _ro(ctx: ToolContext, number: str) -> RepairOrder:
    number = str(number).strip().upper().removeprefix("RO").strip()
    ro = ctx.world.ro_by_number(number)
    if ro is None:
        raise ToolError(f"there's no RO {number} today")
    _store(ctx, ro.store_id)
    return ro


def _vehicle(ctx: ToolContext, ro: RepairOrder) -> str:
    v = ctx.world.vehicles.get(ro.vehicle_vin)
    return f"{v.year} {v.make} {v.model}" if v else ro.vehicle_label


def _tech(ctx: ToolContext, tech_id: str | None) -> str | None:
    t = ctx.world.technicians.get(tech_id or "")
    return t.name if t else None


def _bay(ctx: ToolContext, bay_id: str | None) -> str | None:
    b = ctx.world.bays.get(bay_id or "")
    return b.name if b else None


# --- args --------------------------------------------------------------------------------------


class StoreArgs(BaseModel):
    store_id: StoreId | None = Field(None, description="Store id; leave out for the user's own store.")


class RoArgs(BaseModel):
    ro_number: str = Field(description="Repair order number, e.g. 4485.")


class SourcesArgs(BaseModel):
    ro_number: str = Field(description="Repair order number, e.g. 4485.")
    part_no: str | None = Field(None, description="Part number; leave out for the RO's first missing part.")


class WhatIfArgs(BaseModel):
    ro_number: str = Field(description="Repair order number.")
    option_id: str = Field(description="An option_id returned by find_sources.")


class ProposeSourcingArgs(BaseModel):
    ro_number: str = Field(description="Repair order number.")
    option_id: str | None = Field(
        None, description="An option_id from find_sources; leave out for the recommended one."
    )
    part_no: str | None = Field(None, description="Part number if the RO is missing more than one part.")


class DraftMessageArgs(BaseModel):
    ro_number: str = Field(description="Repair order number.")
    intent: Literal["delay", "back_on_track", "ready"] = Field(
        description="delay: the car will be late; back_on_track: parts arrived, on time again; "
        "ready: ready for pickup."
    )


class ReportIssueArgs(BaseModel):
    ro_number: str = Field(description="Repair order the technician is working on.")
    description: str = Field(max_length=300, description="What the technician found, in their words.")
    op_code: str | None = Field(None, description="Operation code if known (e.g. WATER-PUMP).")


class BriefingArgs(BaseModel):
    kind: Literal["morning", "end_of_day"] = Field("morning", description="Which briefing.")


View = Literal["control_tower", "inbox", "repair_order", "parts_desk", "impact", "policies", "audit"]


class NavigateArgs(BaseModel):
    view: View = Field(description="Where to take the user.")
    ro_number: str | None = Field(None, description="For view=repair_order: which RO to open.")
    store_id: StoreId | None = Field(None, description="Which store to show; leave out for the user's own.")


class QuoteVisitArgs(BaseModel):
    model: str = Field(min_length=2, max_length=40, description="Vehicle model, e.g. Camry, RAV4 hybrid.")
    year: int = Field(ge=2010, le=2027, description="Model year, e.g. 2019.")
    concern: str = Field(max_length=280, description="What the customer wants or hears, in their words.")
    waiter: bool = Field(True, description="True if the customer waits at the store; false for a drop-off.")


class FindVehicleArgs(BaseModel):
    query: str = Field(
        min_length=2,
        max_length=80,
        description="Stock number (U2404), VIN digits, or words like 'white RAV4 2021'.",
    )


class LotUpdateArgs(BaseModel):
    stock_no: str = Field(min_length=5, max_length=8, description="Stock number, e.g. U2404 or N1102.")
    findings: str = Field(
        "", max_length=280, description="What the car needs, in the associate's words (empty if just seen)."
    )
    zone: Literal["A", "B"] | None = Field(None, description="If it moved: zone A (new) or B (used).")
    row: int | None = Field(None, ge=1, le=9, description="If it moved: the row.")
    spot: int | None = Field(None, ge=1, le=20, description="If it moved: the spot.")
    hold: bool | None = Field(
        None, description="True to put the car on hold (sold, paperwork or damage review), False to lift it."
    )


class PartArgs(BaseModel):
    part_no: str = Field(min_length=5, max_length=20, description="Part number, e.g. 04465-06135.")


class NoArgs(BaseModel):
    pass


# --- handlers ------------------------------------------------------------------------------------


def _risk_rows(ctx: ToolContext, store_id: str, limit: int = 8) -> list[dict[str, Any]]:
    order = {RiskLevel.RED: 0, RiskLevel.AMBER: 1, RiskLevel.GREEN: 2}
    risks = [r for r in ctx.world.risks.values() if r.store_id == store_id and r.level != RiskLevel.GREEN]
    risks.sort(key=lambda r: (order[r.level], -r.cost_of_delay))
    rows = []
    for r in risks[:limit]:
        ro = ctx.world.repair_orders[r.ro_id]
        rows.append(
            {
                "ro": ro.number,
                "level": "critical" if r.level == RiskLevel.RED else "at risk",
                "headline": r.headline,
                "reasons": [x.text for x in r.reasons][:3],
                "needed_by": clock(r.need_by) if r.need_by is not None else None,
                "delay_if_nothing_changes_min": r.expected_delay_minutes,
                "gross_profit_at_stake": round(r.cost_of_delay),
                "caught_at": r.checkpoint.value.replace("_", " "),
                "vehicle": _vehicle(ctx, ro),
                "stalled": r.stalled,
            }
        )
    return rows


async def list_at_risk(ctx: ToolContext, a: StoreArgs) -> ToolResult:
    sid = _store(ctx, a.store_id)
    rows = _risk_rows(ctx, sid)
    name = ctx.world.stores[sid].short_name
    return ToolResult(
        {"store": name, "shop_time": clock(ctx.world.clock.t), "at_risk": rows},
        f"{len(rows)} at risk at {name}",
    )


async def explain_ro(ctx: ToolContext, a: RoArgs) -> ToolResult:
    ro = _ro(ctx, a.ro_number)
    w = ctx.world
    stored = w.risks.get(ro.id)
    fresh = evaluate_ro(w, ro, w.clock.t, stored.checkpoint if stored else Checkpoint.MONITOR)
    lines = []
    for line in ro.lines:
        parts = [
            {
                "part_no": pc.part_no,
                "part": pc.description,
                "qty": pc.qty,
                "status": pc.coverage,
                "eta": clock(pc.eta_p50) if pc.eta_p50 else None,
                "bin": pc.bin,
            }
            for pc in fresh.parts
            if pc.line_id == line.id
        ]
        lines.append(
            {
                "work": line.description,
                "op_code": line.op_code,
                "hours": line.flat_rate_hours,
                "status": line.status.value,
                "customer_approved": line.authorized,
                "parts": parts,
            }
        )
    in_flight = [
        f"Transfer from {w.stores[x.from_store].short_name}: {x.status.value.replace('_', ' ')}, "
        f"ready by {clock(x.ready_p80)}"
        for x in w.transfers.values()
        if x.ro_id == ro.id and x.status.value in ("requested", "pending_approval", "approved", "dispatched")
    ]
    in_flight += [
        f"Order from {po.vendor_name}, ETA {clock(w.inbound[po.inbound_id].eta_p50)}"
        for po in w.purchase_orders.values()
        if po.ro_id == ro.id
        and w.inbound.get(po.inbound_id) is not None
        and w.inbound[po.inbound_id].status in ("ordered", "in_transit")
    ]
    pending = [a_.summary for a_ in w.actions.values() if a_.ro_id == ro.id and a_.status in OPEN]
    history = [
        f"{clock(e.t)} {e.text}" for e in w.timelines.get(ro.id, []) if e.kind not in ("message", "booking")
    ][-6:]
    data = {
        "ro": ro.number,
        "store": w.stores[ro.store_id].short_name,
        "status": ro.status.value.replace("_", " "),
        "vehicle": _vehicle(ctx, ro),
        "customer_waiting": ro.waiter,
        "pay": ro.pay_type.value,
        "technician": _tech(ctx, ro.tech_id),
        "bay": _bay(ctx, ro.bay_id),
        "start": clock(ro.start) if ro.start is not None else None,
        "finish": clock(ro.end) if ro.end is not None else None,
        "promised": clock(ro.promise_time),
        "on_the_lift": ro.pinned,
        "risk": None
        if stored is None or stored.level == RiskLevel.GREEN
        else {
            "level": stored.level.value,
            "headline": stored.headline,
            "reasons": [x.text for x in stored.reasons],
        },
        "lines": lines,
        "in_flight": in_flight,
        "waiting_for_approval": pending,
        "recent": history,
        "declined_work": ro.declined,
    }
    return ToolResult(data, f"RO {ro.number}: {data['status']}")


def _short_part(ctx: ToolContext, ro: RepairOrder, part_no: str | None) -> tuple[str, str]:
    risk = evaluate_ro(ctx.world, ro, ctx.world.clock.t, Checkpoint.MONITOR)
    for pc in risk.parts:
        if (part_no is None and pc.coverage == "short") or pc.part_no == part_no:
            return pc.line_id, pc.part_no
    raise ToolError(f"RO {ro.number} isn't missing {'that part' if part_no else 'any parts'}")


async def find_sources_tool(ctx: ToolContext, a: SourcesArgs) -> ToolResult:
    ro = _ro(ctx, a.ro_number)
    line_id, part_no = _short_part(ctx, ro, a.part_no)
    res = find_sources(ctx.world, ro, line_id, part_no, ctx.world.clock.t)
    options = [
        {
            "option_id": o.id,
            "source": o.source_name,
            "kind": o.kind.value.replace("_", " "),
            "method": o.method,
            "qty": o.qty,
            "ready_by": clock(o.ready_p80),
            "landed_cost": round(o.landed_cost, 2),
            "net_value": round(o.net_value),
            "allowed": o.allowed,
            "why_not": o.blocked_reason,
            "recommended": o.id == res.recommended_id,
        }
        for o in res.options[:6]
    ]
    return ToolResult(
        {
            "ro": ro.number,
            "part_no": part_no,
            "part": res.description,
            "summary": res.summary,
            "already_in_flight": res.in_flight,
            "options": options,
        },
        f"{len(options)} sources for {res.description.lower()}",
    )


async def what_if_tool(ctx: ToolContext, a: WhatIfArgs) -> ToolResult:
    ro = _ro(ctx, a.ro_number)
    m = re.search(r":([0-9A-Z-]+)$", a.option_id)
    part_no = m.group(1) if m else None
    line_id, part_no = _short_part(ctx, ro, part_no)
    try:
        r = await evaluate(ctx.world, ro, line_id, part_no, a.option_id)
    except WhatIfError as exc:
        raise ToolError(str(exc)) from exc
    return ToolResult(
        {
            "summary": r.summary,
            "rupees_vs_recommended": r.delta,
            "late_minutes_recommended": r.base_lateness,
            "late_minutes_with_this": r.forced_lateness,
        },
        r.summary[:80],
    )


async def propose_plan(ctx: ToolContext, a: StoreArgs) -> ToolResult:
    _need(ctx, PLANNERS, "re-plan the day")
    sid = _store(ctx, a.store_id, own=True)
    w = ctx.world
    if ctx.session.runner.running:
        ctx.session.runner.pause("reviewing a plan")
    base = w.version
    problem, sol = await replan_async(w, sid, w.clock.t)
    try:
        plan = make_plan(w, problem, sol)
    except PlanError as exc:
        raise ToolError(str(exc)) from exc
    plan.base_version = base
    changes = [{"ro": c.ro_number, "change": c.kind.replace("_", " "), "note": c.note} for c in plan.diff][:8]
    moves = len([c for c in plan.diff if c.kind != "source"])
    data = {
        "headline": plan.headline,
        "changes": changes,
        "before": plan.before.model_dump(),
        "after": plan.after.model_dump(),
        "next_step": "The plan is on screen; the user applies or discards it there.",
    }
    return ToolResult(
        data,
        plan.headline[:80],
        [PlanCard(plan_id=plan.id, store_id=sid, headline=plan.headline, changes=moves)],
    )


async def quote_visit(ctx: ToolContext, a: QuoteVisitArgs) -> ToolResult:
    _need(ctx, PLANNERS, "book visits")
    sid = _store(ctx, None, own=True)
    try:
        q = make_quote(ctx, sid, QuoteIn(model=a.model, year=a.year, concern=a.concern, waiter=a.waiter))
    except HTTPException as exc:
        raise ToolError(str(exc.detail)) from exc
    data: dict[str, Any] = {
        "vehicle": q.vehicle_label,
        "work": q.matched,
        "parts": [
            f"{p.description}: {p.source}"
            + (f", ready {clock(p.ready)}" if p.ready and p.status != "on_shelf" else "")
            for ln in q.lines
            for p in ln.parts
        ],
        "options": [
            {
                "option": o.label,
                "start": clock(o.start),
                "ready_by": clock(o.promise),
                "tech": o.tech_name,
                "bay": o.bay_name,
                "note": o.note,
            }
            for o in q.options
        ],
        "warnings": q.warnings,
    }
    if not q.options:
        return ToolResult({**data, "next_step": "No slot today; say so plainly."}, "no slot today")
    best = q.options[0]
    label = (
        f"Book the {q.vehicle_label} for {clock(best.start)} with {best.tech_name.split()[0]}, "
        f"ready by {clock(best.promise)}"
    )
    data["next_step"] = (
        f"Read back the first option ({label.lower()}) and ask them to confirm; the quote is on screen."
    )
    return ToolResult(data, label[:80], [BookingCard(quote=q, option_id=best.id, label=label)])


def _lot_store(ctx: ToolContext) -> str:
    sid = ctx.persona.store_id
    if not ctx.world.lot:
        raise ToolError("this store has no lot inventory in the demo")
    return sid


def _car_row(c: Any) -> dict[str, Any]:
    return {
        "stock_no": c.stock_no,
        "car": f"{c.label}, {c.color}" if c.color else c.label,
        "where": c.place,
        "stage": c.stage.replace("_", " "),
        "seen": "today" if c.seen_days_ago == 0 else f"{c.seen_days_ago} days ago",
        "recon": c.recon_note or None,
        "vin_last_8": c.vin[-8:],
    }


async def find_vehicle(ctx: ToolContext, a: FindVehicleArgs) -> ToolResult:
    _need(ctx, LOT_VIEW, "look up lot inventory")
    _lot_store(ctx)
    found = lot_engine.find(ctx.world, a.query)
    if not found:
        return ToolResult(
            {"found": [], "note": "Nothing on the lot matches; try the stock number."}, "not found"
        )
    return ToolResult({"found": [_car_row(c) for c in found]}, f"{found[0].stock_no} at {found[0].place}")


async def log_lot_update(ctx: ToolContext, a: LotUpdateArgs) -> ToolResult:
    _need(ctx, LOT_LOG, "log lot updates")
    sid = _lot_store(ctx)
    stock = lot_engine.stock_number(a.stock_no) or a.stock_no.upper()
    unit = ctx.world.lot.get(stock)
    if unit is None:
        raise ToolError(f"there's no stock number {a.stock_no} on this lot; call find_vehicle")
    ops, cosmetic = lot_engine.read_findings(a.findings)
    move = ""
    if a.zone and a.row and a.spot:
        to = f"{a.zone}{a.row}-{a.spot:02d}"
        if to != unit.place:
            move = f"{unit.place} → {to}"
    work = [OP_CODES[o].description for o in ops]
    bits = (
        ([f"{', '.join(w.lower() for w in work)} as recon work"] if work else [])
        + ([f"{', '.join(cosmetic)} for the body shop"] if cosmetic else [])
        + ([f"moved to {move.split(' → ')[1]}"] if move else [])
        + (["on hold"] if a.hold is True else ["hold lifted"] if a.hold is False else [])
    )
    readback = f"Log {stock}: {'; '.join(bits)}" if bits else f"Log {stock} as seen at {unit.place}"
    update = LotUpdateIn(
        stock_no=stock, zone=a.zone, row=a.row, spot=a.spot, findings=a.findings, ops=ops, hold=a.hold
    )
    card = LotUpdateCard(
        store_id=sid,
        stock_no=stock,
        label=f"{unit.label} · {unit.color} · {unit.place}",
        update=update,
        work=work,
        cosmetic=cosmetic,
        move=move,
        readback=readback,
    )
    data = {
        "status": "prepared, NOT logged yet: nothing changes until the user confirms on screen or out loud",
        "readback": readback,
        "car": f"{unit.label}, {unit.color}, at {unit.place}",
        "would_add": work,
        "body_shop": cosmetic,
        "move": move or None,
        "next_step": f"Read back: '{readback}', and ask them to confirm. It's on screen too.",
    }
    return ToolResult(data, readback[:80], [card])


async def network_stock(ctx: ToolContext, a: PartArgs) -> ToolResult:
    """Who has a part (as this store may see the network), and the jobs here waiting on it."""
    _need(ctx, STAFF, "look up network stock")
    w = ctx.world
    code = a.part_no.strip().upper()
    if code not in w.parts:
        raise ToolError(f"{a.part_no} isn't a part number in the catalog")
    own = ctx.persona.store_id
    here = w.stores[own]
    stores: list[dict[str, Any]] = []
    for store in w.stores.values():
        if store.id != own and not visible_to(w, store.id, own):
            continue
        stores.append(
            {
                "store": store.short_name,
                "km": 0 if store.id == own else round(road_km(store, here)),
                "on_hand": sum(on_hand(w, store.id, n) for n in interchangeable(w, code)),
                "can_share": 0 if store.id == own else sum(q for _, q in shareable(w, store.id, code)),
            }
        )
    stores.sort(key=lambda r: int(r["km"]))
    waiting = [
        r.ro_number
        for r in w.risks.values()
        if r.store_id == own
        and any(
            pc.part_no == code
            and (pc.coverage == "short" or (pc.coverage == "inbound" and pc.p_not_ready >= 0.5))
            for pc in r.parts
        )
    ]
    data = {
        "part": w.parts[code].description,
        "part_no": code,
        "stores": stores,
        "jobs_waiting_here": waiting,
        "next_step": (
            f"Transfers and orders start from the repair order: open RO {waiting[0]} to source it."
            if waiting
            else "No job here is waiting on it; transfers and orders start from the RO that needs the part."
        ),
    }
    return ToolResult(data, f"{code}: {len(stores)} stores")


async def lot_summary(ctx: ToolContext, _a: NoArgs) -> ToolResult:
    _need(ctx, LOT_VIEW, "see the lot")
    sid = _lot_store(ctx)
    v = lot_engine.view(ctx.world, sid)
    s = v.summary
    recon = [c for c in v.cars if c.stage in ("needs_recon", "recon_queued", "in_recon", "waiting_parts")]
    return ToolResult(
        {
            "cars": s.total,
            "by_stage": s.by_stage,
            "not_seen_7_days": [_car_row(c) for c in s.not_seen],
            "in_recon": [_car_row(c) for c in sorted(recon, key=lambda c: -c.days_on_lot)[:5]],
            "average_days_in_recon": s.recon_days,
            "recon_queue_cost_per_day": s.holding_cost_per_day,
        },
        f"{s.total} cars, {len(s.not_seen)} not seen in a week",
    )


def _confirmable(ctx: ToolContext, action: Action) -> Action:
    """Register a chat-prepared action. It never runs on its own, whatever the store's tier:
    the card's button (a person's click) is the confirmation."""
    w = ctx.world
    action.policy = decide(w.policies[action.store_id], action)
    w.actions[action.id] = action
    record(
        w,
        w.clock.t,
        "PartsPilot (chat)",
        "action.proposed",
        action.summary,
        store_id=action.store_id,
        rationale=f"Prepared in chat for {ctx.persona.name}.",
        ro_id=action.ro_id,
        action_id=action.id,
        data=action.executes,
    )
    if action.policy.mode == PolicyMode.BLOCK:
        action.status, action.result = ActionStatus.BLOCKED, action.policy.reason
        return action
    action.status = ActionStatus.PENDING_APPROVAL
    action.policy = action.policy.model_copy(
        update={
            "mode": PolicyMode.APPROVE,
            "reason": f"Prepared in chat for {ctx.persona.name}: confirm it here. ({action.policy.reason})",
        }
    )
    return action


async def propose_sourcing(ctx: ToolContext, a: ProposeSourcingArgs) -> ToolResult:
    _need(ctx, STAFF, "source parts")
    ro = _ro(ctx, a.ro_number)
    _store(ctx, ro.store_id, own=True)
    m = re.search(r":([0-9A-Z-]+)$", a.option_id or "")
    line_id, part_no = _short_part(ctx, ro, a.part_no or (m.group(1) if m else None))
    w = ctx.world
    action = sourcing_action(
        w, ro, line_id, part_no, w.clock.t, option_id=a.option_id, by="PartsPilot (chat)"
    )
    if action is None:
        raise ToolError("that source can't supply it; call find_sources for current options")
    existing = open_action(w, action.dedupe_key)
    if existing is not None:
        return ToolResult(
            {"status": "already waiting for approval", "action": existing.summary},
            "existing draft",
            [ActionCard(action=existing)],
        )
    action.proposed_by = "PartsPilot (chat)"
    action = _confirmable(ctx, action)
    if action.status == ActionStatus.BLOCKED:
        return ToolResult(
            {"status": "blocked by policy", "reason": action.result},
            "blocked by policy",
            [ActionCard(action=action)],
        )
    return ToolResult(
        {
            "status": "prepared; the user must confirm it on screen",
            "action": action.summary,
            "cost": action.cost,
        },
        action.summary[:80],
        [ActionCard(action=action)],
    )


def _eta(ctx: ToolContext, ro: RepairOrder) -> tuple[str, str | None, int, int | None]:
    """(what's missing, its part class, when it arrives, when the car is ready), honestly estimated:
    the part in flight (or the best source) and the work still to do after it."""
    w = ctx.world
    risk = evaluate_ro(w, ro, w.clock.t, Checkpoint.MONITOR)
    short = next((pc for pc in risk.parts if pc.coverage in ("short", "inbound")), None)
    if short is None:
        return "", None, w.clock.t, ro.end
    line = next(ln for ln in ro.lines if ln.id == short.line_id)
    res = find_sources(w, ro, short.line_id, short.part_no, w.clock.t)
    flight = next(
        (
            x
            for x in w.transfers.values()
            if x.ro_id == ro.id
            and x.line_id == short.line_id
            and x.status.value in ("approved", "dispatched", "pending_approval")
        ),
        None,
    )
    arrives = (
        flight.ready_p80
        if flight
        else short.eta_p80
        if short.eta_p80
        else next((o.ready_p80 for o in res.options if o.id == res.recommended_id), None)
    )
    if arrives is None:
        return short.description, short.part_class, w.clock.t, None
    return short.description, short.part_class, arrives, delay_impact(w, ro, line, arrives, w.clock.t).finish


async def draft_message(ctx: ToolContext, a: DraftMessageArgs) -> ToolResult:
    _need(ctx, PLANNERS, "text customers")
    ro = _ro(ctx, a.ro_number)
    _store(ctx, ro.store_id, own=True)
    w = ctx.world
    if ro.status in (ROStatus.NO_SHOW, ROStatus.CANCELLED) or (
        ro.status == ROStatus.DONE and a.intent != "ready"
    ):
        raise ToolError(f"RO {ro.number} is {ro.status.value.replace('_', ' ')}")
    intent = MessageIntent(a.intent)
    extra: dict[str, Any] = {}
    if a.intent == "delay":
        part, part_class, arrives, ready = _eta(ctx, ro)
        late_plan = not part and not ro.is_flex and ro.end is not None and ro.end > ro.promise_time
        if late_plan:
            ready = ro.end  # not a part: the day's plan finishes it after the promise (the text says so)
            extra = {"ready": ready}
        elif not part or ready is None:
            raise ToolError(
                f"RO {ro.number} isn't waiting on a part with a known arrival, and it's on time; "
                "there's nothing to tell the customer yet"
            )
        elif ready <= ro.promise_time:
            raise ToolError(
                f"RO {ro.number} still looks ready by {clock(ready)}, before its "
                f"{clock(ro.promise_time)} promise, so a delay text would be wrong"
            )
        else:
            extra = {"part_class": part_class, "part_desc": part, "arrives": arrives, "ready": ready}
        summary = (
            f"Tell the customer of RO {ro.number} it will be ready by {clock(ready or ro.promise_time)} "
            f"(promised {clock(ro.promise_time)})"
        )
    elif a.intent == "ready":
        if ro.status != ROStatus.DONE:
            raise ToolError(f"RO {ro.number} isn't finished yet ({ro.status.value.replace('_', ' ')})")
        summary = f"Tell the customer RO {ro.number} is ready for pickup"
    else:
        _part, _cls, _arr, ready = _eta(ctx, ro)
        if _part:
            raise ToolError(f"RO {ro.number} is still waiting on {_part.lower()}")
        extra = {"ready": ready or ro.end or ro.promise_time}
        summary = f"Tell the customer RO {ro.number} is back on schedule"
    action = message_action(w, ro, intent, w.clock.t, summary, "Drafted in chat.", **extra)
    action.dedupe_key = f"chat-msg:{a.intent}:{ro.id}:{w.clock.t}"
    action = _confirmable(ctx, action)
    lang = action.preview_lang or "en"
    return ToolResult(
        {
            "status": "drafted; the user reviews and sends it on screen",
            "language": lang,
            "says_ready_by": clock(extra["ready"]) if extra.get("ready") else None,
        },
        f"draft text ({lang})",
        [ActionCard(action=action)],
    )


KEYWORDS: list[tuple[str, tuple[str, ...]]] = [
    ("WATER-PUMP", ("water pump", "coolant leak", "leaking coolant", "bomba de agua", "वॉटर पंप")),
    ("THERMOSTAT", ("thermostat", "termostato", "थर्मोस्टेट")),
    ("BRK-F-PR", ("front brake", "front rotor", "rotors", "frenos delanteros", "ब्रेक")),
    ("BRK-R-PR", ("rear brake", "frenos traseros")),
    ("BATT-12V", ("battery", "batería", "बैटरी")),
    ("ALTERNATOR", ("alternator", "alternador")),
    ("CAB-FLT", ("cabin filter", "filtro de cabina")),
    ("WIPER", ("wiper", "limpiaparabrisas", "वाइपर")),
    ("TPMS", ("tire pressure sensor", "tpms")),
    ("STRUT-F", ("strut", "shock", "amortiguador")),
    ("WHL-BRG", ("wheel bearing", "rodamiento")),
]


async def report_issue(ctx: ToolContext, a: ReportIssueArgs) -> ToolResult:
    _need(ctx, FLOOR - {Role.PARTS_MANAGER}, "add work to a repair order")
    ro = _ro(ctx, a.ro_number)
    _store(ctx, ro.store_id, own=True)
    if ctx.persona.role == Role.TECHNICIAN and ro.tech_id != ctx.persona.technician_id:
        raise ToolError(f"RO {ro.number} isn't one of your jobs")
    if ro.status not in (
        ROStatus.CHECKED_IN,
        ROStatus.IN_PROGRESS,
        ROStatus.WAITING_ON_PARTS,
        ROStatus.SCHEDULED,
    ):
        raise ToolError(f"RO {ro.number} is {ro.status.value.replace('_', ' ')}")
    code = (a.op_code or "").upper()
    if code not in OP_CODES:
        text = a.description.lower()
        code = next((c for c, words in KEYWORDS if c in OP_CODES and any(wd in text for wd in words)), "")
    if not code:
        raise ToolError("couldn't tell which operation that is; ask which part failed")
    if any(ln.op_code == code for ln in ro.lines):
        raise ToolError(f"RO {ro.number} already has {OP_CODES[code].description.lower()}")
    vehicle = ctx.world.vehicles[ro.vehicle_vin]
    parts = [
        f"{lp.qty} × {ctx.world.parts[lp.part_no].description} ({lp.part_no})"
        for lp in bom_for(ctx.world, code, vehicle)
    ]
    card = ConfirmLineCard(
        ro_id=ro.id,
        ro_number=ro.number,
        op_code=code,
        description=OP_CODES[code].description,
        note=a.description[:200],
        parts=parts,
    )
    return ToolResult(
        {
            "status": "ready to add once the user confirms on screen",
            "work": card.description,
            "op_code": code,
            "parts": parts,
        },
        f"{code} on RO {ro.number}",
        [card],
    )


async def get_kpis(ctx: ToolContext, a: StoreArgs) -> ToolResult:
    sid = _store(ctx, a.store_id)
    k = compute(ctx.world, sid)
    ros = ctx.world.ros_for(sid)
    data = {
        "store": ctx.world.stores[sid].short_name,
        "shop_time": clock(ctx.world.clock.t),
        "so_far": {
            "jobs_done": k.jobs_done,
            "flagged_hours": k.flagged_hours,
            "labor_gross_profit": k.labor_gross_profit,
            "promises_kept": f"{k.promises_kept} of {k.promises_due}",
            "idle_tech_hours": k.idle_tech_hours,
            "stalls": k.stalls,
            "shortages_seen": k.shortages,
            "caught_before_the_bay": k.caught_early,
            "median_minutes_to_source": k.median_time_to_source,
        },
        "now": {
            "open_jobs": sum(1 for r in ros if r.status.value in ("scheduled", "checked_in", "in_progress")),
            "waiting_on_parts": sum(1 for r in ros if r.status == ROStatus.WAITING_ON_PARTS),
            "at_risk": len(_risk_rows(ctx, sid, 99)),
        },
    }
    return ToolResult(data, f"{k.jobs_done} done, {k.promises_kept}/{k.promises_due} promises kept")


async def get_impact(ctx: ToolContext, _a: NoArgs) -> ToolResult:
    from app.sim.montecarlo import REPORT

    if not REPORT.exists():
        raise ToolError("the many-days report hasn't been generated")
    r = json.loads(REPORT.read_text())
    d, base, pilot = r["delta"], r["policies"]["reactive"], r["policies"]["partspilot"]
    data = {
        "days_simulated": r["days"],
        "extra_labor_gross_profit_per_day": round(d["labor_gross_profit"]["mean"]),
        "ci95_per_day": [round(x) for x in d["labor_gross_profit"]["ci95"]],
        "per_store_per_year": r.get("annual_labor_gp", {}).get("mean"),
        "promises_kept": {
            "today_way": round(base["promise_kept_rate"]["mean"] * 100),
            "with_partspilot": round(pilot["promise_kept_rate"]["mean"] * 100),
        },
        "stalls_per_day": {"today_way": base["stalls"]["mean"], "with_partspilot": pilot["stalls"]["mean"]},
        "idle_tech_hours_per_day": {
            "today_way": base["idle_tech_hours"]["mean"],
            "with_partspilot": pilot["idle_tech_hours"]["mean"],
        },
        "extra_freight_per_day": round(d["expedite_freight"]["mean"]),
        "method": "Same synthetic day run twice (today's way vs PartsPilot), paired, 100 seeds.",
    }
    return ToolResult(data, f"+{rupees(data['extra_labor_gross_profit_per_day'])}/day over {r['days']} days")


async def get_briefing(ctx: ToolContext, a: BriefingArgs) -> ToolResult:
    from app.agent.briefing import build

    b = build(ctx.world, ctx.persona.store_id, a.kind)
    return ToolResult(
        {"title": b.title, "headline": b.headline, "items": [i.text for i in b.items]}, b.headline[:80]
    )


async def list_pending(ctx: ToolContext, a: StoreArgs) -> ToolResult:
    _need(ctx, STAFF, "see the approval inbox")
    sid = _store(ctx, a.store_id, own=True)
    rows = [
        {
            "what": x.summary,
            "type": x.type.value.replace("_", " "),
            "why_it_waits": x.policy.reason if x.policy else "",
        }
        for x in ctx.world.actions.values()
        if x.store_id == sid and x.status == ActionStatus.PENDING_APPROVAL
    ]
    return ToolResult({"waiting": rows}, f"{len(rows)} waiting for approval")


async def get_policy(ctx: ToolContext, a: StoreArgs) -> ToolResult:
    sid = _store(ctx, a.store_id)
    p = ctx.world.policies[sid]
    rules = [
        {
            "for": r.action_type.value.replace("_", " "),
            "mode": r.mode.value,
            "max_cost": r.max_cost,
            "max_km": r.max_distance_km,
            "group_only": r.group_only,
            "max_changes": r.max_changes,
        }
        for r in p.rules
    ]
    d = p.dispatch
    dispatcher = {
        "mode": d.mode,
        "moves_it_may_make_on_its_own": d.max_moves,
        "never_delays_a_waiting_customer_without_asking": d.protect_waiters,
        "asks_first_for_minutes_after_a_person_changes_the_schedule": d.quiet_minutes,
        "note": "Re-plans a customer would notice always wait for a person; backlog fills aren't moves.",
    }
    return ToolResult(
        {
            "store": ctx.world.stores[sid].short_name,
            "autonomy": p.tier.value,
            "rules": rules,
            "dispatcher": dispatcher,
        },
        f"{p.tier.value} mode",
    )


PATHS = {
    "control_tower": "/app/control-tower",
    "inbox": "/app/control-tower?tab=inbox",
    "parts_desk": "/app/parts-desk",
    "impact": "/app/impact",
    "policies": "/app/policies",
    "audit": "/app/audit",
}


async def navigate(ctx: ToolContext, a: NavigateArgs) -> ToolResult:
    if a.view == "repair_order":
        if not a.ro_number:
            raise ToolError("which RO?")
        ro = _ro(ctx, a.ro_number)
        card = NavigateCard(
            to=f"/app/control-tower?ro={ro.id}", label=f"RO {ro.number}", store_id=ro.store_id
        )
    else:
        sid = _store(ctx, a.store_id) if a.store_id else None
        card = NavigateCard(to=PATHS[a.view], label=a.view.replace("_", " ").title(), store_id=sid)
    return ToolResult({"status": f"opened {card.label}"}, f"→ {card.label}", [card])


async def get_board(ctx: ToolContext, a: StoreArgs) -> ToolResult:
    sid = _store(ctx, a.store_id)
    w = ctx.world
    now = w.clock.t
    techs = []
    for t in w.technicians_for(sid):
        jobs = sorted(
            (
                r
                for r in w.ros_for(sid)
                if r.tech_id == t.id
                and r.start is not None
                and r.end is not None
                and r.status.value in ("scheduled", "checked_in", "in_progress")
            ),
            key=lambda r: r.start or 0,
        )
        current = next((r for r in jobs if r.status == ROStatus.IN_PROGRESS), None)
        upcoming = [r for r in jobs if r.status != ROStatus.IN_PROGRESS and (r.start or 0) >= now]
        cursor, gaps = (current.end if current and current.end else now), []
        for r in upcoming:
            if (r.start or 0) - cursor >= 30:
                gaps.append(f"{clock(cursor)}–{clock(r.start or 0)}")
            cursor = max(cursor, r.end or cursor)
        if t.shift.end - cursor >= 30 and t.available:
            gaps.append(f"{clock(cursor)}–{clock(t.shift.end)}")
        techs.append(
            {
                "tech": t.name,
                "available": t.available,
                "now": f"RO {current.number} until {clock(current.end or now)}" if current else "free",
                "next": f"RO {upcoming[0].number} at {clock(upcoming[0].start or now)}" if upcoming else None,
                "idle_windows": gaps[:3],
            }
        )
    stuck = [
        f"RO {r.number} on {_bay(ctx, r.bay_id)}"
        for r in w.ros_for(sid)
        if r.status == ROStatus.WAITING_ON_PARTS and r.pinned
    ]
    backlog = sum(1 for r in w.ros_for(sid) if r.is_flex and r.start is None)
    return ToolResult(
        {
            "store": w.stores[sid].short_name,
            "shop_time": clock(now),
            "technicians": techs,
            "cars_stuck_on_lifts": stuck,
            "backlog_jobs_unscheduled": backlog,
        },
        f"{len(techs)} technicians",
    )


TOOLS: dict[str, Tool] = {
    t.name: t
    for t in [
        Tool(
            "list_at_risk_ros",
            "Checking the shortage radar",
            "Repair orders at risk of a parts shortage today, worst first, with the reasons and rupees at "
            "stake.",
            StoreArgs,
            list_at_risk,
            FLOOR,
        ),
        Tool(
            "explain_ro",
            "Reading the repair order",
            "Everything about one repair order: work, each part's status, risk reasons, transfers or "
            "orders in flight.",
            RoArgs,
            explain_ro,
            FLOOR,
        ),
        Tool(
            "find_sources",
            "Comparing sources",
            "Ranked ways to get an RO's missing part (sister stores, partner stores, vendors, OEM) with "
            "ready times, cost and net value. Works from just the RO number: it finds the missing part "
            "itself, so there's no need to look the RO up first. Use for 'where can we get', 'another "
            "source', 'other options'.",
            SourcesArgs,
            find_sources_tool,
            STAFF,
        ),
        Tool(
            "what_if",
            "Re-planning with that choice",
            "Re-plan the day with one sourcing option forced and compare with the recommendation (takes a "
            "few seconds).",
            WhatIfArgs,
            what_if_tool,
            STAFF,
        ),
        Tool(
            "propose_plan",
            "Re-planning the day",
            "Re-plan the rest of the day with the optimizer (reassign techs and bays, pull work forward, "
            "fill idle gaps with backlog, fix the schedule after a stall) and put the plan on screen for "
            "the user to apply. Use for any request to re-plan, reschedule, reorganize or fill gaps.",
            StoreArgs,
            propose_plan,
            PLANNERS,
        ),
        Tool(
            "propose_sourcing",
            "Preparing the order",
            "Prepare a transfer or vendor order for an RO's missing part (the recommended source unless "
            "an option_id is given) and put it on screen for the user to confirm. Works from just the RO "
            "number. Use when the user says to order, request, get or send the part.",
            ProposeSourcingArgs,
            propose_sourcing,
            STAFF,
        ),
        Tool(
            "quote_visit",
            "Checking bays, techs and parts",
            "Quote a walk-in or same-day visit: reads the concern as operations, checks each part (on the "
            "shelf, or when it can be here), and offers slots with a ready-by time. Puts the quote on "
            "screen; the user books it there or by confirming out loud. Use for 'walk-in', 'can you fit "
            "in', 'book a', 'customer waiting for'.",
            QuoteVisitArgs,
            quote_visit,
            PLANNERS,
        ),
        Tool(
            "draft_customer_message",
            "Drafting the text",
            "Draft a text to the customer of an RO in their language; the user reviews and sends it on "
            "screen.",
            DraftMessageArgs,
            draft_message,
            PLANNERS,
        ),
        Tool(
            "report_issue",
            "Matching the finding",
            "A technician found more work on a car: match it to an operation and its parts, ready for the "
            "user to "
            "confirm adding it to the RO.",
            ReportIssueArgs,
            report_issue,
            FLOOR - {Role.PARTS_MANAGER},
        ),
        Tool(
            "get_service_board",
            "Reading the board",
            "Who is working on what, what's next, idle windows ahead, cars stuck on lifts.",
            StoreArgs,
            get_board,
            FLOOR,
        ),
        Tool(
            "get_kpis",
            "Totting up today",
            "Today's numbers so far: jobs done, flagged hours, promises kept, stalls.",
            StoreArgs,
            get_kpis,
            FLOOR,
        ),
        Tool(
            "get_impact",
            "Fetching the impact study",
            "The 100-day simulation: what PartsPilot is worth per day and per year, with confidence "
            "intervals.",
            NoArgs,
            get_impact,
            STAFF,
        ),
        Tool(
            "get_briefing",
            "Writing the briefing",
            "The morning brief or the end-of-day summary for the user's store.",
            BriefingArgs,
            get_briefing,
            FLOOR,
        ),
        Tool(
            "list_pending_actions",
            "Checking the inbox",
            "Actions waiting for the user's store to approve.",
            StoreArgs,
            list_pending,
            STAFF,
        ),
        Tool(
            "get_policy",
            "Reading the policy",
            "The store's autonomy mode and guardrail rules.",
            StoreArgs,
            get_policy,
            STAFF,
        ),
        Tool(
            "navigate", "Opening it", "Open a screen in the app for the user.", NavigateArgs, navigate, FLOOR
        ),
        Tool(
            "find_vehicle",
            "Finding it on the lot",
            "Find a car on the dealer lot by stock number, VIN digits or description: where it's parked, "
            "its stage (for sale, needs recon, in recon) and when it was last seen.",
            FindVehicleArgs,
            find_vehicle,
            LOT_VIEW,
        ),
        Tool(
            "log_lot_update",
            "Preparing the lot update",
            "A car on the lot walk: mark it seen, record a move, and turn what it needs (wipers, cabin "
            "filter, battery, brakes, detail...) into recon work. Puts a card on screen; the user confirms "
            "it there or out loud. Use whenever the user names a stock number with a finding or a spot.",
            LotUpdateArgs,
            log_lot_update,
            LOT_LOG,
        ),
        Tool(
            "network_stock",
            "Checking the network",
            "Who has a part across the dealer group and opt-in partners (what this store may see): on hand "
            "and what each store can share, plus the jobs here waiting on it.",
            PartArgs,
            network_stock,
            STAFF,
        ),
        Tool(
            "lot_summary",
            "Checking the lot",
            "The lot at a glance: cars by stage, cars not seen in 7+ days, the recon queue and what it "
            "costs per day.",
            NoArgs,
            lot_summary,
            LOT_VIEW,
        ),
    ]
}


async def call(ctx: ToolContext, name: str, raw: dict[str, Any]) -> ToolResult:
    tool = TOOLS.get(name)
    if tool is None:
        raise ToolError(f"there's no tool called {name}")
    if ctx.persona.role not in tool.roles:
        raise ToolError(f"a {ctx.persona.title.lower()} can't use {name}")
    try:
        args = tool.args.model_validate(raw or {})
    except ValidationError as exc:
        problems = "; ".join(
            f"{'.'.join(map(str, e['loc'])) or 'args'}: {e['msg']}" for e in exc.errors()[:3]
        )
        raise ToolError(f"invalid arguments ({problems})") from exc
    result = await tool.run(ctx, args)
    result.data = scrub(result.data, customer_names(ctx.world))
    return result
