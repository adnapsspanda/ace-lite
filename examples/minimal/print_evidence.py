#!/usr/bin/env python3
"""Print the ranked evidence from an `ace-lite plan-quick` JSON payload."""

from __future__ import annotations

import json
import sys


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(f"usage: {argv[0]} PLAN_QUICK_JSON", file=sys.stderr)
        return 2

    with open(argv[1], encoding="utf-8") as handle:
        plan = json.load(handle)

    files = plan.get("candidate_files") or []
    details = {
        item.get("path"): item
        for item in plan.get("candidate_details") or []
        if isinstance(item, dict)
    }

    print(f"query: {plan.get('query', '')}")
    print(f"candidates: {len(files)}")
    for position, path in enumerate(files, start=1):
        detail = details.get(path, {})
        role = detail.get("role", "unknown")
        because = detail.get("picked_because", "unknown")
        print(f"  {position}. {path}  [{role}]  picked_because={because}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
