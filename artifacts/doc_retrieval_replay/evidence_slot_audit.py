"""Are the OUTRANKED cases a ranking problem or a slot-allocation problem?

The manager's diagnosis: for `v2-reuse-crate-count` and
`v2-capability-session-storage`, the target section has real overlap and scores
respectably, but eight evidence rows are taken by others, six of them clustered
within a fraction of a point (5.01-5.23 against a 5.01 cutoff).

Its suggested next question is the right one: how many of those eight evidence
rows point at the *same document*? If several rows are sections of one file, then
the window is being spent on duplicates and the fix is allocation, not a new
mechanism. That is cheap to answer and it decides whether to spend anything more.

Reads the real pipeline only -- `docs.evidence` from `run_plan` -- because three
times this session a probe that rebuilt its own ranking disagreed with the pipeline.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

CASES = (
    ("v2-reuse-crate-count", "how many crates are there really", "docs/dsh-reuse-policy.md"),
    (
        "v2-reuse-crate-count",
        "why do the reported crate counts disagree",
        "docs/dsh-reuse-policy.md",
    ),
    (
        "v2-capability-session-storage",
        "which session and storage capabilities are supported",
        "docs/capability-matrix.md",
    ),
    (
        "v2-capability-session-storage",
        "what does the matrix say about sessions and storage",
        "docs/capability-matrix.md",
    ),
)


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: evidence_slot_audit.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    from ace_lite.cli_app.orchestrator_factory import run_plan

    rows: list[dict[str, Any]] = []
    for case_id, query, target in CASES:
        index = run_plan(
            root=root,
            repo="dsh-rust",
            skills_dir=str(Path(root) / "skills"),
            top_k_files=8,
            chunk_disclosure="refs",
            query=query,
        )["index"]
        docs = index.get("docs") or {}
        evidence = [r for r in (docs.get("evidence") or []) if isinstance(r, dict)]

        paths: list[str] = [str(r.get("path") or "") for r in evidence]
        counts: dict[str, int] = {}
        for path in paths:
            counts[path] = counts.get(path, 0) + 1

        scores = []
        for row in evidence:
            try:
                scores.append(round(float(row.get("score") or 0.0), 2))
            except (TypeError, ValueError):
                pass

        rows.append(
            {
                "case_id": case_id,
                "query": query,
                "target": target,
                "evidence_count": len(evidence),
                "distinct_documents": len(counts),
                "rows_per_document": counts,
                "duplicate_rows": sum(v - 1 for v in counts.values() if v > 1),
                "target_present": target in paths,
                "scores": scores,
                "rows": [
                    {
                        "path": str(r.get("path") or ""),
                        "heading": str(r.get("heading") or "")[:40],
                        "score": round(float(r.get("score") or 0.0), 2),
                    }
                    for r in evidence
                ],
            }
        )

    report = {"rows": rows}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    for row in rows:
        print(f"=== {row['case_id']}  target_present={row['target_present']}")
        print(f"    query: {row['query']}")
        print(
            f"    evidence={row['evidence_count']} distinct_docs={row['distinct_documents']} "
            f"duplicate_rows={row['duplicate_rows']}"
        )
        print(f"    scores: {row['scores']}")
        for path, count in sorted(row["rows_per_document"].items(), key=lambda kv: -kv[1]):
            if count > 1:
                print(f"    ! {count}x {path}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
