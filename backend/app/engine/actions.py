"""Actions and the autopilot: what PartsPilot proposes after every event, and how actions run.

Every action carries the ARC event it would execute. Policy decides auto / approve / block.
Auto and approved actions run through the same `ACTION_DECIDED` event, so every path is logged.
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
from app.engine.audit import record
from app.engine.comms import draft
from app.engine.impact import delay_impact
from app.engine.policy import decide
from app.engine.sourcing import find_sources, in_flight
from app.sim.world import World
from app.time_fmt import clock

OPEN = {ActionStatus.PROPOSED, ActionStatus.PENDING_APPROVAL}
AUTO_ACTOR = "PartsPilot (auto)"
FINISHED_RO = {ROStatus.DONE, ROStatus.NO_SHOW}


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


def _exists(world: World, key: str) -> bool:
    """Was this already proposed? A person's "no" (reject or undo) counts: PartsPilot doesn't nag."""
    return any(a.dedupe_key == key and a.status != ActionStatus.EXPIRED for a in world.actions.values())


def _sourcing_blocked_or_tried(world: World, key: str) -> tuple[bool, set[str]]:
    """(wait, tried options). Wait while a draft is open or policy blocked it; options people turned
    down, undid, or that didn't work out (declined, cancelled) are not proposed again."""
    wait, tried = False, set()
    for a in world.actions.values():
        if a.dedupe_key != key:
            continue
        if a.status in OPEN or a.status == ActionStatus.BLOCKED:
            wait = True
        elif a.status in (ActionStatus.REJECTED, ActionStatus.UNDONE, ActionStatus.EXECUTED):
            tried.add(str(payload_of(a).get("option_id", "")))
    return wait, tried


def payload_of(action: Action) -> dict[str, object]:
    payload = action.executes.get("payload", {})
    return dict(payload) if isinstance(payload, dict) else {}


def open_action(world: World, key: str) -> Action | None:
    return next((a for a in world.actions.values() if a.dedupe_key == key and a.status in OPEN), None)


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
        human or "PartsPilot",
        "action.proposed",
        action.summary,
        store_id=action.store_id,
        rationale=action.rationale,
        ro_id=action.ro_id,
        action_id=action.id,
        data=action.executes,
    )
    if action.policy.mode == PolicyMode.BLOCK:
        action.status = ActionStatus.BLOCKED
        action.result = action.policy.reason
        notify(
            world,
            action.store_id,
            t,
            "info",
            f"Blocked: {action.summary}",
            action.policy.reason,
            action.ro_id,
            action.id,
        )
        return []
    if action.policy.mode == PolicyMode.AUTO:
        return [
            Event(
                type=EventType.ACTION_DECIDED,
                store_id=action.store_id,
                t=t,
                source="user" if human else "agent",
                payload={"action_id": action.id, "decision": "approve", "by": human or AUTO_ACTOR},
            )
        ]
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


def _ro_label(ro: RepairOrder) -> str:
    return f"RO {ro.number}"


def sourcing_action(
    world: World,
    ro: RepairOrder,
    line_id: str,
    part_no: str,
    t: Minute,
    option_id: str | None = None,
    by: str | None = None,
    exclude: set[str] | None = None,
) -> Action | None:
    result = find_sources(world, ro, line_id, part_no, t)
    if option_id is not None:
        option = next((o for o in result.options if o.id == option_id), None)
    else:  # the recommendation, or the next best one nobody has turned down yet
        skip = exclude or set()
        ranked = [o for o in result.options if o.id == result.recommended_id] + result.options
        option = next(
            (o for o in ranked if o.allowed and o.method != "superseded" and o.id not in skip), None
        )
    if option is None or not option.allowed or option.method == "superseded":
        return None
    transfer = option.kind in (SourceKind.SISTER_STORE, SourceKind.NETWORK_STORE)
    verb = "Request" if transfer else "Order"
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
        rationale=result.summary,
        ro_id=ro.id,
        ro_number=ro.number,
        cost=option.landed_cost,
        distance_mi=option.distance_mi,
        same_group=same_group,
        proposed_by=by or "PartsPilot",
        created_at=t,
        reversible=True,
        dedupe_key=f"source:{ro.id}:{line_id}:{part_no}",
        executes={
            "type": "TRANSFER_REQUESTED" if transfer else "PURCHASE_ORDER_PLACED",
            "payload": {"ro_id": ro.id, "line_id": line_id, "part_no": part_no, "option_id": option.id},
        },
    )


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
        preview=msg.body,
        preview_lang=msg.language,
        executes={"type": "CUSTOMER_MESSAGE_SENT", "payload": {"message_id": msg.id}},
    )


def expire_stale(world: World, t: Minute) -> None:
    """Drafts nobody acted on whose reason has gone away leave the inbox on their own."""
    for a in [a for a in world.actions.values() if a.status in OPEN]:
        ro = world.repair_orders.get(a.ro_id or "")
        payload = a.executes.get("payload", {})
        line_id = str(payload.get("line_id", "")) if isinstance(payload, dict) else ""
        why = ""
        if ro is not None and ro.status in FINISHED_RO:
            why = f"{_ro_label(ro)} is {ro.status.value.replace('_', ' ')}."
        elif a.type in (ActionType.TRANSFER_REQUEST, ActionType.VENDOR_PO) and ro is not None:
            risk = world.risks.get(ro.id)
            part_no = str(payload.get("part_no", "")) if isinstance(payload, dict) else ""
            short = risk is not None and any(
                pc.line_id == line_id and pc.part_no == part_no and pc.coverage == "short"
                for pc in risk.parts
            )
            busy = in_flight(world, ro.id, line_id)
            if busy:
                why = f"Already handled: {busy}"
            elif not short:
                why = "The part is covered now."
        elif a.type == ActionType.SCHEDULE_COMMIT:
            plan = world.plans.get(str(payload.get("plan_id", "")) if isinstance(payload, dict) else "")
            if plan is None or plan.status != "proposed":
                why = "That plan was replaced or discarded."
        if why:
            a.status, a.result, a.decided_at = ActionStatus.EXPIRED, f"No longer needed. {why}", t
            record(
                world,
                t,
                "PartsPilot",
                "action.expired",
                a.summary,
                store_id=a.store_id,
                rationale=why,
                ro_id=a.ro_id,
                action_id=a.id,
            )


def autopilot(world: World, store_ids: set[str], t: Minute) -> list[Event]:
    """Draft (Assist) or run (Auto) the obvious next steps for every flagged repair order."""
    expire_stale(world, t)
    events: list[Event] = []
    for store_id in sorted(store_ids):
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
                wait, tried = _sourcing_blocked_or_tried(world, key)
                if wait or in_flight(world, ro.id, pc.line_id):
                    continue
                action = sourcing_action(world, ro, pc.line_id, pc.part_no, t, exclude=tried)
                if action is not None:
                    events += propose(world, action, t)
                    events += _customer_follow_ups(
                        world, ro, pc.line_id, pc.part_no, pc.part_class, pc.description, action, t
                    )
            for reason in risk.reasons:
                if reason.code != "STALE_COUNT" or not reason.part_no:
                    continue
                key = f"verify:{ro.id}:{reason.part_no}"
                lot = world.inventory.get((store_id, reason.part_no))
                if _exists(world, key) or lot is None:
                    continue
                events += propose(
                    world,
                    Action(
                        id=world.next_id("act"),
                        store_id=store_id,
                        type=ActionType.VERIFY_PICK,
                        summary=f"Count bin {lot.bin} ({reason.part_no}) before {_ro_label(ro)}",
                        rationale=reason.text,
                        ro_id=ro.id,
                        ro_number=ro.number,
                        created_at=t,
                        dedupe_key=key,
                        executes={
                            "type": "COUNT_REQUESTED",
                            "payload": {"part_no": reason.part_no, "ro_id": ro.id},
                        },
                    ),
                    t,
                )
    return events


def _customer_follow_ups(
    world: World,
    ro: RepairOrder,
    line_id: str,
    part_no: str,
    part_class: str,
    description: str,
    sourcing: Action,
    t: Minute,
) -> list[Event]:
    """Additional-work authorization for mid-repair findings; a delay notice if the promise slips."""
    out: list[Event] = []
    line = next(ln for ln in ro.lines if ln.id == line_id)
    payload = sourcing.executes.get("payload", {})
    option_id = payload.get("option_id") if isinstance(payload, dict) else None
    result = find_sources(world, ro, line_id, part_no, t)
    option = next((o for o in result.options if o.id == option_id), None)
    ready = delay_impact(world, ro, line, option.ready_p80, t).finish if option else ro.promise_time
    first = world.customers[ro.customer_id].first_name
    needs_ok = line.added_mid_repair and ro.pay_type == PayType.CUSTOMER
    if needs_ok and not _exists(world, f"msg:additional_work:{ro.id}:{line.id}"):
        line.authorized = False
        store = world.stores[ro.store_id]
        price = round(
            sum(world.parts[p.part_no].list_price * p.qty for p in line.parts)
            + line.flat_rate_hours * store.labor_rate
        )
        action = message_action(
            world,
            ro,
            MessageIntent.ADDITIONAL_WORK,
            t,
            f"Ask {first} to approve the {line.description.lower()} on {_ro_label(ro)} (${price:,})",
            "Customer-pay work found mid-repair needs the customer's OK before it's done.",
            line_id=line.id,
            part_class=part_class,
            part_desc=description,
            ready=ready,
            price=price,
            line_desc=line.description,
        )
        out += propose(world, action, t)
    elif not needs_ok and ready > ro.promise_time and not _exists(world, f"msg:delay:{ro.id}"):
        action = message_action(
            world,
            ro,
            MessageIntent.DELAY,
            t,
            f"Tell {first} that {_ro_label(ro)} will be ready by {clock(ready)} "
            f"(promised {clock(ro.promise_time)})",
            "Even the best source can't meet the promise time.",
            part_class=part_class,
            part_desc=description,
            arrives=option.ready_p80 if option else t,
            ready=ready,
        )
        out += propose(world, action, t)
    return out
