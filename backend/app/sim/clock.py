"""The live shop clock: play, pause, speed, step and jump, with optional random disruptions.

One runner per session. It only ever touches the world on the event loop, in the same way
`ingest` does, so the clock and people's clicks never race each other.
"""

from __future__ import annotations

import asyncio
import contextlib
import random

from app.domain.models import ActionType, ROStatus
from app.domain.sim import ClockState
from app.domain.ws import WsClock
from app.engine.actions import ACTIVE_RO, OPEN, expire, notify
from app.engine.kpi import compute
from app.sim.disruptions import MENU, NoTarget, inject
from app.sim.handlers import EventError, ingest, publish_changes, snapshot, tick
from app.sim.world import World

SPEEDS = (30.0, 60.0, 120.0, 300.0, 600.0)  # simulated seconds per real second (60× = a minute a second)
FRAME_S = 0.25
REVIEW = "reviewing a plan"


class SimRunner:
    def __init__(self, world: World) -> None:
        self.world = world
        self.speed = world.clock.speed
        self.paused_for: str | None = None
        self.disruptions = False
        self._task: asyncio.Task[None] | None = None
        self._carry = 0.0
        self._rng = random.Random(f"live:{world.seed}")
        self._next_disruption: int | None = None
        self.last_disruption: str | None = None
        self._closed_out = world.clock.t >= world.stores[world.main_store_id].close_time + 30

    # --- state --------------------------------------------------------------------------------

    @property
    def close(self) -> int:
        return self.world.stores[self.world.main_store_id].close_time + 30

    @property
    def running(self) -> bool:
        return self._task is not None and not self._task.done()

    def state(self) -> ClockState:
        return ClockState(
            t=self.world.clock.t,
            running=self.running,
            speed=self.speed,
            paused_for=self.paused_for,
            disruptions=self.disruptions,
            day_over=self.world.clock.t >= self.close,
        )

    def _broadcast(self) -> None:
        self.world.clock.running, self.world.clock.speed = self.running, self.speed
        self.world.publish(
            WsClock(
                clock=self.world.clock.t,
                running=self.running,
                speed=self.speed,
                paused_for=self.paused_for,
                disruptions=self.disruptions,
            )
        )

    # --- controls -----------------------------------------------------------------------------

    def play(self, speed: float | None = None) -> None:
        if speed is not None:
            self.speed = min(SPEEDS, key=lambda s: abs(s - speed))
        if self.world.clock.t >= self.close:
            return
        self.paused_for = None
        if not self.running:
            self._task = asyncio.get_running_loop().create_task(self._run())
        self._broadcast()

    def pause(self, reason: str | None = None) -> None:
        if self._task is not None:
            self._task.cancel()
            self._task = None
        self.paused_for = reason
        self._broadcast()

    def resume_after(self, reason: str) -> None:
        """Pick up again only if *this* reason paused us (a person's own pause wins)."""
        if self.paused_for == reason:
            self.play()

    def step(self, minutes: int) -> None:
        self.advance(self.world.clock.t + minutes)

    def advance(self, to: int) -> None:
        to = min(to, self.close)
        while self.world.clock.t < to:
            self._move(min(to, self.world.clock.t + 5))
        self._broadcast()

    def set_disruptions(self, on: bool) -> None:
        self.disruptions = on
        self._next_disruption = None
        self._broadcast()

    async def stop(self) -> None:
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None

    # --- the loop -----------------------------------------------------------------------------

    async def _run(self) -> None:
        try:
            while self.world.clock.t < self.close:
                await asyncio.sleep(FRAME_S)
                self._carry += self.speed * FRAME_S / 60
                whole = int(self._carry)
                if whole:
                    self._carry -= whole
                    self._move(self.world.clock.t + whole)
                    self._broadcast()
        finally:
            if self.world.clock.t >= self.close:
                self._task = None
                self._broadcast()

    def _move(self, t: int) -> None:
        tick(self.world, t)
        if self.disruptions:
            self._maybe_disrupt()
        if self.world.clock.t >= self.close and not self._closed_out:
            self._close_out()

    def _close_out(self) -> None:
        """The day is over: plans drafted for today are moot, and the bell says how it went and
        what carries over to tomorrow."""
        self._closed_out = True
        w, store_id, now = self.world, self.world.main_store_id, self.world.clock.t
        seen = snapshot(w)
        for a in list(w.actions.values()):
            if a.status in OPEN and a.type == ActionType.SCHEDULE_COMMIT:
                expire(w, a, now, "The day is over; tomorrow starts from a fresh plan.")
        k = compute(w, store_id)
        open_ros = [r for r in w.ros_for(store_id) if r.status in ACTIVE_RO and not r.is_flex]
        waiting = [r.number for r in open_ros if r.status == ROStatus.WAITING_ON_PARTS]
        carried = [r.number for r in open_ros if r.status != ROStatus.WAITING_ON_PARTS]
        body = f"{k.promises_kept} of {k.promises_due} promises kept, {k.stalls} stalled for parts."
        if carried:
            body += f" Carried over to tomorrow: RO {', '.join(carried[:6])}."
        if waiting:
            body += f" Waiting on parts overnight: RO {', '.join(waiting[:6])}."
        notify(w, store_id, now, "info", f"Day closed: {k.jobs_done} jobs finished", body)
        publish_changes(w, seen, store_id)

    def _maybe_disrupt(self) -> None:
        now = self.world.clock.t
        if self._next_disruption is None:
            self._next_disruption = now + self._rng.randint(40, 90)
            return
        if now < self._next_disruption:
            return
        self._next_disruption = now + self._rng.randint(45, 100)
        for kind in self._rng.sample(list(MENU), len(MENU)):
            try:
                event, text = inject(self.world, kind, self._rng)
            except NoTarget:
                continue
            with contextlib.suppress(EventError):
                ingest(self.world, event)
                self.last_disruption = f"{MENU[kind][0]}: {text}"
                seen = snapshot(self.world)
                notify(self.world, self.world.main_store_id, now, "info", f"Curveball: {MENU[kind][0]}", text)
                publish_changes(self.world, seen, self.world.main_store_id)
                return
