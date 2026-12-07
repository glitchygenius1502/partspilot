"""Monte Carlo: many ordinary days, each run the way dealers work today and with PartsPilot.

Every seed is one day (its own appointments, stock, walk-ins, findings and supplier answers) played
twice. Results are paired per day, so the difference is measured on identical days.

    uv run python -m app.sim.montecarlo --days 100 --workers 8
"""

from __future__ import annotations

import argparse
import json
import math
import os
import statistics
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPORT = Path(__file__).resolve().parents[1] / "data" / "reports" / "impact_report.json"
METRICS = [
    "idle_tech_hours",
    "flagged_hours",
    "labor_gross_profit",
    "promise_kept_rate",
    "stalls",
    "stall_minutes",
    "shortages",
    "caught_early_rate",
    "median_time_to_source",
    "expedite_freight",
    "unplanned_pushes",
    "customer_moves",
    "jobs_done",
]
WORKING_DAYS = 300  # a year of service days for one store


def run_one(args: tuple[int, str]) -> dict[str, Any]:
    os.environ.setdefault("PP_SOLVER_DETERMINISTIC", "1")
    from app.data.generator import build_random_day
    from app.sim.disruptions import random_agenda
    from app.sim.headless import Copilot, People, Reactive, run_day

    seed, policy = args
    started = time.perf_counter()
    world = build_random_day(seed)
    triggers = random_agenda(world, seed)
    runner = (Reactive if policy == "reactive" else Copilot)(People(seed))
    kpis = run_day(world, runner, triggers)
    return {
        "seed": seed,
        "policy": policy,
        "seconds": round(time.perf_counter() - started, 2),
        "triggers": {k: sum(1 for t in triggers if t.kind == k) for k in sorted({t.kind for t in triggers})},
        "kpis": kpis.model_dump(),
    }


def summarize(values: list[float]) -> dict[str, Any]:
    vals = sorted(v for v in values if v is not None and not math.isnan(v))
    if not vals:
        return {"n": 0}
    mean = statistics.fmean(vals)
    sd = statistics.stdev(vals) if len(vals) > 1 else 0.0
    half = 1.96 * sd / math.sqrt(len(vals)) if len(vals) > 1 else 0.0

    def q(p: float) -> float:
        k = (len(vals) - 1) * p
        lo, hi = math.floor(k), math.ceil(k)
        return vals[lo] + (vals[hi] - vals[lo]) * (k - lo)

    return {
        "n": len(vals),
        "mean": round(mean, 3),
        "sd": round(sd, 3),
        "ci95": [round(mean - half, 3), round(mean + half, 3)],
        "p10": round(q(0.1), 3),
        "p50": round(q(0.5), 3),
        "p90": round(q(0.9), 3),
        "min": round(vals[0], 3),
        "max": round(vals[-1], 3),
    }


def build_report(rows: list[dict[str, Any]], days: int, started: float) -> dict[str, Any]:
    by: dict[str, dict[int, dict[str, Any]]] = {"reactive": {}, "partspilot": {}}
    for r in rows:
        by[r["policy"]][r["seed"]] = r["kpis"]
    seeds = sorted(set(by["reactive"]) & set(by["partspilot"]))
    out: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        "days": len(seeds),
        "seconds": round(time.perf_counter() - started, 1),
        "method": (
            "Each day is a seeded, synthetic service day at the Downtown store (about 55 repair orders, "
            "8 technicians, real-world part numbers and stock levels from the generator, walk-ins, no-shows, "
            "inspection findings, phantom stock and the odd sick technician). The same day is run twice: "
            "once the way dealers work today and once with PartsPilot, with the same suppliers and "
            "customers giving the same answers. Differences are paired per day."
        ),
        "assumptions": {
            "baseline": [
                "Shortages are found when the technician goes to pick the part.",
                "The parts counter starts sourcing 30–60 minutes after a stall and takes the first source "
                "that has it (OEM first; a sister store by phone about a third of the time).",
                "Parts for work found mid-repair are ordered once the customer approves by phone.",
                "Nothing is reserved ahead; nobody re-plans the day. Half the time an advisor fills a gap "
                "or a foreman hands an idle tech backlog work.",
            ],
            "partspilot": [
                "Auto mode at Downtown with the default guardrails; the service manager clears the inbox "
                "within about 5 minutes; customers answer texts; the counter does count tasks.",
                "Re-plans run after a material change and are kept only when they lower a simple cost "
                "of late customers, stalls and idle time.",
            ],
            "economics": (
                "Labour gross profit = flagged hours × ₹1,200 labour rate × 60% "
                "(a typical Indian authorised workshop; an assumption)."
            ),
            "annualized": f"{WORKING_DAYS} service days a year for one store.",
            "synthetic": "All data is synthetic; the generating rules are documented in the repository.",
        },
        "policies": {},
        "delta": {},
        "per_day": [],
    }
    for policy in ("reactive", "partspilot"):
        out["policies"][policy] = {m: summarize([by[policy][s][m] for s in seeds]) for m in METRICS}
    for m in METRICS:
        diffs = [
            by["partspilot"][s][m] - by["reactive"][s][m]
            for s in seeds
            if by["partspilot"][s][m] is not None and by["reactive"][s][m] is not None
        ]
        out["delta"][m] = summarize(diffs)
    gp = out["delta"]["labor_gross_profit"]
    if gp.get("n"):
        out["annual_labor_gp"] = {
            k: round(v * WORKING_DAYS)
            for k, v in (("mean", gp["mean"]), ("lo", gp["ci95"][0]), ("hi", gp["ci95"][1]))
        }
    for s in seeds:
        out["per_day"].append({"seed": s, "reactive": by["reactive"][s], "partspilot": by["partspilot"][s]})
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=100)
    parser.add_argument("--first-seed", type=int, default=1000)
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    parser.add_argument("--out", type=Path, default=REPORT)
    args = parser.parse_args()
    started = time.perf_counter()
    jobs = [(args.first_seed + i, p) for i in range(args.days) for p in ("partspilot", "reactive")]
    rows: list[dict[str, Any]] = []
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        for n, row in enumerate(pool.map(run_one, jobs, chunksize=1), start=1):
            rows.append(row)
            if n % 10 == 0 or n == len(jobs):
                print(f"{n}/{len(jobs)} runs ({time.perf_counter() - started:.0f}s)", flush=True)
    report = build_report(rows, args.days, started)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, indent=1))
    d = report["delta"]
    gp = d["labor_gross_profit"]
    print(
        f"{report['days']} days in {report['seconds']}s · labor GP {gp['mean']:+.0f}/day "
        f"(95% CI {gp['ci95']}) · idle {d['idle_tech_hours']['mean']:+.1f} h · "
        f"promises kept {d['promise_kept_rate']['mean'] * 100:+.1f} pts"
    )


if __name__ == "__main__":
    main()
