"""Actions and the autopilot: what PartsPilot proposes after every event, and how actions run.

Every action carries the ARC event it would execute. Policy decides auto / approve / block.
Auto and approved actions run through the same `ACTION_DECIDED` event, so every path is logged.

Rules the autopilot keeps:
- one open draft per need; a person's "no" (reject, undo) is final for that option, and a store
  that declined a transfer isn't asked again for that job;
- options blocked by policy or that failed to run count as tried: the next-best one is offered;
- drafts leave the inbox on their own when their reason goes away.
"""

from __future__ import annotations

from app.domain.events import Event, EventType
from app.domain.governance import MessageIntent, NoticeKind, Notification
from app.domain.models import (
    Action,
    ActionStatus,
    ActionType,
    AutonomyTier,
    Minute,
    PayType,
    Plan,
    PolicyMode,
    RepairOrder,
    RiskLevel,
    ROStatus,
    SourceKind,
)
from app.domain.sourcing import TransferStatus
from app.engine.audit import record
from app.engine.comms import draft
from app.engine.eligibility import duration_minutes
from app.engine.impact import delay_impact
from app.engine.policy import DISPATCHER, decide
from app.engine.sourcing import find_sources, in_flight, summarize
from app.money import rupees
from app.sim.world import World
from app.time_fmt import clock

OPEN = {ActionStatus.PROPOSED, ActionStatus.PENDING_APPROVAL}
TRIED = {ActionStatus.REJECTED, ActionStatus.UNDONE, ActionStatus.FAILED, ActionStatus.BLOCKED}
AUTO_ACTOR = "PartsPilot (auto)"
DISPATCHER_AUTO = f"{DISPATCHER} (auto)"
AUTO_ACTORS = {AUTO_ACTOR, DISPATCHER_AUTO}  # who runs an action when the policy (not a person) approved it
FINISHED_RO = {ROStatus.DONE, ROStatus.NO_SHOW, ROStatus.CANCELLED}
ACTIVE_RO = {ROStatus.SCHEDULED, ROStatus.CHECKED_IN, ROStatus.IN_PROGRESS, ROStatus.WAITING_ON_PARTS}


def notify(
    world: World,
    store_id: str,
    t: Minute,
    kind: NoticeKind,
    title: str,
    body: str = "",
    ro_id: str | None = None,
    action_id: str | None = None,
) -> None:
    world.notifications.insert(
        0,
        Notification(
            id=world.next_id("ntf"),
            store_id=store_id,
            t=t,
            kind=kind,
            title=title,
            body=body,
            ro_id=ro_id,
            action_id=action_id,
        ),
    )
    del world.notifications[300:]


def settle_notifications(world: World, action_id: str) -> None:
    """An approval request that has been answered no longer counts as unread."""
    for n in world.notifications:
        if n.action_id == action_id and n.kind == "approval_needed":
            n.read = True


def payload_of(action: Action) -> dict[str, object]:
    payload = action.executes.get("payload", {})
    return dict(payload) if isinstance(payload, dict) else {}


def _exists(world: World, key: str) -> bool:
    """Was this already proposed? A person's "no" (reject or undo) counts: PartsPilot doesn't nag."""
    return any(a.dedupe_key == key and a.status != ActionStatus.EXPIRED for a in world.actions.values())


def open_action(world: World, key: str) -> Action | None:
    return next((a for a in world.actions.values() if a.dedupe_key == key and a.status in OPEN), None)


def close_draft_message(world: World, action: Action) -> None:
    """A text that will never be sent shouldn't sit on the RO as a draft."""
    if action.type != ActionType.CUSTOMER_MSG:
        return
    msg = world.messages.get(str(payload_of(action).get("message_id", "")))
    if msg is not None and msg.status == "draft":
        msg.status = "discarded"


def expire(world: World, action: Action, t: Minute, why: str) -> None:
    action.status, action.result, action.decided_at = ActionStatus.EXPIRED, f"No longer needed. {why}", t
    close_draft_message(world, action)
    settle_notifications(world, action.id)
    record(
        world,
        t,
        "PartsPilot",
        "action.expired",
        action.summary,
        store_id=action.store_id,
        rationale=why,
        ro_id=action.ro_id,
        action_id=action.id,
    )


def run_event(action: Action, t: Minute, human: str | None) -> Event:
    agent = DISPATCHER_AUTO if action.proposed_by == DISPATCHER else AUTO_ACTOR
    return Event(
        type=EventType.ACTION_DECIDED,
        store_id=action.store_id,
        t=t,
        source="user" if human else "agent",
        payload={"action_id": action.id, "decision": "approve", "by": human or agent},
    )


def propose(world: World, action: Action, t: Minute, human: str | None = None) -> list[Event]:
    """Register an action, decide it under policy, and return the event that runs it (if any).

    `human` is the person whose click created the action: their click is the approval.
    """
    policy = world.policies[action.store_id]
    action.policy = decide(policy, action, human)
    world.actions[action.id] = action
    record(
        world,
        t,
        human or action.proposed_by,
        "action.proposed",
        action.summary,
        store_id=action.store_id,
        rationale=action.rationale,
        ro_id=action.ro_id,
        action_id=action.id,
        data=action.executes,
    )
    if action.policy.mode == PolicyMode.BLOCK:
        action.status, action.result, action.decided_at = ActionStatus.BLOCKED, action.policy.reason, t
        close_draft_message(world, action)
        return []
    if action.policy.mode == PolicyMode.AUTO:
        return [run_event(action, t, human)]
    action.status = ActionStatus.PENDING_APPROVAL
    notify(
        world,
        action.store_id,
        t,
        "approval_needed",
        action.summary,
        action.policy.reason,
        action.ro_id,
        action.id,
    )
    return []


def reassess_open(world: World, store_id: str, t: Minute) -> list[Event]:
    """After a policy change: drafts that are now blocked leave the inbox, ones that now fit an
    auto rule run, and the rest get the new explanation. Earlier blocks are lifted so PartsPilot
    can propose again under the new rules."""
    policy = world.policies[store_id]
    events: list[Event] = []
    for a in [a for a in world.actions.values() if a.store_id == store_id]:
        if a.status == ActionStatus.BLOCKED:
            expire(world, a, t, "The policy changed, so PartsPilot will look again.")
            continue
        if a.status not in OPEN:
            continue
        a.policy = decide(policy, a)
        if a.policy.mode == PolicyMode.BLOCK:
            a.status, a.result, a.decided_at = ActionStatus.BLOCKED, a.policy.reason, t
            close_draft_message(world, a)
            settle_notifications(world, a.id)
            record(
                world,
                t,
                "PartsPilot",
                "action.blocked",
                a.summary,
                store_id=store_id,
                rationale=a.policy.reason,
                ro_id=a.ro_id,
                action_id=a.id,
            )
        elif a.policy.mode == PolicyMode.AUTO:
            a.status = ActionStatus.PROPOSED
            settle_notifications(world, a.id)
            events.append(run_event(a, t, None))
    return events


def _ro_label(ro: RepairOrder) -> str:
    return f"RO {ro.number}"


def source_key(option_id: str) -> str:
    """'sister_store:northgate:shuttle:04465-06135' → 'sister_store:northgate'."""
    return ":".join(option_id.split(":")[:2])


def sourcing_action(
    world: World,
    ro: RepairOrder,
    line_id: str,
    part_no: str,
    t: Minute,
    option_id: str | None = None,
    by: str | None = None,
    exclude: set[str] | None = None,
    exclude_sources: set[str] | None = None,
) -> Action | None:
    result = find_sources(world, ro, line_id, part_no, t)
    if option_id is not None:
        option = next((o for o in result.options if o.id == option_id), None)
    else:  # the recommendation, or the next best one nobody has turned down yet
        skip, skip_src = exclude or set(), exclude_sources or set()
        ranked = [o for o in result.options if o.id == result.recommended_id] + result.options
        option = next(
            (
                o
                for o in ranked
                if o.allowed
                and o.method != "superseded"
                and o.id not in skip
                and source_key(o.id) not in skip_src
            ),
            None,
        )
    if option is None or not option.allowed or option.method == "superseded":
        return None
    transfer = option.kind in (SourceKind.SISTER_STORE, SourceKind.NETWORK_STORE)
    verb = "Request" if transfer else "Order"
    rationale = result.summary
    if option.id != result.recommended_id:  # say why this one, not why the top-ranked one
        top = next((o for o in result.options if o.id == result.recommended_id), None)
        refused = exclude_sources or set()
        rest = [
            o for o in result.options if o is not option and o is not top and source_key(o.id) not in refused
        ]
        rationale = summarize(option, rest, result.need_by)
        if top is not None and source_key(top.id) in refused:
            rationale = f"{top.source_name} said no. " + rationale
    payload: dict[str, object] = {
        "ro_id": ro.id,
        "line_id": line_id,
        "part_no": part_no,
        "option_id": option.id,
    }
    if option.needs_consent:
        rationale += " Aftermarket part: approve once the customer has said yes (by phone or at the counter)."
        payload["needs_consent"] = True
    summary = (
        f"{verb} {option.qty} × {result.description.lower()} from {option.source_name} for "
        f"{_ro_label(ro)} (ready {clock(option.ready_p80)})"
    )
    same_group = (
        world.stores[option.source_id].group_id == world.stores[ro.store_id].group_id if transfer else True
    )
    return Action(
        id=world.next_id("act"),
        store_id=ro.store_id,
        type=ActionType.TRANSFER_REQUEST if transfer else ActionType.VENDOR_PO,
        summary=summary,
        rationale=rationale,
        ro_id=ro.id,
        ro_number=ro.number,
        cost=option.landed_cost,
        distance_km=option.distance_km,
        same_group=same_group,
        proposed_by=by or "PartsPilot",
        created_at=t,
        reversible=True,
        dedupe_key=f"source:{ro.id}:{line_id}:{part_no}",
        executes={"type": "TRANSFER_REQUESTED" if transfer else "PURCHASE_ORDER_PLACED", "payload": payload},
    )


def human_sourcing(
    world: World, ro: RepairOrder, line_id: str, part_no: str, option_id: str, by: str, t: Minute
) -> tuple[Action, list[Event]]:
    """A person picked a source (directly, or by applying a plan). Their click is the approval, but
    block rules still apply. An open draft for exactly this choice is approved instead of duplicated;
    a draft for a different choice is replaced when this one runs."""
    action = sourcing_action(world, ro, line_id, part_no, t, option_id=option_id, by=by)
    if action is None:
        raise ValueError("that source is no longer available; refresh the options")
    existing = open_action(world, action.dedupe_key)
    if existing is not None and payload_of(existing).get("option_id") == option_id:
        return existing, [run_event(existing, t, by)]
    events = propose(world, action, t, human=by)
    if existing is not None and events:
        events[0].payload["supersedes"] = [existing.id]
    return action, events


def plan_action(world: World, plan: Plan, t: Minute, by: str | None = None) -> Action:
    moves = [c for c in plan.diff if c.kind != "source"]
    return Action(
        id=world.next_id("act"),
        store_id=plan.store_id,
        type=ActionType.SCHEDULE_COMMIT,
        summary=f"Re-plan {world.stores[plan.store_id].short_name}: {len(moves)} schedule "
        f"change{'s' if len(moves) != 1 else ''}",
        rationale=plan.headline,
        changes=len(moves),
        proposed_by=by or "PartsPilot",
        created_at=t,
        reversible=True,
        dedupe_key=f"plan:{plan.id}",
        executes={"type": "PLAN_APPLIED", "payload": {"plan_id": plan.id}},
    )


def message_action(
    world: World,
    ro: RepairOrder,
    intent: MessageIntent,
    t: Minute,
    summary: str,
    rationale: str,
    line_id: str | None = None,
    extra: dict[str, object] | None = None,
    **ctx: object,
) -> Action:
    msg = draft(world, ro, intent, t, **ctx)  # type: ignore[arg-type]
    msg.line_id = line_id
    world.messages[msg.id] = msg
    return Action(
        id=world.next_id("act"),
        store_id=ro.store_id,
        type=ActionType.CUSTOMER_MSG,
        summary=summary,
        rationale=rationale,
        ro_id=ro.id,
        ro_number=ro.number,
        created_at=t,
        dedupe_key=f"msg:{intent.value}:{ro.id}" + (f":{line_id}" if line_id else ""),
        executes={"type": "CUSTOMER_MESSAGE_SENT", "payload": {"message_id": msg.id, **(extra or {})}},
        preview=msg.body,
        preview_lang=msg.language,
    )


def _stale_reason(world: World, a: Action) -> str:
    ro = world.repair_orders.get(a.ro_id or "")
    payload = payload_of(a)
    if ro is not None and ro.status in FINISHED_RO:
        return f"{_ro_label(ro)} is {ro.status.value.replace('_', ' ')}."
    if a.type in (ActionType.TRANSFER_REQUEST, ActionType.VENDOR_PO) and ro is not None:
        line_id, part_no = str(payload.get("line_id", "")), str(payload.get("part_no", ""))
        line = next((ln for ln in ro.lines if ln.id == line_id), None)
        if line is None or not any(lp.part_no == part_no for lp in line.parts):
            return "That work is no longer on the repair order."
        busy = in_flight(world, ro.id, line_id, part_no)
        if busy:
            return f"Already handled: {busy}"
        risk = world.risks.get(ro.id)
        short = risk is not None and any(
            pc.line_id == line_id and pc.part_no == part_no and pc.coverage == "short" for pc in risk.parts
        )
        if not short:
            return "The part is covered now."
        options = find_sources(world, ro, line_id, part_no, world.clock.t).options
        if not any(o.id == payload.get("option_id") and o.allowed for o in options):
            return "That source can't supply it any more."
    elif a.type == ActionType.SCHEDULE_COMMIT:
        plan = world.plans.get(str(payload.get("plan_id", "")))
        if plan is None or plan.status != "proposed":
            return "That plan was replaced or discarded."
    elif a.type == ActionType.CUSTOMER_MSG and ro is not None:
        msg = world.messages.get(str(payload.get("message_id", "")))
        if msg is not None and msg.intent == MessageIntent.ADDITIONAL_WORK:
            line = next((ln for ln in ro.lines if ln.id == msg.line_id), None)
            if line is None or line.authorized:
                return "The customer has already answered."
        if (
            msg is not None
            and msg.intent == MessageIntent.SCHEDULE_CHANGE
            and ro.start != payload.get("start")
        ):
            return "The schedule changed again."
    return ""


def expire_stale(world: World, t: Minute) -> set[str]:
    """Expire drafts whose reason went away; returns the stores that need a fresh look."""
    stores: set[str] = set()
    for a in [a for a in world.actions.values() if a.status in OPEN]:
        why = _stale_reason(world, a)
        if why:
            expire(world, a, t, why)
            stores.add(a.store_id)
    return stores


def sourcing_state(world: World, key: str) -> tuple[bool, set[str], set[str]]:
    """(wait, tried option ids, sources that said no) for one need."""
    wait, tried, refused = False, set(), set()
    for a in world.actions.values():
        if a.dedupe_key != key:
            continue
        option = str(payload_of(a).get("option_id", ""))
        if a.status in OPEN:
            wait = True
        elif a.status in TRIED:
            tried.add(option)
        elif a.status == ActionStatus.EXECUTED:
            tried.add(option)  # were it still working, `in_flight` would have stopped us already
            xfer = world.transfers.get(str(a.undo.get("transfer_id", "")))
            if xfer is not None and xfer.status == TransferStatus.DECLINED:
                refused.add(source_key(option))
    return wait, tried, refused


def autopilot(world: World, store_ids: set[str], t: Minute) -> list[Event]:
    """Draft (Assist) or run (Auto) the obvious next steps for every store that isn't in Advise."""
    events: list[Event] = []
    for store_id in sorted(store_ids | expire_stale(world, t)):
        policy = world.policies.get(store_id)
        if policy is None or policy.tier == AutonomyTier.ADVISE:
            continue
        for risk in [
            r for r in world.risks.values() if r.store_id == store_id and r.level != RiskLevel.GREEN
        ]:
            ro = world.repair_orders[risk.ro_id]
            for pc in risk.parts:
                if pc.coverage != "short":
                    continue
                key = f"source:{ro.id}:{pc.line_id}:{pc.part_no}"
                wait, tried, refused = sourcing_state(world, key)
                if wait or in_flight(world, ro.id, pc.line_id, pc.part_no):
                    continue
                for _ in range(6):  # a source the policy blocks counts as tried: offer the next one now
                    action = sourcing_action(
                        world, ro, pc.line_id, pc.part_no, t, exclude=tried, exclude_sources=refused
                    )
                    if action is None:
                        break
                    events += propose(world, action, t)
                    if action.status == ActionStatus.BLOCKED:
                        tried.add(str(payload_of(action).get("option_id", "")))
                        continue
                    events += _delay_notice(
                        world, ro, pc.line_id, pc.part_no, pc.part_class, pc.description, action, t
                    )
                    break
            for reason in risk.reasons:
                if reason.code == "STALE_COUNT" and reason.part_no:
                    events += _count_task(world, ro, reason.part_no, reason.text, t)
        for ro in world.ros_for(store_id):
            if ro.status in ACTIVE_RO:
                events += _authorizations(world, ro, t)
    return events


def _count_task(world: World, ro: RepairOrder, part_no: str, why: str, t: Minute) -> list[Event]:
    key = f"verify:{ro.store_id}:{part_no}"  # one count per bin, whichever jobs need it
    lot = world.inventory.get((ro.store_id, part_no))
    if lot is None or _exists(world, key):
        return []
    return propose(
        world,
        Action(
            id=world.next_id("act"),
            store_id=ro.store_id,
            type=ActionType.VERIFY_PICK,
            summary=f"Count bin {lot.bin} ({part_no}) before {_ro_label(ro)}",
            rationale=why,
            ro_id=ro.id,
            ro_number=ro.number,
            created_at=t,
            dedupe_key=key,
            executes={"type": "COUNT_REQUESTED", "payload": {"part_no": part_no, "ro_id": ro.id}},
        ),
        t,
    )


def ready_estimate(world: World, ro: RepairOrder, line_id: str, t: Minute) -> Minute:
    """When the car would be ready if the customer says yes now."""
    line = next(ln for ln in ro.lines if ln.id == line_id)
    risk = world.risks.get(ro.id)
    short = next(
        (pc for pc in (risk.parts if risk else []) if pc.line_id == line_id and pc.coverage == "short"), None
    )
    if short is not None:
        result = find_sources(world, ro, line_id, short.part_no, t)
        option = next((o for o in result.options if o.id == result.recommended_id), None)
        if option is not None:
            return delay_impact(world, ro, line, option.ready_p80, t).finish
    tech = world.technicians.get(ro.tech_id or "")
    minutes = duration_minutes(line.flat_rate_hours, tech.efficiency if tech else 1.0)
    return max(ro.end or t, t) + minutes


def _authorizations(world: World, ro: RepairOrder, t: Minute) -> list[Event]:
    """Customer-pay work found after write-up needs the customer's yes before it's done."""
    out: list[Event] = []
    for line in [ln for ln in ro.lines if not ln.authorized]:
        key = f"msg:additional_work:{ro.id}:{line.id}"
        if _exists(world, key):
            continue
        store = world.stores[ro.store_id]
        price = round(
            sum(world.parts[p.part_no].list_price * p.qty for p in line.parts)
            + line.flat_rate_hours * store.labor_rate
        )
        part = world.parts[line.parts[0].part_no] if line.parts else None
        action = message_action(
            world,
            ro,
            MessageIntent.ADDITIONAL_WORK,
            t,
            f"Ask {world.customers[ro.customer_id].first_name} to approve the {line.description.lower()} on "
            f"{_ro_label(ro)} ({rupees(price)})",
            "Customer-pay work found after write-up needs the customer's OK before it's done.",
            line_id=line.id,
            part_class=part.part_class if part else None,
            part_desc=part.description if part else line.description,
            ready=ready_estimate(world, ro, line.id, t),
            price=price,
            line_desc=line.description,
        )
        out += propose(world, action, t)
    return out


def _delay_notice(
    world: World,
    ro: RepairOrder,
    line_id: str,
    part_no: str,
    part_class: str,
    description: str,
    sourcing: Action,
    t: Minute,
) -> list[Event]:
    """A heads-up when even the best source can't meet the promise (authorization texts already say when)."""
    line = next(ln for ln in ro.lines if ln.id == line_id)
    if not line.authorized or (line.added_mid_repair and ro.pay_type == PayType.CUSTOMER):
        return []
    if _exists(world, f"msg:delay:{ro.id}"):
        return []
    option_id = payload_of(sourcing).get("option_id")
    result = find_sources(world, ro, line_id, part_no, t)
    option = next((o for o in result.options if o.id == option_id), None)
    if option is None:
        return []
    ready = delay_impact(world, ro, line, option.ready_p80, t).finish
    if ready <= ro.promise_time:
        return []
    action = message_action(
        world,
        ro,
        MessageIntent.DELAY,
        t,
        f"Tell {world.customers[ro.customer_id].first_name} that {_ro_label(ro)} will be ready by "
        f"{clock(ready)} (promised {clock(ro.promise_time)})",
        "Even the best source can't meet the promise time.",
        part_class=part_class,
        part_desc=description,
        arrives=option.ready_p80,
        ready=ready,
    )
    return propose(world, action, t)
