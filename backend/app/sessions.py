"""In-memory sandbox sessions: one World per session, shared by every persona in that session."""

from __future__ import annotations

import asyncio
import contextlib
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.agent.dispatcher import Dispatcher
from app.data.adapter import MockArc
from app.data.scenario import build_world
from app.sim.clock import SimRunner
from app.sim.world import World


@dataclass
class Session:
    id: str
    world: World
    arc: MockArc
    created_at: float = field(default_factory=time.time)
    last_seen: float = field(default_factory=time.time)
    _runner: SimRunner | None = None
    _dispatcher: Dispatcher | None = None
    agent: dict[str, Any] = field(default_factory=dict)  # persona id -> Conversation
    quotes: dict[str, Any] = field(default_factory=dict)  # quote id -> intake Quote (recent only)

    def touch(self) -> None:
        self.last_seen = time.time()

    @property
    def runner(self) -> SimRunner:
        if self._runner is None:
            self._runner = SimRunner(self.world)
        return self._runner

    @property
    def dispatcher(self) -> Dispatcher:
        if self._dispatcher is None:
            self._dispatcher = Dispatcher(self)
        return self._dispatcher

    def close(self) -> None:
        if self._runner is not None:
            self._runner.pause()
        if self._dispatcher is not None:
            self._dispatcher.stop()


class SessionLimitReached(Exception):
    pass


BASE_MB = 230  # the server itself, with the solver loaded
SESSION_MB = 40  # one sandbox day (measured ~35 MB), with headroom


def room_for(
    limit_files: tuple[str, ...] = (
        "/sys/fs/cgroup/memory.max",
        "/sys/fs/cgroup/memory/memory.limit_in_bytes",
    ),
) -> int:
    """How many sandbox days fit in this container's memory. A small plan gets fewer at once (new
    visitors are asked to try again in a moment) instead of running out of memory. No limit
    found (a laptop, or an unlimited container): no cap from here."""
    for path in limit_files:
        try:
            raw = Path(path).read_text().strip()
        except OSError:
            continue
        if raw.isdigit() and int(raw) < 1 << 50:
            return max(3, (int(raw) // (1 << 20) - BASE_MB) // SESSION_MB)
    return 1 << 30


IDLE_MAKE_ROOM_S = 10 * 60  # when the demo is full, a day idle this long gives up its place


class SessionManager:
    def __init__(self, ttl_minutes: int, max_sessions: int) -> None:
        self._ttl_s = ttl_minutes * 60
        self._max = max_sessions
        self._sessions: dict[str, Session] = {}
        self._reaper: asyncio.Task[None] | None = None

    def create(self, scenario: str = "demo_day", seed: int = 42) -> Session:
        self.evict_expired()
        if len(self._sessions) >= self._max:
            # Full: the day idle the longest (and at least IDLE_MAKE_ROOM_S) makes room for a newcomer.
            stalest = min(self._sessions.values(), key=lambda s: s.last_seen, default=None)
            if stalest is None or time.time() - stalest.last_seen < IDLE_MAKE_ROOM_S:
                raise SessionLimitReached
            self._sessions.pop(stalest.id, None)
            stalest.close()
        world = build_world(scenario, seed)
        session = Session(id=f"s_{uuid4().hex[:16]}", world=world, arc=MockArc(world))
        self._sessions[session.id] = session
        return session

    def get(self, session_id: str) -> Session | None:
        session = self._sessions.get(session_id)
        if session is None:
            return None
        if time.time() - session.last_seen > self._ttl_s:
            self._sessions.pop(session_id, None)
            session.close()
            return None
        session.touch()
        return session

    def evict_expired(self) -> int:
        now = time.time()
        expired = [sid for sid, s in self._sessions.items() if now - s.last_seen > self._ttl_s]
        for sid in expired:
            gone = self._sessions.pop(sid, None)
            if gone is not None:
                gone.close()
        return len(expired)

    def __len__(self) -> int:
        return len(self._sessions)

    @property
    def capacity(self) -> int:
        return self._max

    async def _reap_forever(self) -> None:
        while True:
            await asyncio.sleep(60)
            self.evict_expired()

    def start(self) -> None:
        if self._reaper is None:
            self._reaper = asyncio.create_task(self._reap_forever())

    async def stop(self) -> None:
        if self._reaper is not None:
            self._reaper.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._reaper
            self._reaper = None
