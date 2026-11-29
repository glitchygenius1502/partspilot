"""The landing page's numbers: public, aggregate results from the synthetic evaluation.

Unauthenticated on purpose: it's what the public landing page shows anyone (no session data, no
per-customer anything, only the summary of reports already in the repository).
"""

from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Response

from app.domain.base import ApiModel

router = APIRouter(prefix="/api/public", tags=["public"])
REPORTS = Path(__file__).resolve().parents[1] / "data" / "reports"


class Range(ApiModel):
    mean: float
    lo: float
    hi: float


class BeforeAfter(ApiModel):
    before: float
    after: float


class PublicSummary(ApiModel):
    days: int
    gp_per_day: Range
    gp_per_year: Range
    promises_kept: BeforeAfter
    stalls_per_day: BeforeAfter
    minutes_to_source: BeforeAfter
    idle_hours_per_day: BeforeAfter
    caught_early: float
    days_won: int
    agent_cases: int
    agent_tool_accuracy: float
    agent_languages: int
    addon_brier: BeforeAfter


def _read(name: str) -> dict[str, Any]:
    try:
        data: dict[str, Any] = json.loads((REPORTS / name).read_text())
        return data
    except (OSError, ValueError):
        return {}


@lru_cache(maxsize=1)
def summary() -> PublicSummary:
    impact, agent, models = _read("impact_report.json"), _read("agent_eval.json"), _read("models.json")
    pol, delta = impact["policies"], impact["delta"]

    def ba(metric: str) -> BeforeAfter:
        return BeforeAfter(before=pol["reactive"][metric]["mean"], after=pol["partspilot"][metric]["mean"])

    gp = delta["labor_gross_profit"]
    year = impact["annual_labor_gp"]
    rows = impact.get("per_day", [])
    won = sum(1 for r in rows if r["partspilot"]["labor_gross_profit"] > r["reactive"]["labor_gross_profit"])
    score = agent.get("llm", {}).get("score", {}).get("all", {})
    hold = models.get("addon", {}).get("holdout", {})
    return PublicSummary(
        days=impact["days"],
        gp_per_day=Range(mean=gp["mean"], lo=gp["ci95"][0], hi=gp["ci95"][1]),
        gp_per_year=Range(mean=year["mean"], lo=year["lo"], hi=year["hi"]),
        promises_kept=ba("promise_kept_rate"),
        stalls_per_day=ba("stalls"),
        minutes_to_source=ba("median_time_to_source"),
        idle_hours_per_day=ba("idle_tech_hours"),
        caught_early=pol["partspilot"]["caught_early_rate"]["mean"],
        days_won=won,
        agent_cases=int(score.get("cases", 0)),
        agent_tool_accuracy=float(score.get("tool_accuracy", 0.0)),
        agent_languages=len([k for k in agent.get("llm", {}).get("score", {}) if k != "all"]),
        addon_brier=BeforeAfter(before=hold.get("brier_rule", 0.0), after=hold.get("brier_learned", 0.0)),
    )


@router.get("/summary", response_model=PublicSummary)
async def public_summary(response: Response) -> PublicSummary:
    response.headers["Cache-Control"] = "public, max-age=300"
    return summary()
