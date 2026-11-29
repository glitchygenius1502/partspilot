"""Agent eval: does PartsPilot reach for the right tool, in English, Spanish and Hindi?

uv run python -m app.agent.eval            # offline intent parser only (no API calls)
uv run python -m app.agent.eval --llm      # also the live model chain (uses the Gemini quota)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from pathlib import Path
from typing import Any

import yaml
from google.genai import types

from app.agent import fallback
from app.agent.provider import GeminiProvider, ModelFailed, StepOutput
from app.agent.runtime import SYSTEM, declarations
from app.config import get_settings

CASES = Path(__file__).resolve().parents[2] / "evals" / "utterances.yaml"
REPORT = Path(__file__).resolve().parents[1] / "data" / "reports" / "agent_eval.json"
CONTEXT = "[Service Manager at Downtown; shop time 10:25 AM; on screen: control_tower]"


def load() -> list[dict[str, Any]]:
    cases: list[dict[str, Any]] = yaml.safe_load(CASES.read_text())
    return cases


def judge(case: dict[str, Any], tool: str | None, args: dict[str, Any]) -> tuple[bool, bool]:
    """(right tool, right key arguments)."""
    ok_tool = tool == case["tool"] or tool in case.get("also", [])
    want = case.get("args", {})
    ok_args = ok_tool and all(
        str(args.get(k, "")).upper().removeprefix("RO").strip() == str(v)
        for k, v in want.items()
        if tool == case["tool"] or k == "ro_number"
    )
    return ok_tool, ok_args


def score(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Accuracy over the cases a model actually answered; unanswered ones (quota, outage) are counted
    separately rather than as wrong answers."""
    out: dict[str, Any] = {}
    for lang in ("en", "es", "hi", "all"):
        mine = [r for r in rows if lang == "all" or r["lang"] == lang]
        answered = [r for r in mine if r.get("answered", True)]
        if answered:
            out[lang] = {
                "cases": len(mine),
                "answered": len(answered),
                "tool_accuracy": round(sum(r["tool_ok"] for r in answered) / len(answered), 3),
                "arg_accuracy": round(sum(r["args_ok"] for r in answered) / len(answered), 3),
            }
    return out


def offline(cases: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows = []
    for c in cases:
        intent = fallback.parse(c["text"])
        ok_tool, ok_args = judge(c, intent.tool, intent.args)
        rows.append(
            {
                "lang": c["lang"],
                "text": c["text"],
                "expected": c["tool"],
                "got": intent.tool,
                "tool_ok": ok_tool,
                "args_ok": ok_args,
            }
        )
    return rows


async def live(cases: list[dict[str, Any]], delay: float) -> list[dict[str, Any]]:
    provider = GeminiProvider(get_settings())
    decls = declarations()
    rows = []
    for c in cases:
        got: str | None = None
        args: dict[str, Any] = {}
        model: str | None = None
        ms = 0
        for m in provider.available():
            t0 = time.perf_counter()
            try:
                contents = [
                    types.Content(role="user", parts=[types.Part.from_text(text=f"{CONTEXT}\n{c['text']}")])
                ]
                async for piece in provider.step(m, SYSTEM, contents, decls):
                    if isinstance(piece, StepOutput) and piece.calls:
                        got, args = piece.calls[0]
                model, ms = m, round((time.perf_counter() - t0) * 1000)
                break
            except ModelFailed:
                continue
        ok_tool, ok_args = judge(c, got, args)
        rows.append(
            {
                "lang": c["lang"],
                "text": c["text"],
                "expected": c["tool"],
                "got": got,
                "args": args,
                "model": model,
                "ms": ms,
                "tool_ok": ok_tool,
                "args_ok": ok_args,
                "answered": model is not None,
            }
        )
        await asyncio.sleep(delay)
    return rows


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--llm", action="store_true", help="also evaluate the live model chain")
    parser.add_argument("--delay", type=float, default=4.0, help="seconds between live calls (free-tier RPM)")
    args = parser.parse_args()
    cases = load()
    report: dict[str, Any] = {"cases": len(cases), "offline": {"rows": offline(cases)}}
    report["offline"]["score"] = score(report["offline"]["rows"])
    if args.llm:
        rows = asyncio.run(live(cases, args.delay))
        report["llm"] = {"models": get_settings().llm_models, "rows": rows, "score": score(rows)}
    REPORT.write_text(json.dumps(report, indent=1, ensure_ascii=False))
    for kind in ("offline", "llm"):
        if kind in report:
            s = report[kind]["score"]
            print(
                kind,
                " · ".join(
                    f"{k}: tool {v['tool_accuracy']:.0%}, args {v['arg_accuracy']:.0%} "
                    f"({v['answered']}/{v['cases']})"
                    for k, v in s.items()
                ),
            )
    misses = [r for r in report["offline"]["rows"] if not r["args_ok"]]
    for r in misses:
        print("  offline miss:", r["lang"], r["text"], "->", r["got"])
    for r in report.get("llm", {}).get("rows", []):
        if r.get("answered") and not r["args_ok"]:
            print("  llm miss:", r["lang"], r["text"], "->", r["got"], r.get("args"))


if __name__ == "__main__":
    main()
