"""Run a whole service day without a browser, the way dealers work today or with PartsPilot.

Both runs see the same day: same appointments, same stock, same surprises, and the same people
(suppliers and customers give the same answers to the same questions). Only the shop's way of
working differs, so the difference in the numbers is the difference PartsPilot makes.
"""

from __future__ import annotations

import contextlib
import random
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import ClassVar

from app.domain.events import Event, EventType
from app.domain.governance import MessageIntent
from app.domain.models import ActionStatus, AutonomyTier, Plan, PlanMetrics, RepairOrder, ROStatus, SourceKind
from app.domain.sim import Kpis
from app.domain.sourcing import TransferStatus
from app.engine.actions import plan_action, propose
from app.engine.eligibility import bay_fits, duration_minutes, tech_can_do
from app.engine.kpi import compute, idle_tech_minutes
from app.engine.optimizer.planner import PlanError, make_plan
from app.engine.optimizer.run import replan
from app.engine.policy import default_policy
from app.engine.reservations import reserved_for_line
from app.engine.sourcing import find_sources, in_flight
from app.sim.disruptions import Trigger, trigger_event
from app.sim.handlers import EventError, evaluate_all, ingest, tick
from app.sim.world import World

MANAGER = "Service manager"
STEP = 5


class People:
    """The humans around the shop. Same seed and same question, same answer, in either run."""

    def __init__(self, seed: int) -> None:
        self.seed = seed

    def rng(self, *key: object) -> random.Random:
        return random.Random("|".join(map(str, (self.seed, *key))))

    def supplier(self, ro: str, part: str, store: str) -> tuple[int, bool]:
        r = self.rng("supplier", ro, part, store)
        return r.randint(8, 25), r.random() < 0.85

    def customer(self, ro: str, op: str) -> tuple[int, bool]:
        r = self.rng("customer", ro, op)
        return r.randint(12, 40), r.random() < 0.8

    def vendor_slip(self, ro: str, part: str) -> int | None:
        r = self.rng("vendor", ro, part)
        return r.choice([60, 90, 120, 150]) if r.random() < 0.2 else None


@dataclass
class _Task:
    at: int
    key: str
    run: Callable[[World], None]


@dataclass
class Policy:
    """Shared behaviour: the people answer; subclasses decide how the shop itself works."""

    people: People
    name: ClassVar[str] = "policy"
    tasks: list[_Task] = field(default_factory=list)
    planned: set[str] = field(default_factory=set)

    def setup(self, world: World) -> None: ...

    def later(self, key: str, at: int, run: Callable[[World], None]) -> None:
        if key not in self.planned:
            self.planned.add(key)
            self.tasks.append(_Task(at, key, run))

    def step(self, world: World, t: int) -> None:
        self._people(world, t)
        self.react(world, t)
        due = sorted((x for x in self.tasks if x.at <= t), key=lambda x: x.at)
        self.tasks = [x for x in self.tasks if x.at > t]
        for task in due:
            with contextlib.suppress(EventError, ValueError):  # the moment passed (job done, part came)
                task.run(world)

    def react(self, world: World, t: int) -> None: ...

    def _people(self, world: World, t: int) -> None:
        for x in world.transfers.values():
            if x.status == TransferStatus.PENDING_APPROVAL:
                delay, yes = self.people.supplier(x.ro_number, x.part_no, x.from_store)
                self.later(
                    f"supplier:{x.id}", x.created_at + delay, _decide_transfer(x.id, x.from_store, yes)
                )
        for po in world.purchase_orders.values():
            slip = self.people.vendor_slip(po.ro_id or po.id, po.part_no)
            if slip:
                self.later(f"slip:{po.id}", po.created_at + 15, _slip(po.inbound_id, slip))


def _decide_transfer(xfer_id: str, store: str, yes: bool) -> Callable[[World], None]:
    def run(w: World) -> None:
        x = w.transfers.get(xfer_id)
        if x is None or x.status != TransferStatus.PENDING_APPROVAL:
            return
        ingest(
            w,
            Event(
                type=EventType.TRANSFER_DECIDED,
                store_id=store,
                t=w.clock.t,
                source="sim",
                payload={
                    "transfer_id": xfer_id,
                    "decision": "approve" if yes else "decline",
                    "by": f"{w.stores[store].short_name} parts manager",
                    "note": "" if yes else "Holding it for our own job.",
                },
            ),
        )

    return run


def _slip(inbound_id: str, minutes: int) -> Callable[[World], None]:
    def run(w: World) -> None:
        inbound = w.inbound.get(inbound_id)
        if inbound is None or inbound.status not in ("ordered", "in_transit"):
            return
        ingest(
            w,
            Event(
                type=EventType.VENDOR_ETA_CHANGED,
                store_id=inbound.store_id,
                t=w.clock.t,
                source="sim",
                payload={
                    "inbound_id": inbound_id,
                    "eta_p50": inbound.eta_p50 + minutes,
                    "eta_p80": inbound.eta_p80 + minutes,
                },
            ),
        )

    return run


class Reactive(Policy):
    """How a typical store works today: nobody sees a shortage until the tech goes to pick the part.

    The parts counter starts calling 30–60 minutes after the stall, takes the first source that has
    it (OEM first, sometimes a sister store by phone), and orders only once the customer has said yes.
    Advisors phone customers about findings. Nothing is reserved ahead and nobody re-plans the day.
    """

    name = "reactive"

    def setup(self, world: World) -> None:
        world.mode = "reactive"
        for store_id in world.stores:
            world.policies[store_id] = default_policy(store_id, AutonomyTier.ADVISE)
        world.actions.clear()
        world.messages.clear()
        world.shelf_checks.clear()
        world.notifications.clear()
        for r in [r for r in world.reservations.values() if not r.ro_id.startswith("xfer:")]:
            ro = world.repair_orders.get(r.ro_id)
            if ro is not None and ro.status in (ROStatus.SCHEDULED, ROStatus.CHECKED_IN):
                world.reservations.pop(r.id, None)
        for ro in world.repair_orders.values():
            for line in ro.lines:
                for lp in line.parts:
                    if not lp.issued:
                        lp.reserved_qty = 0
        evaluate_all(world, world.clock.t)

    def react(self, world: World, t: int) -> None:
        main = world.main_store_id
        for ro in world.ros_for(main):
            for line in ro.lines:
                if not line.authorized and line.added_at is not None:  # the advisor phones the customer
                    call = self.people.rng("advisor-call", ro.number, line.op_code).randint(20, 45)
                    delay, yes = self.people.customer(ro.number, line.op_code)
                    self.later(
                        f"auth:{ro.id}:{line.id}",
                        line.added_at + call + delay,
                        _answer(ro.id, line.id, yes, "by phone"),
                    )
            if ro.status != ROStatus.WAITING_ON_PARTS or ro.stalled_at is None:
                continue
            for line in ro.lines:
                if not line.authorized:
                    continue  # parts get ordered once the customer says yes
                for lp in line.parts:
                    if lp.issued or lp.inbound_id or in_flight(world, ro.id, line.id, lp.part_no):
                        continue
                    if reserved_for_line(world, ro.id, line.id, lp.part_no) >= lp.qty:
                        continue
                    start = max(ro.stalled_at, line.added_at or 0)
                    wait = self.people.rng("clerk", ro.number, lp.part_no).randint(30, 60)
                    self.later(
                        f"clerk:{ro.id}:{line.id}:{lp.part_no}",
                        start + wait,
                        _clerk(ro.id, line.id, lp.part_no, self.people),
                    )
            if ro.start is not None and ro.stalled_at == ro.start and not ro.pinned:
                self._fill_gap(world, ro, t)
        self._hand_out_internal_work(world, t)

    def _hand_out_internal_work(self, world: World, t: int) -> None:
        """An idle tech with nothing due for a while gets a backlog job, if the foreman notices (half
        the time) and it fits before their next customer."""
        main = world.main_store_id
        ros = world.ros_for(main)
        backlog = [r for r in ros if r.is_flex and r.start is None and r.status == ROStatus.SCHEDULED]
        if not backlog:
            return
        for tech in world.technicians_for(main):
            if not tech.available or not (tech.shift.start <= t < tech.shift.end - 60):
                continue
            if any(r.tech_id == tech.id and r.status == ROStatus.IN_PROGRESS for r in ros):
                continue
            nxt = min(
                (
                    r.start
                    for r in ros
                    if r.tech_id == tech.id
                    and r.start is not None
                    and r.start >= t
                    and r.status in (ROStatus.SCHEDULED, ROStatus.CHECKED_IN)
                ),
                default=tech.shift.end,
            )
            window = f"idle:{tech.id}:{t // 60}"
            if window in self.planned:
                continue
            self.planned.add(window)
            if self.people.rng("foreman", tech.id, t // 60).random() >= 0.5:
                continue
            for job in backlog:
                minutes = duration_minutes(sum(ln.flat_rate_hours for ln in job.lines), tech.efficiency)
                bay = world.bays.get(tech.home_bay_id or "")
                if not tech_can_do(tech, job) or bay is None or not bay_fits(bay, job) or t + minutes > nxt:
                    continue
                if any(r.bay_id == bay.id and r.status == ROStatus.IN_PROGRESS for r in ros):
                    continue
                job.tech_id, job.bay_id, job.start, job.end = tech.id, bay.id, t, t + minutes
                world.note(job.id, t, "plan", f"The foreman gave {tech.name} this backlog job.")
                backlog.remove(job)
                break

    def _fill_gap(self, world: World, ro: RepairOrder, t: int) -> None:
        """Half the time the advisor notices the idle tech and pulls their next job forward."""
        key = f"fill:{ro.id}"
        if key in self.planned:
            return
        self.planned.add(key)
        if self.people.rng("fill", ro.number).random() >= 0.5:
            return
        nxt = sorted(
            (
                r
                for r in world.ros_for(ro.store_id)
                if r.tech_id == ro.tech_id
                and r.status == ROStatus.CHECKED_IN
                and r.start is not None
                and r.start > t
            ),
            key=lambda r: r.start or 0,
        )
        if nxt and nxt[0].end is not None and nxt[0].start is not None:
            shift = nxt[0].start - t
            nxt[0].start, nxt[0].end = t, nxt[0].end - shift
            world.note(nxt[0].id, t, "plan", "The advisor pulled this job forward to fill the gap.")


def _answer(ro_id: str, line_id: str, yes: bool, how: str) -> Callable[[World], None]:
    def run(w: World) -> None:
        ro = w.repair_orders.get(ro_id)
        line = next((ln for ln in ro.lines if ln.id == line_id), None) if ro else None
        if ro is None or line is None or line.authorized:
            return
        ingest(
            w,
            Event(
                type=EventType.AUTHORIZATION_RECORDED,
                store_id=ro.store_id,
                t=w.clock.t,
                source="sim",
                payload={
                    "ro_id": ro_id,
                    "line_id": line_id,
                    "approved": yes,
                    "how": how,
                    "by": "Service advisor",
                },
            ),
        )

    return run


CLERK_ORDER = {
    SourceKind.OEM: 0,
    SourceKind.VENDOR: 1,
    SourceKind.SISTER_STORE: 2,
    SourceKind.NETWORK_STORE: 3,
}


def _clerk(ro_id: str, line_id: str, part_no: str, people: People) -> Callable[[World], None]:
    def run(w: World) -> None:
        ro = w.repair_orders.get(ro_id)
        if ro is None or ro.status not in (ROStatus.WAITING_ON_PARTS, ROStatus.IN_PROGRESS):
            return
        if in_flight(w, ro_id, line_id, part_no):
            return
        options = [
            o
            for o in find_sources(w, ro, line_id, part_no, w.clock.t).options
            if o.allowed and o.method != "superseded" and o.kind != SourceKind.NETWORK_STORE
        ]
        if not options:
            return
        phone_sister = people.rng("phone", ro.number, part_no).random() < 0.35
        order = {**CLERK_ORDER, SourceKind.SISTER_STORE: -1 if phone_sister else 2}
        options.sort(key=lambda o: (order.get(o.kind, 9), o.ready_p50))
        option = options[0]
        kind = (
            EventType.TRANSFER_REQUESTED
            if option.kind == SourceKind.SISTER_STORE
            else EventType.PURCHASE_ORDER_PLACED
        )
        ingest(
            w,
            Event(
                type=kind,
                store_id=ro.store_id,
                t=w.clock.t,
                source="sim",
                payload={
                    "ro_id": ro_id,
                    "line_id": line_id,
                    "part_no": part_no,
                    "option_id": option.id,
                    "by": "Parts counter",
                },
            ),
        )

    return run


class Copilot(Policy):
    """PartsPilot in Auto mode at the main store, with a service manager who clears the inbox every
    few minutes, a parts counter who does the shelf counts, and re-plans after anything changes."""

    name = "partspilot"
    replan_seconds: float = 1.0
    deterministic: bool = True  # reproducible reports; the live "today" comparison uses fast solves
    last_plan_at: int = -999
    seen_version: int = -1
    last_signature: tuple[object, ...] = ()

    def setup(self, world: World) -> None:
        world.mode = "partspilot"
        main = world.main_store_id
        world.policies[main] = default_policy(main, AutonomyTier.AUTO)

    def react(self, world: World, t: int) -> None:
        main = world.main_store_id
        for a in list(world.actions.values()):
            if a.store_id == main and a.status == ActionStatus.PENDING_APPROVAL:
                self.later(f"approve:{a.id}", a.created_at + 5, _approve(a.id))
        for m in world.messages.values():
            if (
                m.status == "delivered"
                and m.intent == MessageIntent.ADDITIONAL_WORK
                and m.line_id
                and m.sent_at
            ):
                ro = world.repair_orders.get(m.ro_id)
                line = next((ln for ln in ro.lines if ln.id == m.line_id), None) if ro else None
                if ro is None or line is None:
                    continue
                delay, yes = self.people.customer(ro.number, line.op_code)
                self.later(f"reply:{m.id}", m.sent_at + delay, _reply(m.id, 0 if yes else 1))
        for c in world.shelf_checks.values():
            if c.status == "open":
                self.later(f"count:{c.id}", c.requested_at + 15, _count(c.id))
        self._maybe_replan(world, t)

    def _worth_it(self, world: World, plan: Plan) -> bool:
        return _schedule_broken(world) or _cost(plan.after) < _cost(plan.before) - 20

    def _signature(self, world: World) -> tuple[object, ...]:
        """What would make a manager re-plan: a new stall or shortage, a part arriving for a waiting
        job, a walk-in, a no-show, a tech going home, or work found on the lift."""
        main = world.main_store_id
        ros = world.ros_for(main)
        return (
            world.metrics.get(f"stalls:{main}", 0),
            len([e for e in world.shortages if e.store_id == main]),
            len([e for e in world.shortages if e.store_id == main and e.arrived_at is not None]),
            len(ros),
            sum(1 for r in ros if r.status == ROStatus.NO_SHOW),
            sum(1 for x in world.technicians_for(main) if not x.available),
            sum(len(r.lines) for r in ros),
        )

    def _maybe_replan(self, world: World, t: int) -> None:
        main = world.main_store_id
        sig = self._signature(world)
        first = self.last_plan_at < 0
        if (sig == self.last_signature and not first) or t - self.last_plan_at < 15:
            return
        self.last_signature = sig
        self.last_plan_at, self.seen_version = t, world.version
        try:
            problem, sol = replan(
                world, main, t, seconds=self.replan_seconds, deterministic=self.deterministic
            )
            plan = make_plan(world, problem, sol)
        except PlanError:
            return
        if not plan.diff or not self._worth_it(world, plan):
            plan.status = "discarded"
            return
        events = propose(world, plan_action(world, plan, t, MANAGER), t, MANAGER)
        if events:
            with contextlib.suppress(EventError):
                ingest(world, events[0])
        self.seen_version = world.version


def _cost(m: PlanMetrics) -> float:
    """A service manager's rough sense of a day: late customers hurt most, then stalls, then idle bays."""
    return m.lateness_minutes * 1.5 + m.late_jobs * 150 + m.stalls * 120 + m.idle_tech_minutes * 0.6


def _schedule_broken(world: World) -> bool:
    """Today's plan can't happen as written (a tech went home, a job sits on a lift it can't use)."""
    main = world.main_store_id
    gone = {x.id for x in world.technicians_for(main) if not x.available}
    return any(
        r.tech_id in gone and r.status in (ROStatus.SCHEDULED, ROStatus.CHECKED_IN)
        for r in world.ros_for(main)
    )


def _approve(action_id: str) -> Callable[[World], None]:
    def run(w: World) -> None:
        a = w.actions.get(action_id)
        if a is None or a.status != ActionStatus.PENDING_APPROVAL:
            return
        ingest(
            w,
            Event(
                type=EventType.ACTION_DECIDED,
                store_id=a.store_id,
                t=w.clock.t,
                source="sim",
                payload={"action_id": action_id, "decision": "approve", "by": MANAGER},
            ),
        )

    return run


def _reply(message_id: str, option: int) -> Callable[[World], None]:
    def run(w: World) -> None:
        m = w.messages.get(message_id)
        if m is None or m.status != "delivered":
            return
        ingest(
            w,
            Event(
                type=EventType.CUSTOMER_REPLIED,
                store_id=m.store_id,
                t=w.clock.t,
                source="sim",
                payload={"message_id": message_id, "option": option, "by": m.first_name},
            ),
        )

    return run


def _count(check_id: str) -> Callable[[World], None]:
    def run(w: World) -> None:
        c = w.shelf_checks.get(check_id)
        if c is None or c.status != "open":
            return
        lot = w.inventory[(c.store_id, c.part_no)]
        found = max(0, lot.on_hand - w.phantom.pop((c.store_id, c.part_no), 0))
        ingest(
            w,
            Event(
                type=EventType.COUNT_VERIFIED,
                store_id=c.store_id,
                t=w.clock.t,
                source="sim",
                payload={"check_id": check_id, "found": found, "by": "Parts counter"},
            ),
        )

    return run


def sample(world: World, t: int) -> dict[str, float]:
    """How the day looks at time t: work finished, capacity wasted, jobs stuck, promises kept."""
    main = world.main_store_id
    store = world.stores[main]
    ros = world.ros_for(main)
    done = [r for r in ros if r.status == ROStatus.DONE and (r.completed_at or 0) <= t]
    due = [r for r in ros if not r.is_flex and r.promise_time <= t and r.status != ROStatus.NO_SHOW]
    kept = [r for r in due if r.status == ROStatus.DONE and (r.completed_at or 10_000) <= r.promise_time]
    return {
        "t": t,
        "flagged_hours": round(sum(ln.flat_rate_hours for r in done for ln in r.lines), 2),
        "idle_tech_hours": round(idle_tech_minutes(world, main, store.open_time, t) / 60, 2),
        "waiting_on_parts": sum(1 for r in ros if r.status == ROStatus.WAITING_ON_PARTS),
        "promises_due": len(due),
        "promises_kept": len(kept),
    }


def run_day(
    world: World,
    policy: Policy,
    triggers: list[Trigger],
    until: int | None = None,
    samples: list[dict[str, float]] | None = None,
) -> Kpis:
    """Play the rest of the day in 5-minute steps; returns the main store's KPIs at the end.
    `samples`, if given, collects an hourly snapshot (for charts)."""
    policy.setup(world)
    store = world.stores[world.main_store_id]
    until = until if until is not None else store.close_time + 30
    if samples is not None and world.clock.t % 60 == 0:
        samples.append(sample(world, world.clock.t))
    while world.clock.t < until:
        t = min(until, world.clock.t + STEP)
        for trig in triggers:
            if trig.done:
                continue
            if trig.at is not None and trig.at <= t:
                trig.done = True
                _fire(world, trig, max(world.clock.t, trig.at))
            elif trig.ro is not None and trig.after_start is not None:
                ro = world.ro_by_number(trig.ro)
                seg = next((s for s in world.work_log if ro is not None and s.ro_id == ro.id), None)
                if ro is not None and ro.status in (ROStatus.DONE, ROStatus.NO_SHOW):
                    trig.done = True
                elif (
                    seg is not None
                    and ro is not None
                    and ro.status == ROStatus.IN_PROGRESS
                    and seg.start + trig.after_start <= t
                ):
                    trig.done = True
                    _fire(world, trig, max(world.clock.t, seg.start + trig.after_start))
        tick(world, t)
        policy.step(world, t)
        if samples is not None and t % 60 == 0 and t <= store.close_time:
            samples.append(sample(world, t))
    return compute(world, world.main_store_id, store.close_time)


def _fire(world: World, trig: Trigger, at: int) -> None:
    event = trigger_event(world, trig)
    event.t = at
    with contextlib.suppress(EventError):  # e.g. the no-show had already been written up
        ingest(world, event)
