"""The Agents panel: each of PartsPilot's agents, what it watches, what this store's policy lets
it do, and what it did lately (with reasons and undo)."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, HTTPException, status

from app.api.deps import Ctx
from app.domain.base import ApiModel
from app.domain.governance import StorePolicy
from app.domain.models import Action, ActionStatus, ActionType, AutonomyTier, Minute, PolicyMode, Role
from app.engine.policy import DISPATCHER
from app.sim.world import World
from app.time_fmt import clock

router = APIRouter(prefix="/api", tags=["agents"])
OFFICE = {Role.SERVICE_MANAGER, Role.ADVISOR, Role.PARTS_MANAGER}
RECENT = 5

AgentId = Literal["parts", "dispatcher", "comms", "count", "stores"]
AgentState = Literal["watching", "working", "paused", "suggesting", "off"]


class AgentActivity(ApiModel):
    t: Minute
    summary: str
    status: str
    reason: str = ""
    action_id: str | None = None
    ro_id: str | None = None
    can_undo: bool = False


class AgentProfile(ApiModel):
    id: AgentId
    name: str
    does: str
    watches: str
    may: str  # under this store's policy, right now
    state: AgentState
    state_label: str
    done: int  # actions that ran today
    waiting: int  # drafts waiting for a person
    last_look: str = ""
    recent: list[AgentActivity]


class AgentsView(ApiModel):
    store_id: str
    tier: AutonomyTier
    agents: list[AgentProfile]


def _belongs(a: Action, agent: AgentId) -> bool:
    match agent:
        case "dispatcher":
            return a.type == ActionType.SCHEDULE_COMMIT and a.proposed_by == DISPATCHER
        case "parts":
            return a.type in (ActionType.TRANSFER_REQUEST, ActionType.VENDOR_PO) and a.proposed_by.startswith(
                "PartsPilot"
            )
        case "comms":
            return a.type == ActionType.CUSTOMER_MSG and a.proposed_by == "PartsPilot"
        case "count":
            return a.type == ActionType.VERIFY_PICK
    return False


def _activity(a: Action) -> AgentActivity:
    reason = a.result if a.status != ActionStatus.PENDING_APPROVAL else (a.policy.reason if a.policy else "")
    return AgentActivity(
        t=a.decided_at if a.decided_at is not None else a.created_at,
        summary=a.summary,
        status=a.status.value,
        reason=reason or a.rationale,
        action_id=a.id,
        ro_id=a.ro_id,
        can_undo=a.reversible and a.status == ActionStatus.EXECUTED,
    )


def _auto_rules(policy: StorePolicy, types: set[ActionType]) -> list[str]:
    return [r.note or r.id for r in policy.rules if r.mode == PolicyMode.AUTO and r.action_type in types]


def _blocks(policy: StorePolicy, types: set[ActionType]) -> list[str]:
    return [r.note or r.id for r in policy.rules if r.mode == PolicyMode.BLOCK and r.action_type in types]


def _may_parts(policy: StorePolicy) -> str:
    kinds = {ActionType.TRANSFER_REQUEST, ActionType.VENDOR_PO}
    if policy.tier == AutonomyTier.ADVISE:
        text = "Recommends the best source on each repair order; drafts nothing."
    elif policy.tier == AutonomyTier.ASSIST:
        text = "Drafts transfers and orders for one-click approval."
    else:
        rules = _auto_rules(policy, kinds)
        text = (
            f"Runs {'; '.join(r[0].lower() + r[1:] for r in rules)}; asks about the rest."
            if rules
            else ("Asks about every transfer and order (no auto rules).")
        )
    blocks = _blocks(policy, kinds)
    return text + (f" Never: {'; '.join(blocks)}." if blocks else "")


def _may_dispatcher(policy: StorePolicy) -> str:
    d = policy.dispatch
    if policy.tier == AutonomyTier.ADVISE or d.mode == "off":
        return "Off. The schedule changes only when a person re-plans."
    if d.mode == "suggest":
        return "Drafts a re-plan for approval whenever the day changes."
    waiters = " and never delays someone waiting in the lounge without asking" if d.protect_waiters else ""
    quiet = (
        f" After a person changes the schedule it asks first for {d.quiet_minutes} min."
        if d.quiet_minutes
        else ""
    )
    return (
        f"Moves up to {d.max_moves} jobs on its own when no customer would notice{waiters}; anything "
        f"else becomes a card.{quiet}"
    )


def _may_comms(policy: StorePolicy) -> str:
    rules = _auto_rules(policy, {ActionType.CUSTOMER_MSG})
    if policy.tier == AutonomyTier.AUTO and rules:
        return f"Sends texts your rules allow ({'; '.join(rules)}); drafts the rest for a person."
    if policy.tier == AutonomyTier.ADVISE:
        return "Suggests what to tell the customer; drafts nothing."
    return "Drafts every customer text in their language; a person always sends it."


def _may_count(policy: StorePolicy) -> str:
    if policy.tier == AutonomyTier.ADVISE:
        return "Flags bins it doesn't trust; asks for nothing."
    return "Asks the parts counter to count a bin before a job depends on it."


def _state(policy: StorePolicy, agent: AgentId, dispatcher_state: str) -> tuple[AgentState, str]:
    if agent == "dispatcher":
        if dispatcher_state == "off":
            return "off", "Off"
        if policy.dispatch.mode == "suggest":
            return "suggesting", "Suggesting"
        if dispatcher_state == "paused":
            return "paused", "Paused while you review a plan"
        if dispatcher_state == "working":
            return "working", "Re-planning…"
        return "watching", "Watching"
    if policy.tier == AutonomyTier.ADVISE and agent != "stores":
        return "suggesting", "Advising"
    return "watching", "Watching"


def _store_agents(world: World, store_id: str) -> tuple[list[AgentActivity], int]:
    """The other stores' agents answering our transfer requests (and ours answering theirs)."""
    rows: list[AgentActivity] = []
    for x in world.transfers.values():
        if store_id not in (x.to_store, x.from_store):
            continue
        for m in x.messages:
            if m.actor != "agent" or m.kind not in ("accept", "counter", "decline"):
                continue
            rows.append(
                AgentActivity(
                    t=m.t,
                    summary=f"{m.author}: {m.text}",
                    status=m.kind,
                    reason=f"RO {x.ro_number} · {x.description}",
                    ro_id=x.ro_id,
                )
            )
    rows.sort(key=lambda r: -r.t)
    return rows[:RECENT], len(rows)


@router.get("/stores/{store_id}/agents", response_model=AgentsView)
async def agents(store_id: str, ctx: Ctx) -> AgentsView:
    w = ctx.session.world
    if store_id not in w.stores:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "unknown store")
    if ctx.persona.role not in OFFICE:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "the agents panel is for office staff")
    policy = w.policies[store_id]
    dispatcher = ctx.session.dispatcher
    mine = sorted(
        (a for a in w.actions.values() if a.store_id == store_id),
        key=lambda a: -(a.decided_at if a.decided_at is not None else a.created_at),
    )
    looks = [lk for lk in dispatcher.looks if lk.store_id == store_id]
    last = looks[-1] if looks else None
    last_look = (
        f"Last looked at {clock(last.t)}: {last.reason or last.outcome.replace('_', ' ')}" if last else ""
    )
    spec: list[tuple[AgentId, str, str, str, str]] = [
        (
            "parts",
            "Parts agent",
            "Catches parts shortages before the job stalls and sources them: shelf, sister store, "
            "network or vendor.",
            "Every booking, write-up, pick and supplier ETA.",
            _may_parts(policy),
        ),
        (
            "dispatcher",
            "Dispatcher agent",
            "Keeps today's schedule right as the shop changes: re-plans bays and techs, fills idle time "
            "with backlog.",
            "Walk-ins, no-shows, techs out, late parts, empty bins and work found on the lift.",
            _may_dispatcher(policy),
        ),
        (
            "comms",
            "Comms agent",
            "Writes the customer's text in their language: delays, extra work to approve, ready for pickup.",
            "Delays a customer would feel and findings that need their yes.",
            _may_comms(policy),
        ),
        (
            "count",
            "Count agent",
            "Doesn't trust a bin it hasn't seen counted lately when a job depends on it.",
            "Bins with stale counts or a history of corrections.",
            _may_count(policy),
        ),
    ]
    cards: list[AgentProfile] = []
    for agent_id, name, does, watches, may in spec:
        acts = [a for a in mine if _belongs(a, agent_id)]
        state, label = _state(policy, agent_id, dispatcher.status(store_id))
        cards.append(
            AgentProfile(
                id=agent_id,
                name=name,
                does=does,
                watches=watches,
                may=may,
                state=state,
                state_label=label,
                done=sum(1 for a in acts if a.status == ActionStatus.EXECUTED),
                waiting=sum(1 for a in acts if a.status == ActionStatus.PENDING_APPROVAL),
                last_look=last_look if agent_id == "dispatcher" else "",
                recent=[_activity(a) for a in acts[:RECENT]],
            )
        )
    others = ", ".join(s.short_name for s in w.group_stores(w.stores[store_id].group_id) if s.id != store_id)
    rows, total = _store_agents(w, store_id)
    cards.append(
        AgentProfile(
            id="stores",
            name="Store agents",
            does=f"{others}: each store's agent protects its own day first, then shares what it can spare.",
            watches="Transfer requests between the group's stores.",
            may="Accepts, counters or declines a request; a parts manager signs off on anything unusual.",
            state="watching",
            state_label="Watching",
            done=total,
            waiting=0,
            recent=rows,
        )
    )
    return AgentsView(store_id=store_id, tier=policy.tier, agents=cards)
