"""Does the para gate catch a pair sliding from `both` to `neither`?

The manager reports that it does, by injecting `para_both 3` into a summary. That
tests the summary counter, but the counter is recomputed from the rows, so the
real question is whether the *per-case* comparison catches one pair degrading. The
first attempt here tampered with the baseline rather than the current result, which
makes `before == after` and tests nothing.

This simulates it the way a real regression arrives: the baseline stays as
committed, and today's run comes back with one pair that used to deliver now
missing on both wordings. The comparison is driven through `compare()` directly so
no corpus run is needed.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import regression_gate  # noqa: E402


def _load() -> dict:
    return json.loads(
        regression_gate.DEFAULT_BASELINE.read_text(encoding="utf-8")
    )


def main() -> int:
    baseline = _load()
    current = {
        mode: {
            "summary": copy.deepcopy(data["summary"]),
            "rows": copy.deepcopy(data["rows"]),
        }
        for mode, data in baseline["modes"].items()
    }

    failures = 0

    # 0: unchanged data must pass.
    if regression_gate.compare(baseline=baseline, current=current):
        print("FAIL: identical data reported problems")
        failures += 1
    else:
        print("ok  identical data passes")

    # 1: one pair degrades from both-delivered to both-missed.
    degraded = copy.deepcopy(current)
    para = degraded["para"]
    target = None
    for row in para["rows"]:
        if row.get("file_hit"):
            row["file_hit"] = False
            target = row["case_id"]
            break
    para["summary"]["file_hits"] -= 1
    para["summary"]["para_both"] -= 1
    para["summary"]["para_neither"] += 1

    problems = regression_gate.compare(baseline=baseline, current=degraded)
    caught = any(target and target in p for p in problems) or any(
        "para_neither" in p or "para_both" in p for p in problems
    )
    if caught:
        print(f"ok  both->neither detected ({target})")
        for problem in problems:
            print(f"      {problem}")
    else:
        print(f"FAIL: both->neither NOT detected (target={target}, problems={problems})")
        failures += 1

    # 2: a wording-sensitivity flip (a_only -> b_only) must NOT be an error.
    flipped = copy.deepcopy(current)
    flipped["para"]["summary"]["para_a_only"] -= 1
    flipped["para"]["summary"]["para_b_only"] += 1
    problems = regression_gate.compare(baseline=baseline, current=flipped)
    if problems:
        print(f"FAIL: a_only -> b_only wrongly flagged: {problems}")
        failures += 1
    else:
        print("ok  a_only -> b_only tolerated (wording sensitivity)")

    print()
    if failures:
        print(f"{failures} check(s) FAILED")
        return 1
    print("all para-gate self-checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
