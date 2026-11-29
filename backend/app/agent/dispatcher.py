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
from app.engine.actions import AUTO_ACTORS, OPEN, expire, payload_of, plan_action, propose
from app.engine.dispatch import backlog_fills, customer_visible, job_moves, moves, signature, worth_it
from app.engine.optimizer.planner import PlanError, make_plan
from app.engine.optimizer.run import replan_async
from app.engine.policy import DISPATCHER, decide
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
            self._sig[store_id] = signature(self.world, store_id)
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
            sig = signature(self.world, store_id)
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
        phrase = describe(self.world, event)
        if phrase and event.type != EventType.JOB_COMPLETED:
            reasons = self._why.setdefault(store_id, [])
            if phrase not in reasons:
                reasons.append(phrase)
                del reasons[:-MAX_REASONS]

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
        return at is not None and time.monotonic() - at < HOLD_S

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
        # A solve that stopped on the clock (not proven optimal) without finding anything better
        # gets one longer try before the dispatcher concludes there's nothing to do: on a slow
        # machine the first budget may only reach the current schedule.
        for attempt, budget in enumerate((SOLVE_S, SOLVE_S * LONGER)):
            base, started = w.version, w.clock.t
            problem, solution = await replan_async(
                w, store_id, w.clock.t, seconds=budget, heads_up=HEADS_UP_MIN
            )
            t = w.clock.t
            if self.held(store_id):
                self._deferred.add(store_id)
                return Look(store_id, t, "held", "A person started reviewing a plan.")
            if w.version != base or t - started > MAX_DRIFT_MIN:
                # The shop moved (or the clock ran on) during the solve: look again in a moment.
                self._again.add(store_id)
                return Look(store_id, t, "stale")
            try:
                plan = make_plan(w, problem, solution)
            except PlanError as exc:
                return Look(store_id, t, "nothing", str(exc))
            plan.base_version = base
            better = bool(moves(plan)) and (reason is not None or worth_it(w, store_id, plan))
            if better or solution.status == "optimal" or attempt == 1:
                break
            plan.status = "discarded"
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
        self._sig[store_id] = signature(w, store_id)  # its own moves aren't news
        outcome: Outcome = "blocked"
        if action.status == ActionStatus.EXECUTED:
            outcome = "applied"
        elif action.status == ActionStatus.PENDING_APPROVAL:
            outcome = "drafted"
        return Look(store_id, t, outcome, action.policy.reason if action.policy else "", action.id)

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
            feel = f"{_plural(visible, 'customer')} would notice, so a person decides."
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
