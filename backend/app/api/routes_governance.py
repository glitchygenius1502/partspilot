"""Governance: the action inbox, store policies, the audit log, notifications, customer messages, counts."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, Query, status
from pydantic import BaseModel, Field

from app.api.deps import Ctx, SessionContext
from app.api.routes_plan import draft_replan
from app.domain.base import ApiModel
from app.domain.events import Event, EventType
from app.domain.governance import (
    ChainCheck,
    CustomerMessage,
    DispatchRules,
    MessageIntent,
    Notification,
    PolicyRule,
    ShelfCheck,
    StorePolicy,
)
from app.domain.models import Action, ActionStatus, ActionType, AuditEntry, AutonomyTier, PolicyDecision, Role
from app.engine.audit import verify
from app.engine.policy import DEFAULT_RULES, TIER_LABEL, decide
from app.sim.governance_handlers import undo_blocker
from app.sim.handlers import EventError

router = APIRouter(prefix="/api", tags=["governance"])

STAFF = {Role.SERVICE_MANAGER, Role.ADVISOR, Role.PARTS_MANAGER}
MANAGERS = {Role.SERVICE_MANAGER, Role.PARTS_MANAGER}
DECIDERS: dict[ActionType, set[Role]] = {
    ActionType.TRANSFER_REQUEST: STAFF,
    ActionType.VENDOR_PO: STAFF,
    ActionType.SCHEDULE_COMMIT: {Role.SERVICE_MANAGER, Role.ADVISOR},
    ActionType.CUSTOMER_MSG: {Role.SERVICE_MANAGER, Role.ADVISOR},
    ActionType.VERIFY_PICK: MANAGERS,
}


def _forbid(why: str) -> HTTPException:
    return HTTPException(status.HTTP_403_FORBIDDEN, why)


def _own_store(ctx: SessionContext, store_id: str, roles: set[Role], what: str) -> None:
    if ctx.persona.role not in roles or ctx.persona.store_id != store_id:
        raise _forbid(f"{ctx.persona.title} at {ctx.persona.store_id} can't {what} for {store_id}")


def _ingest(ctx: SessionContext, event: Event) -> None:
    try:
        ctx.session.arc.ingest(event)
    except EventError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc


# --- Action inbox -------------------------------------------------------------------------------


@router.get("/stores/{store_id}/actions", response_model=list[Action])
async def list_actions(
    store_id: str, ctx: Ctx, state: Literal["open", "all"] = "all", limit: int = Query(100, ge=1, le=500)
) -> list[Action]:
    _own_store(ctx, store_id, STAFF, "see the action inbox")
    w = ctx.session.world
    items = [a for a in w.actions.values() if a.store_id == store_id]
    for a in items:
        if a.reversible and a.status == ActionStatus.EXECUTED:
            a.undo_note = undo_blocker(w, a, w.clock.t)
    if state == "open":
        items = [a for a in items if a.status == ActionStatus.PENDING_APPROVAL]
    return sorted(items, key=lambda a: (a.decided_at or a.created_at, a.id), reverse=True)[:limit]


class DecideIn(BaseModel):
    decision: Literal["approve", "reject"]
    note: str = Field("", max_length=280)
    body: str | None = Field(None, max_length=640)  # an edited customer message


def authorized_action(ctx: SessionContext, action_id: str) -> Action:
    """The action, if this person may decide it (role and own store)."""
    action = ctx.session.world.actions.get(action_id)
    if action is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown action")
    _own_store(ctx, action.store_id, DECIDERS[action.type], f"decide {action.type.value.replace('_', ' ')}s")
    return action


_action = authorized_action


def decide_as(
    ctx: SessionContext,
    action_id: str,
    decision: Literal["approve", "reject"],
    note: str = "",
    body: str | None = None,
    by: str | None = None,
) -> Action:
    """Approve or reject, as the signed-in person. The button and a spoken confirm both come here;
    `by` only labels how they decided (for example "Maya Chen (by voice)")."""
    action = authorized_action(ctx, action_id)
    payload: dict[str, object] = {"action_id": action.id, "decision": decision, "by": by or ctx.persona.name}
    if note:
        payload["note"] = note
    if body is not None:
        payload["body"] = body
    _ingest(
        ctx,
        Event(
            type=EventType.ACTION_DECIDED,
            store_id=action.store_id,
            t=ctx.session.world.clock.t,
            source="user",
            payload=payload,
        ),
    )
    return action


@router.post("/actions/{action_id}/decision", response_model=Action)
async def decide_action(action_id: str, body: DecideIn, ctx: Ctx) -> Action:
    if body.decision == "approve":
        authorized_action(ctx, action_id)  # who may decide is checked before any re-planning
        if await ctx.session.dispatcher.refresh(action_id) == "changed":
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "The day changed, so the dispatcher updated this re-plan. "
                "Review the new version and approve again.",
            )
    return decide_as(ctx, action_id, body.decision, body.note, body.body)


@router.post("/actions/{action_id}/undo", response_model=Action)
async def undo_action(action_id: str, ctx: Ctx) -> Action:
    action = _action(ctx, action_id)
    _ingest(
        ctx,
        Event(
            type=EventType.ACTION_UNDONE,
            store_id=action.store_id,
            t=ctx.session.world.clock.t,
            source="user",
            payload={"action_id": action.id, "by": ctx.persona.name},
        ),
    )
    return action


# --- Policies -----------------------------------------------------------------------------------


class TierInfo(ApiModel):
    tier: AutonomyTier
    label: str
    summary: str


class PolicyView(ApiModel):
    policy: StorePolicy
    tiers: list[TierInfo]
    defaults: list[PolicyRule]
    can_edit: bool


TIERS = [
    TierInfo(
        tier=AutonomyTier.ADVISE,
        label=TIER_LABEL[AutonomyTier.ADVISE],
        summary="PartsPilot flags risks and recommends. People do everything.",
    ),
    TierInfo(
        tier=AutonomyTier.ASSIST,
        label=TIER_LABEL[AutonomyTier.ASSIST],
        summary="PartsPilot drafts transfers, orders and texts for one-click approval. Shelf counts run on "
        "their own.",
    ),
    TierInfo(
        tier=AutonomyTier.AUTO,
        label=TIER_LABEL[AutonomyTier.AUTO],
        summary="PartsPilot runs actions that fit your rules and asks about the rest. Customer texts "
        "still wait for a person unless a rule allows them.",
    ),
]


@router.get("/stores/{store_id}/policy", response_model=PolicyView)
async def get_policy(store_id: str, ctx: Ctx) -> PolicyView:
    w = ctx.session.world
    if store_id not in w.policies:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown store")
    if ctx.persona.role not in STAFF:
        raise _forbid("only store staff can see autonomy policies")
    can_edit = ctx.persona.role in MANAGERS and ctx.persona.store_id == store_id
    return PolicyView(policy=w.policies[store_id], tiers=TIERS, defaults=DEFAULT_RULES, can_edit=can_edit)


class PolicyIn(BaseModel):
    tier: AutonomyTier
    rules: list[PolicyRule] = Field(max_length=24)
    dispatch: DispatchRules | None = None  # omitted: keep the dispatcher's current guardrails


@router.put("/stores/{store_id}/policy", response_model=PolicyView)
async def put_policy(store_id: str, body: PolicyIn, ctx: Ctx) -> PolicyView:
    _own_store(ctx, store_id, MANAGERS, "change autonomy policy")
    _ingest(
        ctx,
        Event(
            type=EventType.POLICY_UPDATED,
            store_id=store_id,
            t=ctx.session.world.clock.t,
            source="user",
            payload={"policy": body.model_dump(mode="json"), "by": ctx.persona.name},
        ),
    )
    return await get_policy(store_id, ctx)


class TrialAction(BaseModel):
    type: ActionType
    cost: float = Field(0, ge=0, le=100_000)
    distance_km: float | None = Field(None, ge=0, le=2_000)
    same_group: bool = True
    changes: int = Field(0, ge=0, le=100)
    customer_visible: int = Field(0, ge=0, le=100)
    proposed_by: Literal["PartsPilot", "Dispatcher agent"] = "PartsPilot"


class TrialIn(BaseModel):
    policy: PolicyIn
    action: TrialAction


@router.post("/stores/{store_id}/policy/trial", response_model=PolicyDecision)
async def trial(store_id: str, body: TrialIn, ctx: Ctx) -> PolicyDecision:
    """Try a draft policy on a made-up action before saving it. Changes nothing."""
    if store_id not in ctx.session.world.policies:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown store")
    if ctx.persona.role not in STAFF:
        raise _forbid("only store staff can see autonomy policies")
    current = ctx.session.world.policies[store_id]
    draft = StorePolicy(
        store_id=store_id,
        tier=body.policy.tier,
        rules=body.policy.rules,
        dispatch=body.policy.dispatch or current.dispatch,
    )
    action = Action(id="trial", store_id=store_id, summary="trial", created_at=0, **body.action.model_dump())
    return decide(draft, action)


# --- Audit --------------------------------------------------------------------------------------


class AuditPage(ApiModel):
    entries: list[AuditEntry]
    total: int
    check: ChainCheck


@router.get("/audit", response_model=AuditPage)
async def audit_log(
    ctx: Ctx, store_id: str | None = None, ro_id: str | None = None, limit: int = Query(200, ge=1, le=1000)
) -> AuditPage:
    if ctx.persona.role not in STAFF:
        raise _forbid("only store staff can read the audit log")
    w = ctx.session.world
    rows = [
        e
        for e in w.audit
        if (store_id is None or e.store_id in (store_id, None)) and (ro_id is None or e.ro_id == ro_id)
    ]
    return AuditPage(entries=list(reversed(rows))[:limit], total=len(rows), check=verify(w))


class TamperOut(ApiModel):
    seq: int
    tampered: bool
    check: ChainCheck


@router.post("/audit/{seq}/tamper", response_model=TamperOut)
async def tamper(seq: int, ctx: Ctx) -> TamperOut:
    """Demo control: quietly edit one entry (or put it back) to show the chain catches it."""
    if ctx.persona.role not in MANAGERS:
        raise _forbid("only managers can run the tamper test")
    w = ctx.session.world
    entry = next((e for e in w.audit if e.seq == seq), None)
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown audit entry")
    original = w.audit_originals.pop(seq, None)
    if original is None:
        w.audit_originals[seq] = entry.summary
        entry.summary = entry.summary + " (edited)"
    else:
        entry.summary = original
    return TamperOut(seq=seq, tampered=seq in w.audit_originals, check=verify(w))


# --- Notifications ------------------------------------------------------------------------------


@router.get("/stores/{store_id}/notifications", response_model=list[Notification])
async def notifications(store_id: str, ctx: Ctx, limit: int = Query(50, ge=1, le=300)) -> list[Notification]:
    _own_store(ctx, store_id, STAFF, "read notifications")
    return [n for n in ctx.session.world.notifications if n.store_id == store_id][:limit]


class ReadIn(BaseModel):
    ids: list[str] = Field(default_factory=list, max_length=300)
    all: bool = False


@router.post("/stores/{store_id}/notifications/read", response_model=int)
async def mark_read(store_id: str, body: ReadIn, ctx: Ctx) -> int:
    _own_store(ctx, store_id, STAFF, "read notifications")
    wanted = set(body.ids)
    count = 0
    for n in ctx.session.world.notifications:
        if n.store_id == store_id and not n.read and (body.all or n.id in wanted):
            n.read = True
            count += 1
    return count


# --- Customer messages --------------------------------------------------------------------------


def _can_see_ro(ctx: SessionContext, ro_store: str, ro_number: str) -> bool:
    if ctx.persona.role == Role.CUSTOMER:
        return ctx.persona.ro_number == ro_number
    return ctx.persona.role in STAFF | {Role.TECHNICIAN}


@router.get("/ros/{ro_id}/messages", response_model=list[CustomerMessage])
async def ro_messages(ro_id: str, ctx: Ctx) -> list[CustomerMessage]:
    w = ctx.session.world
    ro = w.repair_orders.get(ro_id)
    if ro is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown repair order")
    if not _can_see_ro(ctx, ro.store_id, ro.number):
        raise _forbid("that repair order isn't yours")
    rows = [m for m in w.messages.values() if m.ro_id == ro.id and m.status != "discarded"]
    if ctx.persona.role == Role.CUSTOMER:
        rows = [m for m in rows if m.status != "draft"]
    return sorted(rows, key=lambda m: (m.sent_at or m.created_at, m.id))


class ReplyIn(BaseModel):
    option: int = Field(ge=0, le=5)


@router.post("/messages/{message_id}/reply", response_model=CustomerMessage)
async def reply(message_id: str, body: ReplyIn, ctx: Ctx) -> CustomerMessage:
    """The customer's reply. Store staff can also play the customer's side from the SMS preview."""
    w = ctx.session.world
    msg = w.messages.get(message_id)
    if msg is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown message")
    customer = ctx.persona.role == Role.CUSTOMER and ctx.persona.ro_number == msg.ro_number
    staff = ctx.persona.role in STAFF and ctx.persona.store_id == msg.store_id
    if not (customer or staff):
        raise _forbid("that message isn't yours to answer")
    _ingest(
        ctx,
        Event(
            type=EventType.CUSTOMER_REPLIED,
            store_id=msg.store_id,
            t=w.clock.t,
            source="user" if customer else "sim",
            payload={
                "message_id": msg.id,
                "option": body.option,
                "by": msg.first_name if customer else f"{msg.first_name} (simulated)",
            },
        ),
    )
    if msg.intent == MessageIntent.DELAY and body.option in (1, 2):  # a loaner or a later pickup
        choice = "took a loaner car" if body.option == 1 else "moved the pickup to tomorrow"
        await draft_replan(ctx, msg.store_id, f"The customer on RO {msg.ro_number} {choice}.")
    return msg


class LineAuthorization(ApiModel):
    ro_id: str
    line_id: str
    approved: bool


class AuthorizationIn(BaseModel):
    approved: bool
    how: Literal["by phone", "in person", "by email"] = "by phone"


@router.post("/ros/{ro_id}/lines/{line_id}/authorization", response_model=LineAuthorization)
async def record_authorization(
    ro_id: str, line_id: str, body: AuthorizationIn, ctx: Ctx
) -> LineAuthorization:
    """The customer answered outside the text thread; the advisor records it."""
    w = ctx.session.world
    ro = w.repair_orders.get(ro_id)
    if ro is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown repair order")
    _own_store(ctx, ro.store_id, {Role.SERVICE_MANAGER, Role.ADVISOR}, "record customer approvals")
    _ingest(
        ctx,
        Event(
            type=EventType.AUTHORIZATION_RECORDED,
            store_id=ro.store_id,
            t=w.clock.t,
            source="user",
            payload={
                "ro_id": ro.id,
                "line_id": line_id,
                "approved": body.approved,
                "how": body.how,
                "by": ctx.persona.name,
            },
        ),
    )
    return LineAuthorization(ro_id=ro.id, line_id=line_id, approved=body.approved)


# --- Shelf counts -------------------------------------------------------------------------------


@router.get("/stores/{store_id}/shelf-checks", response_model=list[ShelfCheck])
async def shelf_checks(store_id: str, ctx: Ctx) -> list[ShelfCheck]:
    _own_store(ctx, store_id, STAFF, "see count tasks")
    rows = [c for c in ctx.session.world.shelf_checks.values() if c.store_id == store_id]
    return sorted(rows, key=lambda c: (c.status != "open", -c.requested_at))


class CountIn(BaseModel):
    found: int = Field(ge=0, le=9999)


@router.post("/shelf-checks/{check_id}/count", response_model=ShelfCheck)
async def count(check_id: str, body: CountIn, ctx: Ctx) -> ShelfCheck:
    w = ctx.session.world
    check = w.shelf_checks.get(check_id)
    if check is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown count task")
    _own_store(ctx, check.store_id, STAFF, "record counts")
    _ingest(
        ctx,
        Event(
            type=EventType.COUNT_VERIFIED,
            store_id=check.store_id,
            t=w.clock.t,
            source="user",
            payload={"check_id": check.id, "found": body.found, "by": ctx.persona.name},
        ),
    )
    return check
