"""The Dispatcher agent: keeps today's schedule right as the shop changes (use case 1).

It listens to the same live stream as the screens. When something a service manager would re-plan
for happens (a walk-in, a no-show, a tech going home, a part running late, work found on the lift),
it waits a moment for the dust to settle, re-plans the day off the event loop, and puts the result
through the store's policy:

- internal moves within the dispatcher's guardrails run on their own (and can be undone);
- anything a customer would notice, or more moves than allowed, becomes a card for a person;
- it holds off while a person is reviewing a plan of their own, and asks first for a while after a
  person changed the schedule.

The judgement (when to look, when a plan is worth it, what a customer notices) is shared with the
headless Copilot in `app.engine.dispatch`, so the Monte Carlo measures this same brain.
"""

from __future__ import annotations

import asyncio
import contextlib
import time
from collections import deque
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from app.domain.events import Event, EventType
from app.domain.models import Action, ActionStatus, ActionType, AutonomyTier, Plan
from app.domain.ws import WsClock, WsEvent, WsPong
from app.engine.actions import AUTO_ACTORS, OPEN, expire, notify, payload_of, plan_action, propose
from app.engine.dispatch import backlog_fills, customer_visible, job_moves, moves, signature, worth_it
from app.engine.optimizer.planner import PlanError, make_plan
from app.engine.optimizer.run import replan_async
from app.engine.policy import DISPATCHER, decide
from app.sim.governance_handlers import late_part_notice
from app.sim.handlers import EventError, publish_changes, snapshot
from app.sim.world import World, WsOutbound
from app.time_fmt import clock

if TYPE_CHECKING:
    from app.sessions import Session

DEBOUNCE_S = 1.0  # let a burst of related events land before re-planning
SOLVE_S = 2.0
LONGER = 4  # the second, longer try (8 s) when the first stopped early with nothing better
HOLD_S = 180.0  # a person reviewing a plan holds the dispatcher for at most this long
HEADS_UP_MIN = 10  # nothing it moves starts sooner than this: people hear about it, and can undo it
MAX_DRIFT_MIN = HEADS_UP_MIN // 2  # a solve that saw more clock than this is redone (the heads-up holds)
MAX_REASONS = 3

Refresh = Literal["fresh", "same", "changed", "gone"]
Outcome = Literal["applied", "drafted", "blocked", "nothing", "not_worth_it", "held", "off", "busy", "stale"]


@dataclass
class Look:
    """One look at the schedule: what the dispatcher decided and why."""

    store_id: str
    t: int
    outcome: Outcome
    reason: str = ""
    action_id: str | None = None


def _first(name: str) -> str:
    return name.split()[0] if name else "A technician"


def describe(world: World, event: Event) -> str | None:
    """A disruption in a few plain words ("Tom is out"), or None if it isn't one."""
    p = event.payload
    ro = None
    for key in ("ro_id", "ro_no", "ro"):
        if p.get(key):
            ro = world.repair_orders.get(str(p[key])) or world.ro_by_number(str(p[key]))
            if ro is not None:
                break
    label = f"RO {ro.number}" if ro is not None else "a job"
    match event.type:
        case EventType.TECH_UNAVAILABLE:
            tech = world.technicians.get(str(p.get("technician_id", "")))
            return f"{_first(tech.name) if tech else 'A technician'} is out"
        case EventType.NO_SHOW:
            return f"{label} didn't show"
        case EventType.WALK_IN:
            return f"a walk-in arrived ({label})" if ro is not None else "a walk-in arrived"
        case EventType.APPOINTMENT_BOOKED:
            return f"{label} was booked for today"
        case EventType.RO_LINE_ADDED:
            return f"work was added to {label}"
        case EventType.PICK_SHORT:
            return f"a bin came up short for {label}" if ro is not None else "a bin came up short"
        case EventType.VENDOR_ETA_CHANGED | EventType.BACKORDER_NOTICE:
            return "a part is running late"
        case EventType.PART_RECEIVED | EventType.TRANSFER_ARRIVED:
            return f"parts arrived for {label}" if ro is not None else "parts arrived"
        case EventType.JOB_COMPLETED:
            return f"{label} finished"
    return None


def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


@dataclass
class Dispatcher:
    session: Session
    looks: deque[Look] = field(default_factory=lambda: deque(maxlen=40))
    _sig: dict[str, tuple[object, ...]] = field(default_factory=dict)
    _why: dict[str, list[str]] = field(default_factory=dict)
    _human_at: dict[str, int] = field(default_factory=dict)
    _held: dict[str, float] = field(default_factory=dict)
    _deferred: set[str] = field(default_factory=set)
    _busy: set[str] = field(default_factory=set)
    _again: set[str] = field(default_factory=set)
    _timers: dict[str, asyncio.Task[None]] = field(default_factory=dict)
    _card_why: dict[str, str] = field(default_factory=dict)  # action id -> what prompted it
    _told_short: set[tuple[str, str]] = field(
        default_factory=set
    )  # Advise-mode shortages already on the bell
    _task: asyncio.Task[None] | None = None
    _queue: asyncio.Queue[WsOutbound] | None = None

    @property
    def world(self) -> World:
        return self.session.world

    # --- lifecycle ----------------------------------------------------------------------------

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self) -> None:
        """Start listening (on the event loop). Today's schedule as built is the baseline: only
        changes from here on are news."""
        if self.running:
            return
        for store_id in self.world.stores:
            self._sig[store_id] = signature(self.world, store_id, etas=True)
        self._queue = self.world.subscribe()
        self._task = asyncio.get_running_loop().create_task(self._listen())

    def stop(self) -> None:
        for timer in self._timers.values():
            timer.cancel()
        self._timers.clear()
        if self._task is not None:
            self._task.cancel()
            self._task = None
        if self._queue is not None:
            self.world.unsubscribe(self._queue)
            self._queue = None

    async def _listen(self) -> None:
        assert self._queue is not None
        while True:
            message = await self._queue.get()
            with contextlib.suppress(Exception):  # one odd message must never stop the dispatcher
                self.observe(message)

    def observe(self, message: WsOutbound) -> None:
        if isinstance(message, (WsClock, WsPong)):
            return
        if isinstance(message, WsEvent):
            self._note(message.event)
            return
        for store_id in self._watching():
            sig = signature(self.world, store_id, etas=True)
            if sig != self._sig.get(store_id):
                self._sig[store_id] = sig
                if self.running:
                    self._schedule(store_id)

    def _note(self, event: Event) -> None:
        store_id = event.store_id
        by = str(event.payload.get("by", ""))
        if event.type == EventType.ACTION_DECIDED and by and by not in AUTO_ACTORS:
            # A person approving a re-plan (the plan itself runs inside this event).
            decided = self.world.actions.get(str(event.payload.get("action_id", "")))
            approved = event.payload.get("decision") == "approve"
            if approved and decided is not None and decided.type == ActionType.SCHEDULE_COMMIT:
                self._human_at[store_id] = event.t
        if event.type == EventType.ACTION_UNDONE:
            undone = self.world.actions.get(str(event.payload.get("action_id", "")))
            if undone is not None and undone.type == ActionType.SCHEDULE_COMMIT:
                self._human_at[store_id] = event.t
        if event.type == EventType.VENDOR_ETA_CHANGED:
            self._late_part(str(event.payload.get("inbound_id", "")))
        self._bell(event)
        phrase = describe(self.world, event)
        if phrase and event.type != EventType.JOB_COMPLETED:
            reasons = self._why.setdefault(store_id, [])
            if phrase not in reasons:
                reasons.append(phrase)
                del reasons[:-MAX_REASONS]

    def _bell(self, event: Event) -> None:
        """What a person must hear even when nothing is drafted for them: a shortage in Advise mode
        (PartsPilot only suggests there), and a no-show while the dispatcher is off."""
        w, store_id = self.world, event.store_id
        policy = w.policies.get(store_id)
        if policy is None:
            return
        seen = snapshot(w)
        if event.type == EventType.NO_SHOW and policy.dispatch.mode == "off":
            ro = w.repair_orders.get(str(event.payload.get("ro_id", ""))) or w.ro_by_number(
                str(event.payload.get("ro_no", ""))
            )
            if ro is not None:
                notify(
                    w,
                    store_id,
                    event.t,
                    "info",
                    f"RO {ro.number} didn't show",
                    "The dispatcher is off, so nothing was re-planned. Re-plan the day to fill the gap.",
                    ro_id=ro.id,
                )
        if event.type == EventType.POLICY_UPDATED and policy.dispatch.mode == "off":
            for a in list(w.actions.values()):  # its open cards go with it
                if (
                    a.store_id == store_id
                    and a.status in OPEN
                    and a.type == ActionType.SCHEDULE_COMMIT
                    and a.proposed_by == DISPATCHER
                ):
                    expire(w, a, event.t, "The dispatcher was switched off.")
        if event.type == EventType.POLICY_UPDATED:  # only news from here on: what's short now is known
            self._told_short |= {
                (r.ro_id, pc.part_no)
                for r in w.risks.values()
                if r.store_id == store_id
                for pc in r.parts
                if pc.coverage == "short"
            }
        elif policy.tier == AutonomyTier.ADVISE:
            for risk in [r for r in w.risks.values() if r.store_id == store_id]:
                for pc in risk.parts:
                    key = (risk.ro_id, pc.part_no)
                    if pc.coverage != "short" or key in self._told_short:
                        continue
                    self._told_short.add(key)
                    notify(
                        w,
                        store_id,
                        event.t,
                        "info",
                        f"RO {risk.ro_number} is short: {pc.description.lower()}",
                        "Advise mode: PartsPilot suggests sources on the repair order; nothing is drafted.",
                        ro_id=risk.ro_id,
                    )
        publish_changes(w, seen, store_id)

    def _late_part(self, inbound_id: str) -> None:
        """A delivery slipped: if a customer's promise breaks, their delay text is drafted now,
        not when the job stalls."""
        w = self.world
        inbound = w.inbound.get(inbound_id)
        if inbound is None:
            return
        seen = snapshot(w)
        events = late_part_notice(w, inbound_id, w.clock.t)
        if events:
            with contextlib.suppress(EventError):
                self.session.arc.ingest(events[0], seen)
                return
        publish_changes(w, seen, inbound.store_id)

    def _watching(self) -> list[str]:
        return [s for s in self.world.stores if self._active(s)]

    def _active(self, store_id: str) -> bool:
        policy = self.world.policies.get(store_id)
        return policy is not None and policy.dispatch.mode != "off" and policy.tier != AutonomyTier.ADVISE

    def _schedule(self, store_id: str, delay: float = DEBOUNCE_S) -> None:
        if store_id in self._busy:
            self._again.add(store_id)
            return
        old = self._timers.pop(store_id, None)
        if old is not None:
            old.cancel()
        self._timers[store_id] = asyncio.get_running_loop().create_task(self._after(store_id, delay))

    async def _after(self, store_id: str, delay: float) -> None:
        await asyncio.sleep(delay)
        self._timers.pop(store_id, None)
        await self.look(store_id)

    # --- a person reviewing a plan ------------------------------------------------------------

    def hold(self, store_id: str) -> None:
        self._held[store_id] = time.monotonic()

    def release(self, store_id: str) -> None:
        self._held.pop(store_id, None)
        if store_id in self._deferred and self.running:
            self._deferred.discard(store_id)
            self._schedule(store_id)

    def held(self, store_id: str) -> bool:
        at = self._held.get(store_id)
        if at is not None and time.monotonic() - at >= HOLD_S:
            self.release(store_id)  # the review ran out: catch up on whatever happened meanwhile
            return False
        return at is not None

    def status(self, store_id: str) -> str:
        if not self._active(store_id):
            return "off"
        if self.held(store_id):
            return "paused"
        return "working" if store_id in self._busy else "watching"

    # --- one look -----------------------------------------------------------------------------

    def _done(self, look: Look) -> Look:
        self.looks.append(look)
        return look

    async def look(self, store_id: str, reason: str | None = None) -> Look:
        """Re-plan `store_id` now and act on it under policy. `reason` is given when something
        outside the schedule prompted it (a customer's choice): the plan is offered whenever it
        changes anything, not only when it beats the current day."""
        w = self.world
        t = w.clock.t
        if not self._active(store_id):
            return self._done(Look(store_id, t, "off"))
        if t >= w.stores[store_id].close_time + 30:
            return self._done(Look(store_id, t, "off", "The shop is closed for the day."))
        if self.held(store_id):
            self._deferred.add(store_id)
            return self._done(Look(store_id, t, "held", "A person is reviewing a plan."))
        if store_id in self._busy:
            self._again.add(store_id)
            return Look(store_id, t, "busy")
        self._busy.add(store_id)
        try:
            return self._done(await self._look(store_id, reason))
        finally:
            self._busy.discard(store_id)
            if store_id in self._again and self.running:
                self._again.discard(store_id)
                self._schedule(store_id)

    async def _look(self, store_id: str, reason: str | None) -> Look:
        w = self.world
        # A solve that stopped on the clock (not proven optimal) gets one longer try when it found
        # nothing better, or found a plan only a person could approve (too many moves, or one a
        # customer would notice): on a slow machine the first budget may stop short of the plan
        # the dispatcher could make on its own.
        first: Plan | None = None  # worth doing, but over the dispatcher's own limits
        first_at = w.clock.t
        for attempt, budget in enumerate((SOLVE_S, SOLVE_S * LONGER)):
            base, started = w.version, w.clock.t
            problem, solution = await replan_async(
                w, store_id, w.clock.t, seconds=budget, heads_up=HEADS_UP_MIN
            )
            t = w.clock.t
            if self.held(store_id) or w.version != base or t - started > MAX_DRIFT_MIN:
                if first is not None:
                    first.status = "discarded"
                if self.held(store_id):
                    self._deferred.add(store_id)
                    return Look(store_id, t, "held", "A person started reviewing a plan.")
                # The shop moved (or the clock ran on) during the solve: look again in a moment.
                self._again.add(store_id)
                return Look(store_id, t, "stale")
            try:
                plan = make_plan(w, problem, solution)
            except PlanError as exc:
                if first is None:
                    return Look(store_id, t, "nothing", str(exc))
                plan = first
                break
            plan.base_version = base
            better = bool(moves(plan)) and (reason is not None or worth_it(w, store_id, plan))
            # A customer's choice is answered at once: someone is waiting on the reply.
            over = better and reason is None and self._over_its_limits(store_id, plan)
            if attempt == 1 or solution.status == "optimal" or (better and not over):
                break
            if not self._time_for_longer(budget * LONGER, keeping=over):
                break
            if over:
                first, first_at = plan, started
            else:
                plan.status = "discarded"
        if first is not None:
            if t - first_at > MAX_DRIFT_MIN:  # the clock was started during the longer try
                first.status = "discarded"
                if plan is first or not (moves(plan) and worth_it(w, store_id, plan)):
                    plan.status = "discarded"
                    self._again.add(store_id)
                    return Look(store_id, t, "stale")
            elif plan is not first:
                plan = self._keep_smaller(store_id, first, plan, reason)
        why = reason or self._reasons(store_id)
        if not moves(plan):
            plan.status = "discarded"
            self._why.pop(store_id, None)
            return Look(store_id, t, "nothing", "The schedule already works.")
        if reason is None and not worth_it(w, store_id, plan):
            plan.status = "discarded"
            self._why.pop(store_id, None)
            return Look(store_id, t, "not_worth_it", "A new plan wouldn't be better enough to move anyone.")
        action = self._action(store_id, plan, why)
        seen = snapshot(w)
        self._replace_older(store_id, action.id)
        events = propose(w, action, t)
        if events:
            try:
                self.session.arc.ingest(events[0], seen)
            except EventError as exc:
                action.status, action.result = ActionStatus.FAILED, str(exc)
                publish_changes(w, seen, store_id)
        else:
            publish_changes(w, seen, store_id)
        self._why.pop(store_id, None)
        self._sig[store_id] = signature(w, store_id, etas=True)  # its own moves aren't news
        outcome: Outcome = "blocked"
        if action.status == ActionStatus.EXECUTED:
            outcome = "applied"
        elif action.status == ActionStatus.PENDING_APPROVAL:
            outcome = "drafted"
        return Look(store_id, t, outcome, action.policy.reason if action.policy else "", action.id)

    def _time_for_longer(self, seconds: float, keeping: bool) -> bool:
        """Whether a solve this long still fits the heads-up. A first plan kept for comparison has
        to stay inside its heads-up across both solves, so with the clock running the dispatcher
        asks a person now instead of waiting."""
        clock = self.world.clock
        if not clock.running:
            return True
        return not keeping and seconds * clock.speed / 60 <= MAX_DRIFT_MIN

    def _over_its_limits(self, store_id: str, plan: Plan) -> bool:
        """Only the plan's size stands between it and the dispatcher acting on its own: too many
        moves, or a customer would notice. (When a person decides anyway, trying longer can't help.)"""
        w = self.world
        policy = w.policies[store_id]
        rules = policy.dispatch
        if policy.tier == AutonomyTier.ADVISE or rules.mode != "auto":
            return False
        human_at = self._human_at.get(store_id)
        if human_at is not None and rules.quiet_minutes and w.clock.t - human_at < rules.quiet_minutes:
            return False
        visible = customer_visible(w, plan, rules.protect_waiters)
        return bool(visible) or len(job_moves(w, plan)) > rules.max_moves

    def _keep_smaller(self, store_id: str, first: Plan, second: Plan, reason: str | None) -> Plan:
        """After the longer try: the plan that asks less of people (fewer customers who'd notice,
        then fewer moves), so one the dispatcher can make on its own wins. The other is dropped."""
        w = self.world
        protect = w.policies[store_id].dispatch.protect_waiters

        def ask(p: Plan) -> tuple[int, int]:
            return len(customer_visible(w, p, protect)), len(job_moves(w, p))

        worth = bool(moves(second)) and (reason is not None or worth_it(w, store_id, second))
        keep, drop = (second, first) if worth and ask(second) <= ask(first) else (first, second)
        drop.status = "discarded"
        return keep

    def _reasons(self, store_id: str) -> str:
        reasons = self._why.get(store_id) or []
        if not reasons:
            return "The day drifted from its plan."
        text = "; ".join(reasons)
        return text[0].upper() + text[1:] + "."

    def _action(self, store_id: str, plan: Plan, why: str) -> Action:
        w = self.world
        policy = w.policies[store_id]
        visible = customer_visible(w, plan, policy.dispatch.protect_waiters)
        action = plan_action(w, plan, w.clock.t, DISPATCHER)
        self._card_why[action.id] = why
        self._describe(action, plan, why, len(visible))
        human_at = self._human_at.get(store_id)
        quiet = policy.dispatch.quiet_minutes
        if human_at is not None and quiet and w.clock.t - human_at < quiet:
            action.ask_first = (
                f"A person changed the schedule at {clock(human_at)}, so the dispatcher asks before "
                f"moving anything for {quiet} minutes."
            )
        return action

    def _describe(self, action: Action, plan: Plan, why: str, visible: int) -> None:
        w = self.world
        moved, fills = len(job_moves(w, plan)), len(backlog_fills(w, plan))
        action.changes, action.customer_visible = moved, visible  # the guardrails count job moves
        lead = why.rstrip(".").split(";")[0]
        bits = [f"{_plural(moved, 'job')} moved"] if moved else []
        if fills:
            bits.append(f"{_plural(fills, 'backlog job')} fill{'s' if fills == 1 else ''} idle time")
        action.summary = f"{lead}: {', '.join(bits)}"
        late = plan.after.late_jobs
        if visible:
            who = []
            protect = w.policies[action.store_id].dispatch.protect_waiters
            for c in customer_visible(w, plan, protect)[:3]:
                r = w.repair_orders.get(c.ro_id)
                if r is not None and c.before is not None and c.after is not None:
                    who.append(f"RO {r.number} {clock(c.before.start)} → {clock(c.after.start)}")
            named = f" ({'; '.join(who)})" if who else ""
            feel = f"{_plural(visible, 'customer')} would notice{named}, so a person decides."
        elif late:
            feel = f"No customer would notice the moves; {_plural(late, 'job')} still run late."
        else:
            feel = "No customer would notice, and every promise holds."
        action.rationale = f"{why} {feel} {plan.headline}".strip()

    def _replace_older(self, store_id: str, keep: str) -> None:
        """One dispatcher card at a time: a newer look replaces an older open one."""
        w = self.world
        for a in list(w.actions.values()):
            if (
                a.id != keep
                and a.store_id == store_id
                and a.type == ActionType.SCHEDULE_COMMIT
                and a.proposed_by == DISPATCHER
                and a.status in OPEN
            ):
                old = w.plans.get(str(payload_of(a).get("plan_id", "")))
                if old is not None and old.status == "proposed":
                    old.status = "discarded"
                expire(w, a, w.clock.t, "Replaced by a newer re-plan.")

    async def refresh(self, action_id: str) -> Refresh:
        """A person is about to approve a dispatcher card whose plan the shop has since moved under:
        re-plan now and point the card at the fresh plan. If the fresh plan moves different jobs, or
        more customers would notice, the person sees it before anything runs ("changed")."""
        w = self.world
        action = w.actions.get(action_id)
        if action is None or action.type != ActionType.SCHEDULE_COMMIT or action.proposed_by != DISPATCHER:
            return "fresh"
        if action.status not in OPEN:
            return "fresh"  # the approval itself says what state it's in
        old = w.plans.get(str(payload_of(action).get("plan_id", "")))
        if old is not None and old.status == "proposed" and old.base_version == w.version:
            return "fresh"
        before = (frozenset(c.ro_id for c in moves(old)) if old else frozenset(), action.customer_visible)
        base = w.version
        problem, solution = await replan_async(
            w, action.store_id, w.clock.t, seconds=SOLVE_S, heads_up=HEADS_UP_MIN
        )
        if w.version != base or action.status not in OPEN:
            return "fresh"  # still moving, or decided meanwhile: the approval says so
        seen = snapshot(w)
        try:
            plan = make_plan(w, problem, solution)
        except PlanError:
            return "fresh"
        plan.base_version = base
        if old is not None and old.status == "proposed":
            old.status = "discarded"
        if not moves(plan):
            plan.status = "discarded"
            expire(w, action, w.clock.t, "The schedule no longer needs these changes.")
            publish_changes(w, seen, action.store_id)
            return "gone"
        why = self._card_why.get(action.id, "The day drifted from its plan.")
        visible = customer_visible(w, plan, w.policies[action.store_id].dispatch.protect_waiters)
        action.executes = {"type": "PLAN_APPLIED", "payload": {"plan_id": plan.id}}
        action.dedupe_key = f"plan:{plan.id}"
        self._describe(action, plan, why, len(visible))
        action.policy = decide(w.policies[action.store_id], action)  # its reason describes this plan now
        publish_changes(w, seen, action.store_id)
        after = (frozenset(c.ro_id for c in moves(plan)), len(visible))
        same = after[0] <= before[0] and after[1] <= before[1]
        return "same" if same else "changed"
