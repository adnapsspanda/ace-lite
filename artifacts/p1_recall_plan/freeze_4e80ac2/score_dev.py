"""Frozen developer-set scorer for B (3d16d29).

Usage:
    python score_dev.py results.json

`results.json` maps arm name -> case id -> {"top8": ["path", ...]}.  The score
is recomputed from the top-8 list alone and checked against dev_metrics.json.
No expected path, weight, or threshold is read from anywhere else, and nothing
here may be tuned on the dev labels: the same formulas must be applied to any
future holdout before its labels are opened.

Metrics (identical to B_REPORT.md):
  rank     1-based position of the first expected path in top8, absent -> 0
  hit@k    any expected path in top-k
  RR       1/rank, absent -> 0
  MRR      mean RR over cases
  noise    1 - |top8 intersect expected| / 8
  evidence 2 KiB/4 KiB coverage over emitted file-head windows (precomputed in
           dev_metrics.json by the frozen evidence evaluator; not re-derived
           from labels here)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
FROZEN = json.loads((HERE / "dev_metrics.json").read_text(encoding="utf-8"))
EXPECTED = FROZEN["expected_paths"]
ARMS = FROZEN["arms"]


def score_case(top8: list[str], expected: list[str]) -> dict:
    ranks = {path: i + 1 for i, path in enumerate(top8) if path in expected}
    first = min(ranks.values()) if ranks else 0
    return {
        "ranks": ranks,
        "first": first,
        "hits": {f"top{k}": bool(first and first <= k) for k in (3, 5, 8)},
        "rr": (1.0 / first) if first else 0.0,
        "noise": 1.0 - (len(set(top8[:8]) & set(expected)) / 8.0),
        "top8": top8[:8],
    }


def score_arm(top8_by_case: dict[str, list[str]]) -> dict:
    per_case = {
        case: score_case(top8_by_case[case], EXPECTED[case])
        for case in EXPECTED
        if case in top8_by_case
    }
    n = len(per_case)
    if n == 0:
        raise ValueError("no scored cases")
    return {
        "per_case": per_case,
        "summary": {
            "cases": n,
            "hit@1": sum(1 for v in per_case.values() if v["first"] == 1),
            "hit@3": sum(1 for v in per_case.values() if v["hits"]["top3"]),
            "hit@5": sum(1 for v in per_case.values() if v["hits"]["top5"]),
            "hit@8": sum(1 for v in per_case.values() if v["hits"]["top8"]),
            "mrr": round(sum(v["rr"] for v in per_case.values()) / n, 4),
            "mean_noise": round(sum(v["noise"] for v in per_case.values()) / n, 4),
        },
    }


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2
    results = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
    failures: list[str] = []
    for arm, rows in results.items():
        top8_by_case = {
            case: (value.get("top8") if isinstance(value, dict) else value)
            for case, value in rows.items()
        }
        got = score_arm(top8_by_case)
        want = ARMS[arm]
        for case, scored in got["per_case"].items():
            reference = want[case]
            if scored["first"] != (reference["first"] or 0):
                failures.append(f"{arm}/{case}: first {scored['first']} != {reference['first']}")
            if scored["hits"] != reference["hits"]:
                failures.append(f"{arm}/{case}: hits differ")
            if abs(scored["rr"] - reference["rr"]) > 1e-3:
                failures.append(f"{arm}/{case}: rr differs")
            if abs(scored["noise"] - reference["noise"]) > 1e-9:
                failures.append(f"{arm}/{case}: noise differs")
        print(arm, json.dumps(got["summary"], sort_keys=True))
    if failures:
        print("\n".join(failures))
        return 1
    print("OK: recomputed top-8 metrics match dev_metrics.json")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
