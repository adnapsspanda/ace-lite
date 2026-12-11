"""Quantify the trade the full pair actually makes.

The pair (rules+file route, docs-profile priors) produced:

    refs    file 15/20  section 4/10  answer 3/10  mrr 0.387143
    snippet file 15/20  section 3/10  symbol 1/9   answer 3/10

against a baseline of file 15, section 2, symbol 2, answer 2. So the columns
rose, but `legacy-zstd-decode` lost its file hit and `mcp-child-reaping` lost its
symbol hit.

Because the totals hide which cases moved, this lists the exact swap so the
decision is made on identities rather than counts.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

COLUMNS = ("file_hit", "section_hit", "symbol_hit", "answer_visible")


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: s_trade_report.py <baseline.json> <candidate.json>", file=sys.stderr)
        return 2
    baseline = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    candidate = json.loads(Path(argv[2]).read_text(encoding="utf-8"))

    mode = baseline.get("disclosure", "refs")
    base_rows = {r["case_id"]: r for r in baseline["rows"]}
    cand_rows = {r["case_id"]: r for r in candidate["rows"]}

    print(f"mode: {mode}")
    print(f"{'case':34} {'column':14} {'before':>7} {'after':>7}")
    changed = 0
    for cid in sorted(base_rows):
        if cid not in cand_rows:
            continue
        for column in COLUMNS:
            before = bool(base_rows[cid].get(column))
            after = bool(cand_rows[cid].get(column))
            if before != after:
                changed += 1
                arrow = "GAIN" if after else "LOSS"
                print(f"{cid:34} {column:14} {str(before):>7} {str(after):>7}  {arrow}")
    if not changed:
        print("  (no per-case changes)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
