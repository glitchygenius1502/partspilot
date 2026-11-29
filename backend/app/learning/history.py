"""Shop history for the learning loop: many ordinary days at the main store, run the way dealers
work today (no PartsPilot), recorded the way a DMS would remember them.

Each day keeps its shortage episodes, the parts its jobs needed, and, for every job that could
have turned up extra work, what the rule of thumb expected and what was actually found.

    uv run python -m app.learning.history --days 60
    uv run python -m app.learning.train
"""

from __future__ import annotations

import argparse
import json
import os
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import Any

HISTORY = Path(__file__).resolve().parents[1] / "data" / "reports" / "history.json"


def collect(seed: int) -> dict[str, Any]:
    os.environ.setdefault("PP_SOLVER_DETERMINISTIC", "1")
    from app.data.generator import build_random_day
    from app.domain.models import PayType, ROStatus
    from app.engine.addons import likely_addons
    from app.sim.disruptions import random_agenda
    from app.sim.headless import People, Reactive, run_day

    world = build_random_day(seed)
    triggers = random_agenda(world, seed)
    main = world.main_store_id
    # What could be found on each job, as the rule of thumb sees it before the day starts.
    exposed: dict[str, list[dict[str, Any]]] = {}
    for ro in world.ros_for(main):
        if ro.pay_type != PayType.CUSTOMER or ro.is_flex:
            continue
        vehicle = world.vehicles[ro.vehicle_vin]
        for rank, guess in enumerate(likely_addons(world, ro, vehicle, learned=False)[:2]):
            exposed.setdefault(ro.id, []).append(
                {
                    "rule": guess.rule_key,
                    "op": guess.op_code,
                    "rank": rank,
                    "rule_p": guess.rule_probability,
                    "miles": vehicle.mileage,
                    "year": vehicle.year,
                }
            )
    run_day(world, Reactive(People(seed)), triggers)

    worked = {s.ro_id for s in world.work_log}
    addons = []
    for ro_id, candidates in exposed.items():
        if ro_id not in worked:
            continue  # the car never made it onto a lift, so nothing could be found
        found = {ln.op_code for ln in world.repair_orders[ro_id].lines if ln.added_mid_repair}
        addons += [{**c, "found": c["op"] in found} for c in candidates]
    demand: Counter[str] = Counter()
    for ro in world.ros_for(main):
        if ro.status in (ROStatus.NO_SHOW, ROStatus.CANCELLED):
            continue
        for ln in ro.lines:
            if ln.authorized and ln.op_code not in ro.declined:
                for lp in ln.parts:
                    demand[lp.part_no] += lp.qty

    def line_of(ro_id: str, line_id: str) -> tuple[str, float]:
        ln = next((x for x in world.repair_orders[ro_id].lines if x.id == line_id), None)
        return (ln.op_code, ln.flat_rate_hours) if ln else ("", 0.0)

    shortages = [
        {
            "op": line_of(e.ro_id, e.line_id)[0],
            "hours": line_of(e.ro_id, e.line_id)[1],  # the labor this stall put at risk
            "part_no": e.part_no,
            "part_class": world.parts[e.part_no].part_class,
            "checkpoint": str(e.checkpoint),
            "detected_at": e.detected_at,
            "job_start": e.job_start,
            "sourced_at": e.sourced_at,
            "source": e.source_kind,
            "arrived_at": e.arrived_at,
            "freight": round(e.freight, 2),
        }
        for e in world.shortages
        if e.store_id == main
    ]
    store = world.stores[main]
    return {
        "seed": seed,
        "store_id": main,
        "close": store.close_time,
        "labor_rate": store.labor_rate,
        "gp_pct": store.labor_gp_pct,
        "shortages": shortages,
        "demand": dict(demand),
        "addons": addons,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=60)
    parser.add_argument("--first-seed", type=int, default=5000)  # not the Monte Carlo's days
    parser.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2) - 2))
    parser.add_argument("--out", type=Path, default=HISTORY)
    args = parser.parse_args()
    started = time.perf_counter()
    seeds = [args.first_seed + i for i in range(args.days)]
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        days = list(pool.map(collect, seeds, chunksize=1))
    out = {
        "generated_by": "app.learning.history",
        "policy": "reactive (how the store worked before PartsPilot)",
        "first_seed": args.first_seed,
        "days": days,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(out, separators=(",", ":")))
    shortages = sum(len(d["shortages"]) for d in days)
    jobs = sum(len(d["addons"]) for d in days)
    took = time.perf_counter() - started
    print(f"{len(days)} days in {took:.0f}s: {shortages} shortages, {jobs} add-on chances")


if __name__ == "__main__":
    main()
