"""Load test: N parallel demo sessions running typical flows, against a running server.

Each virtual user starts a session and, round after round, reads the board, books the morning's
brake job, re-plans the day (a CP-SAT solve), asks the agent (offline engine), quotes a walk-in,
throws a curveball (the dispatcher re-plans on its own), steps the clock and reads the lot. A probe
hits /api/health throughout: if solves starved the event loop, its latency would show it.

    uv run uvicorn app.main:app --host 127.0.0.1 --port 8020 &   # GEMINI_API_KEY= for no LLM calls
    uv run python scripts/load_test.py --base http://127.0.0.1:8020 --users 5 --rounds 3
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import time
from collections import defaultdict
from pathlib import Path

import httpx

REPORT = Path(__file__).resolve().parents[1] / "app" / "data" / "reports" / "load_report.json"
timings: dict[str, list[float]] = defaultdict(list)
errors: dict[str, int] = defaultdict(int)


async def call(
    c: httpx.AsyncClient, name: str, method: str, path: str, **kw: object
) -> httpx.Response | None:
    t0 = time.perf_counter()
    try:
        r = await c.request(method, path, **kw)  # type: ignore[arg-type]
        if r.status_code >= 400:
            errors[f"{name} {r.status_code}"] += 1
            return None
        return r
    except httpx.HTTPError as exc:
        errors[f"{name} {type(exc).__name__}"] += 1
        return None
    finally:
        timings[name].append((time.perf_counter() - t0) * 1000)


async def user(base: str, rounds: int, n: int) -> None:
    async with httpx.AsyncClient(base_url=base, timeout=60) as c:
        r = await call(c, "session", "POST", "/api/sessions", json={"persona_id": "sm-downtown"})
        if r is None:
            return
        c.headers["Authorization"] = f"Bearer {r.json()['token']}"
        for i in range(rounds):
            for _ in range(3):
                await call(c, "board", "GET", "/api/stores/downtown/board")
            if i == 0:
                await call(c, "script", "POST", "/api/scenario/script/book-brakes")
            await call(c, "plan (solve)", "POST", "/api/stores/downtown/plan", json={})
            plans = await call(c, "board", "GET", "/api/stores/downtown/plans/latest")
            if plans is not None and plans.json():
                await call(c, "discard", "POST", f"/api/plans/{plans.json()['id']}/discard")
            await call(
                c,
                "agent turn",
                "POST",
                "/api/agent/turn",
                json={"text": "What's at risk today?", "offline": True},
            )
            await call(
                c,
                "walk-in quote",
                "POST",
                "/api/stores/downtown/intake/quote",
                json={"model": "Camry", "year": 2019, "concern": "brakes grinding", "waiter": True},
            )
            await call(
                c,
                "disruption",
                "POST",
                "/api/sim/disruptions",
                json={"kind": ["no_show", "walk_in", "inspection_addon"][(n + i) % 3]},
            )
            await call(c, "agents", "GET", "/api/stores/downtown/agents")
            await call(c, "clock step", "POST", "/api/sim/clock", json={"action": "step", "minutes": 30})
            await call(c, "lot", "GET", "/api/stores/downtown/lot")


async def probe(base: str, stop: asyncio.Event) -> None:
    async with httpx.AsyncClient(base_url=base, timeout=30) as c:
        while not stop.is_set():
            await call(c, "health (loop probe)", "GET", "/api/health")
            await asyncio.sleep(0.2)


def pct(values: list[float], p: float) -> float:
    s = sorted(values)
    return s[min(len(s) - 1, round(p / 100 * (len(s) - 1)))]


async def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://127.0.0.1:8020")
    parser.add_argument("--users", type=int, default=5)
    parser.add_argument("--rounds", type=int, default=3)
    args = parser.parse_args()
    stop = asyncio.Event()
    started = time.perf_counter()
    prober = asyncio.create_task(probe(args.base, stop))
    await asyncio.gather(*(user(args.base, args.rounds, n) for n in range(args.users)))
    stop.set()
    await prober
    wall = time.perf_counter() - started
    rows = {
        name: {
            "n": len(v),
            "p50_ms": round(statistics.median(v)),
            "p95_ms": round(pct(v, 95)),
            "max_ms": round(max(v)),
        }
        for name, v in sorted(timings.items())
    }
    report = {
        "users": args.users,
        "rounds": args.rounds,
        "wall_s": round(wall, 1),
        "endpoints": rows,
        "errors": dict(errors),
    }
    REPORT.write_text(json.dumps(report, indent=1) + "\n")
    print(f"{args.users} users x {args.rounds} rounds in {wall:.1f}s; errors: {dict(errors) or 'none'}")
    print(f"{'endpoint':22} {'n':>4} {'p50':>7} {'p95':>7} {'max':>7}")
    for name, r in rows.items():
        print(f"{name:22} {r['n']:>4} {r['p50_ms']:>6}ms {r['p95_ms']:>6}ms {r['max_ms']:>6}ms")


if __name__ == "__main__":
    asyncio.run(main())
