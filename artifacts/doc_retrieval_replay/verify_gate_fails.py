"""Prove the regression gate actually fails when the numbers move.

A gate that has only ever printed PASS is indistinguishable from a gate that
always prints PASS. This injects three violations into a temporary copy of the
baseline and checks that `compare()` reports each one:

  1. a column numerator lowered (simulating a real regression),
  2. a single case losing a hit it used to have,
  3. an unreadable/absent mode.
"""

from __future__ import annotations

import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from regression_gate import DEFAULT_BASELINE, CASE_COLUMNS, compare  # noqa: E402


def main() -> int:
    if not DEFAULT_BASELINE.is_file():
        print("baseline missing; run with --write-baseline first")
        return 2
    baseline = json.loads(DEFAULT_BASELINE.read_text(encoding="utf-8"))
    # Deep-copy on both sides: sharing row objects between baseline and current
    # makes a "mutation" invisible, which is what made this self-check pass
    # vacuously the first time.
    current = {
        mode: {
            "summary": copy.deepcopy(baseline["modes"][mode]["summary"]),
            "rows": copy.deepcopy(baseline["modes"][mode]["rows"]),
        }
        for mode in baseline["modes"]
    }

    failures = 0

    # 0: an untouched copy must pass.
    problems = compare(baseline=baseline, current=current)
    if problems:
        print(f"FAIL: identical data reported problems: {problems}")
        failures += 1
    else:
        print("ok  identical data passes")

    # 1: lower a column numerator.
    broken = copy.deepcopy(current)
    broken["refs"]["summary"]["file_hits"] -= 1
    problems = compare(baseline=baseline, current=broken)
    if any("file_hits regressed" in p for p in problems):
        print(f"ok  lowered column detected: {problems[0]}")
    else:
        print(f"FAIL: lowered column not detected: {problems}")
        failures += 1

    # 2: a single case loses a hit.
    broken = copy.deepcopy(current)
    target = None
    for row in broken["refs"]["rows"]:
        if row.get("file_hit"):
            row["file_hit"] = False
            target = row["case_id"]
            break
    problems = compare(baseline=baseline, current=broken)
    if any(target and target in p for p in problems):
        print(f"ok  per-case loss detected ({target})")
    else:
        print(f"FAIL: per-case loss not detected: {problems}")
        failures += 1

    # 3: a missing mode.
    broken = copy.deepcopy(current)
    broken.pop("snippet")
    problems = compare(baseline=baseline, current=broken)
    if any("snippet" in p for p in problems):
        print(f"ok  missing mode detected: {problems[0]}")
    else:
        print(f"FAIL: missing mode not detected: {problems}")
        failures += 1

    print()
    if failures:
        print(f"{failures} check(s) FAILED -- the gate is not trustworthy")
        return 1
    print("all gate self-checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
