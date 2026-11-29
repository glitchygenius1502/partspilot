"""Learn add-on rates from history: how often each "while you're in there" finding really happens.

Each rule of thumb starts as a prior worth a few jobs; every recorded job where it could have
applied moves the rate toward what was actually found. Scored on the last fifth of the days, which
the fit never sees, against the rule of thumb alone.

    uv run python -m app.learning.train
"""

from __future__ import annotations

import json
import math
from collections import defaultdict
from pathlib import Path
from typing import Any

from app.learning.history import HISTORY

MODELS = Path(__file__).resolve().parents[1] / "data" / "reports" / "models.json"
PRIOR_JOBS = 8.0  # how much the rule of thumb is worth, in jobs
HOLDOUT = 0.2


def fit(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Beta-binomial per rule, centred on the rule's own rate."""
    by_rule: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for r in rows:
        by_rule[r["rule"]].append(r)
    out: dict[str, dict[str, Any]] = {}
    for rule, rs in by_rule.items():
        p0 = float(rs[0]["rule_p"])
        n, k = len(rs), sum(1 for r in rs if r["found"])
        a, b = PRIOR_JOBS * p0 + k, PRIOR_JOBS * (1 - p0) + n - k
        mean = a / (a + b)
        sd = math.sqrt(a * b / ((a + b) ** 2 * (a + b + 1)))
        out[rule] = {
            "op": rs[0]["op"],
            "rule": p0,
            "rate": round(mean, 4),
            "ci95": [round(max(0.0, mean - 1.96 * sd), 4), round(min(1.0, mean + 1.96 * sd), 4)],
            "n": n,
            "k": k,
            "observed": round(k / n, 4) if n else None,
        }
    return out


def _brier(pairs: list[tuple[float, bool]]) -> float:
    return sum((p - y) ** 2 for p, y in pairs) / max(1, len(pairs))


def _logloss(pairs: list[tuple[float, bool]]) -> float:
    eps = 1e-6
    return -sum(math.log(max(eps, p if y else 1 - p)) for p, y in pairs) / max(1, len(pairs))


def train(history: dict[str, Any]) -> dict[str, Any]:
    days = history["days"]
    cut = max(1, int(len(days) * (1 - HOLDOUT)))
    train_rows = [r for d in days[:cut] for r in d["addons"]]
    test_rows = [r for d in days[cut:] for r in d["addons"]]
    fitted = fit(train_rows)
    rule_pairs = [(float(r["rule_p"]), bool(r["found"])) for r in test_rows]
    learned_pairs = [
        (float(fitted[r["rule"]]["rate"]) if r["rule"] in fitted else float(r["rule_p"]), bool(r["found"]))
        for r in test_rows
    ]
    calibration = []
    for lo in (0.0, 0.1, 0.2, 0.35):
        hi = {0.0: 0.1, 0.1: 0.2, 0.2: 0.35, 0.35: 1.01}[lo]
        bucket = [(p, y) for p, y in learned_pairs if lo <= p < hi]
        if bucket:
            calibration.append(
                {
                    "range": [lo, min(hi, 1.0)],
                    "predicted": round(sum(p for p, _ in bucket) / len(bucket), 4),
                    "observed": round(sum(1 for _, y in bucket if y) / len(bucket), 4),
                    "jobs": len(bucket),
                }
            )
    final = fit([r for d in days for r in d["addons"]])  # what the product uses: every day
    return {
        "generated_by": "app.learning.train",
        "history_days": len(days),
        "addon": {
            "method": f"Beta-binomial per rule, prior worth {PRIOR_JOBS:.0f} jobs at the rule's own rate",
            "rules": final,
            "holdout": {
                "train_days": cut,
                "test_days": len(days) - cut,
                "jobs": len(test_rows),
                "found": sum(1 for r in test_rows if r["found"]),
                "brier_rule": round(_brier(rule_pairs), 4),
                "brier_learned": round(_brier(learned_pairs), 4),
                "logloss_rule": round(_logloss(rule_pairs), 4),
                "logloss_learned": round(_logloss(learned_pairs), 4),
            },
            "calibration": calibration,
        },
    }


def main() -> None:
    history = json.loads(HISTORY.read_text())
    models = train(history)
    MODELS.write_text(json.dumps(models, indent=1))
    h = models["addon"]["holdout"]
    print(
        f"add-on rates from {models['history_days']} days: Brier {h['brier_rule']} (rule of thumb) → "
        f"{h['brier_learned']} (learned) on {h['jobs']} held-out jobs"
    )
    for key, r in sorted(models["addon"]["rules"].items(), key=lambda kv: -kv[1]["n"]):
        print(f"  {key:40} rule {r['rule']:.2f} → learned {r['rate']:.2f} (seen {r['k']}/{r['n']})")


if __name__ == "__main__":
    main()
