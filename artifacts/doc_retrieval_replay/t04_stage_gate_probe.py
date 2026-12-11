"""T-04: where does section 7 of doc-stage-gate first disappear?

E3 showed that with ``doc_intent`` forced the file reaches the top-8 file list,
yet section 7 still never appears in the final chunks. This walks the four
positions the card names, in order:

  evidence -> raw chunk -> preselect -> final selection

and reports the first point where the section is missing, plus what displaced it.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

TARGET_PATH = "docs/directory-conventions.md"
TARGET_ANCHOR = "7. 阶段门"
QUERY = "which directory is allowed to exist at each stage of the migration"


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: t04_stage_gate_probe.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    import ace_lite.chunking.builder as builder
    from ace_lite.cli_app.orchestrator_factory import run_plan

    # Capture the post-graph, pre-preselect ranking.
    captured: dict[str, Any] = {}
    original_closure = builder.apply_graph_closure_bonus

    def recording(**kwargs: Any) -> Any:
        rows, payload = original_closure(**kwargs)
        captured.setdefault("rows", list(rows))
        return rows, payload

    builder.apply_graph_closure_bonus = recording
    try:
        index = run_plan(
            root=root,
            repo="dsh-rust",
            skills_dir=str(Path(root) / "skills"),
            top_k_files=8,
            chunk_disclosure="refs",
            retrieval_policy="doc_intent",
            query=QUERY,
        )["index"]
    finally:
        builder.apply_graph_closure_bonus = original_closure

    # Position 1: docs evidence
    evidence = (index.get("docs") or {}).get("evidence") or []
    ev_rows = [
        {
            "heading": str(r.get("heading") or ""),
            "line_start": int(r.get("line_start") or 0),
            "line_end": int(r.get("line_end") or 0),
            "score": round(float(r.get("score") or 0.0), 4),
        }
        for r in evidence
    ]
    in_evidence = any(
        str(r.get("path") or "") == TARGET_PATH
        and TARGET_ANCHOR in str(r.get("heading_path") or "")
        for r in evidence
    )

    # Position 2 + 3: raw chunk pool and the preselect boundary
    rows = sorted(
        captured.get("rows") or [],
        key=lambda item: (
            -float(item.get("score") or 0.0),
            str(item.get("path") or ""),
            int(item.get("lineno") or 0),
        ),
    )
    top_k_chunks, per_file_limit, top_k_files = 24, 3, 8
    preselect = max(16, top_k_chunks * 6, top_k_files * per_file_limit * 8)

    target_indices = [
        idx
        for idx, row in enumerate(rows)
        if str(row.get("path") or "") == TARGET_PATH
        and TARGET_ANCHOR in str(row.get("qualified_name") or "")
    ]
    target_rank = (target_indices[0] + 1) if target_indices else 0
    target_score = (
        round(float(rows[target_indices[0]].get("score") or 0.0), 4)
        if target_indices
        else None
    )
    boundary_score = (
        round(float(rows[preselect - 1].get("score") or 0.0), 4)
        if len(rows) >= preselect
        else None
    )

    in_preselect = 0 < target_rank <= preselect

    # Position 4: final selection
    final = index.get("candidate_chunks") or []
    in_final = any(
        str(c.get("path") or "") == TARGET_PATH
        and TARGET_ANCHOR in str(c.get("qualified_name") or "")
        for c in final
    )

    # What sits in the same file's slots, and what is left of the document.
    same_file = [
        {
            "qualified_name": str(c.get("qualified_name") or ""),
            "lineno": int(c.get("lineno") or 0),
            "score": round(float(c.get("score") or 0.0), 4),
        }
        for c in final
        if str(c.get("path") or "") == TARGET_PATH
    ]

    lost_at = (
        "evidence"
        if not in_evidence
        else "preselect"
        if not in_preselect
        else "final_selection"
        if not in_final
        else "delivered"
    )

    report = {
        "query": QUERY,
        "policy": "doc_intent (forced)",
        "target": {"path": TARGET_PATH, "anchor": TARGET_ANCHOR},
        "files_top8": [
            str(r.get("path") or "") for r in index.get("candidate_files", [])
        ],
        "evidence": {"in_evidence": in_evidence, "rows": ev_rows},
        "chunk_pool": {
            "n_rows": len(rows),
            "target_rank": target_rank,
            "target_score": target_score,
            "preselect_limit": preselect,
            "preselect_boundary_score": boundary_score,
            "in_preselect": in_preselect,
        },
        "final": {
            "n_chunks": len(final),
            "in_final": in_final,
            "same_file_chunks": same_file,
            "chunks": [
                {
                    "qualified_name": str(c.get("qualified_name") or "")[:70],
                    "score": round(float(c.get("score") or 0.0), 4),
                }
                for c in final
            ],
        },
        "lost_at": lost_at,
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"files top8 : {len(report['files_top8'])}")
    for i, p in enumerate(report["files_top8"], 1):
        mark = "  <<< target file" if p == TARGET_PATH else ""
        print(f"  {i}. {p}{mark}")
    print()
    print(f"evidence      : in_evidence={in_evidence} ({len(ev_rows)} rows)")
    print(
        f"chunk pool    : n={len(rows)} target_rank={target_rank} "
        f"score={target_score} preselect={preselect} boundary={boundary_score}"
    )
    print(f"final         : in_final={in_final} n_chunks={len(final)}")
    for item in same_file:
        print(f"   same-file kept: {item['qualified_name'][:60]} L{item['lineno']}")
    print()
    print(f"FIRST DISAPPEARANCE: {lost_at}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
