"""Report the preselect cutoff versus the tracked section's rank.

Reads the same production functions ``run_plan`` uses; it adds no scoring logic
of its own. Prints the global rank of every tracked section, the preselect
limit, and the score sitting exactly at that boundary.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

QUERY = "why can the core crate not be named core and what package name is used instead"
TARGET_PATH = "docs/directory-conventions.md"
MARKS = ("1.1 `core`", "2.2 包命名规则", "1. 先把两处命名冲突钉死")


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: preselect_cutoff.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root = argv[1]
    out_path = Path(argv[2])

    import ace_lite.chunking.builder as builder
    from ace_lite.cli_app.orchestrator_factory import run_plan

    holder: dict[str, Any] = {}
    original = builder.apply_graph_closure_bonus

    def recording(**kwargs: Any) -> Any:
        rows, payload = original(**kwargs)
        holder["rows"] = list(rows)
        return rows, payload

    builder.apply_graph_closure_bonus = recording
    try:
        index = run_plan(
            root=root,
            repo="dsh-rust",
            skills_dir=str(Path(root) / "skills"),
            top_k_files=8,
            query=QUERY,
        )["index"]
    finally:
        builder.apply_graph_closure_bonus = original

    rows = sorted(
        holder["rows"],
        key=lambda item: (
            -float(item.get("score") or 0.0),
            str(item.get("path") or ""),
            int(item.get("lineno") or 0),
            str(item.get("qualified_name") or ""),
        ),
    )
    top_k_chunks = 24
    per_file_limit = 3
    top_k_files = 8
    preselect_limit = max(16, top_k_chunks * 6, top_k_files * per_file_limit * 8)

    rank_by_name = {
        str(row.get("qualified_name") or ""): rank + 1
        for rank, row in enumerate(rows)
    }
    interesting = {
        str(row.get("qualified_name") or ""): {
            "rank": rank + 1,
            "score": float(row.get("score") or 0.0),
            "lineno": int(row.get("lineno") or 0),
        }
        for rank, row in enumerate(rows)
        if str(row.get("path") or "") == TARGET_PATH
        and any(mark in str(row.get("qualified_name") or "") for mark in MARKS)
    }

    boundary = rows[preselect_limit - 1]
    report = {
        "query": QUERY,
        "n_rows": len(rows),
        "preselect_limit": preselect_limit,
        "preselect_cutoff_score": float(boundary.get("score") or 0.0),
        "preselect_cutoff_row": {
            "path": str(boundary.get("path") or ""),
            "qualified_name": str(boundary.get("qualified_name") or ""),
        },
        "tracked_sections": interesting,
        "final_n_chunks": len(index.get("candidate_chunks", [])),
        "token_budget_used": (index.get("chunk_metrics") or {}).get(
            "chunk_budget_used"
        ),
        "top_ranks_sample": [
            {
                "rank": i + 1,
                "path": str(row.get("path") or ""),
                "qualified_name": str(row.get("qualified_name") or ""),
                "score": float(row.get("score") or 0.0),
            }
            for i, row in enumerate(rows[:5])
        ],
        "rank_by_name_size": len(rank_by_name),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
