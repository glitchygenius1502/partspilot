"""A small in-memory rate limit for the one anonymous write: starting a demo session.

Sessions are whole simulated dealerships, so creating them is the expensive, abusable call. Each
client gets a few a minute, and the server as a whole a bounded number, on top of the session cap.
"""

from __future__ import annotations

import time
from collections import deque


class RateLimit:
    def __init__(self, per_client: int, total: int, window_s: float = 60.0) -> None:
        self.per_client, self.total, self.window = per_client, total, window_s
        self._by_client: dict[str, deque[float]] = {}
        self._all: deque[float] = deque()
        self._swept = time.monotonic()

    def _trim(self, q: deque[float], now: float) -> None:
        while q and now - q[0] >= self.window:
            q.popleft()

    def check(self, client: str) -> float | None:
        """None if allowed (and counted); otherwise the seconds to wait."""
        now = time.monotonic()
        if now - self._swept >= self.window:  # once a window: forget clients with nothing recent
            for q in self._by_client.values():
                self._trim(q, now)
            self._by_client = {k: q for k, q in self._by_client.items() if q}
            self._swept = now
        mine = self._by_client.setdefault(client, deque())
        self._trim(mine, now)
        self._trim(self._all, now)
        for q, limit in ((mine, self.per_client), (self._all, self.total)):
            if len(q) >= limit:
                return max(1.0, self.window - (now - q[0]))
        mine.append(now)
        self._all.append(now)
        return None
