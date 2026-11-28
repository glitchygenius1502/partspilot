"""Dev helper: play the demo moments and print what the optimizer would change at each one.

Usage: uv run python scripts/dev/opt_story.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.data.generator import build_world
from app.domain.events import Event, EventType
from app.engine.optimizer.run import replan
from app.sim.handlers import ingest
from app.sim.world import World
from app.time_fmt import clock


def play(world: World, step_id: str) -> None:
    step = next(s for s in world.script if s.id == step_id)
    payload = world.script_payloads[step_id]
    ingest(world, Event(type=EventType(step.type), store_id="downtown", t=step.at, payload=payload))


def report(world: World, tag: str) -> None:
    problem, sol = replan(world, "downtown", world.clock.t)
    unscheduled = [world.repair_orders[i].number for i in sol.unscheduled]
    print(
        f"== {tag} @ {clock(world.clock.t)}: {sol.status} in {sol.solve_ms} ms, "
        f"objective ${sol.objective:,.0f}, "
        f"lateness {sol.lateness_minutes} min, churn {sol.churn}, {len(problem.jobs)} jobs, "
        f"off today: {unscheduled} {sol.notes}"
    )
    for jid, pl in sorted(sol.placements.items(), key=lambda kv: kv[1].start):
        ro = world.repair_orders[jid]
        if (ro.tech_id, ro.start) == (pl.tech_id, pl.start) and pl.bay_id in ("overflow", ro.bay_id):
            continue
        before = f"{ro.tech_id}/{ro.bay_id} {clock(ro.start) if ro.start else '-'}"
        print(
            f"   RO {ro.number:7} {before:34} -> {pl.tech_id}/{pl.bay_id} {clock(pl.start)}-{clock(pl.end)}"
        )
    for key, option in sol.choices.items():
        print(f"   parts for RO {world.repair_orders[key[0]].number}: {option}")


if __name__ == "__main__":
    w = build_world()
    play(w, "book-brakes")
    report(w, "after booking")
    play(w, "water-pump")
    report(w, "after water pump")
