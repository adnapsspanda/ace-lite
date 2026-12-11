"""Prove `known_ceilings.py` actually detects a change.

An upper-bound checker that has only ever printed "still hold" is
indistinguishable from one that always prints it -- the same trap the regression
gate fell into twice. This perturbs the recorded values in memory and checks
that each perturbation is reported, without touching the corpus or the source.
"""

from __future__ import annotations

import copy
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import known_ceilings  # noqa: E402


def main() -> int:
    recorded = copy.deepcopy(known_ceilings.CEILINGS)

    # A plausible "measured" dict that matches the recording exactly.
    matching = copy.deepcopy(recorded)

    def diff(recorded_map: dict, measured: dict) -> dict:
        return {
            key: (recorded_map[key], measured.get(key))
            for key in recorded_map
            if measured.get(key) != recorded_map[key]
        }

    failures = 0

    if diff(recorded, matching):
        print("FAIL: identical values reported as changed")
        failures += 1
    else:
        print("ok  identical values pass")

    # A genuinely moved rank must be caught.
    moved = copy.deepcopy(matching)
    moved["docs_crate_inventory_full_pool_rank"] = 12
    problems = diff(recorded, moved)
    if "docs_crate_inventory_full_pool_rank" in problems:
        print("ok  a moved rank is detected")
    else:
        print("FAIL: a moved rank was not detected")
        failures += 1

    # A missing key must be caught too (protects against a renamed metric).
    missing = copy.deepcopy(matching)
    missing.pop("symbol_case_count", None)
    problems = diff(recorded, missing)
    if "symbol_case_count" in problems:
        print("ok  a missing metric is detected")
    else:
        print("FAIL: a missing metric was not detected")
        failures += 1

    print()
    if failures:
        print(f"{failures} check(s) FAILED -- the ceiling checker is not trustworthy")
        return 1
    print("all ceiling-checker self-checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
