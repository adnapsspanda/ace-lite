"""M1 step 3: missing first-loss layers for the cases that have none yet.

The plan records that `mixed-core-naming-and-impl`, `mixed-layout-gate-and-script`
and `layout-stage-gate` currently have a result but no layer analysis, and that
this analysis decides whether they join WS-F or become their own workstream.

For each: file -> evidence -> chunk pool -> preselect -> final.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

CASES: tuple[dict[str, Any], ...] = (
    {
        "case_id": "layout-stage-gate",
        "query": "which script enforces that only the allowed crates exist in each stage",
        "anchors": ["scripts/check-layout.ps1"],
        "sections": [],
    },
    {
        "case_id": "mixed-core-naming-and-impl",
        "query": "why is the core crate packaged as dsh-core rather than core",
        "anchors": ["docs/directory-conventions.md", "crates/core/Cargo.toml"],
        "sections": [("docs/directory-conventions.md", "1.1 `core`")],
    },
    {
        "case_id": "mixed-layout-gate-and-script",
        "query": "which stage enforces the allowed crate layout and how is it checked",
        "anchors": ["docs/directory-conventions.md", "scripts/check-layout.ps1"],
        "sections": [("docs/directory-conventions.md", "7. 阶段门")],
    },
)


def layer_for(*, root: str, case: dict[str, Any], policy: str | None) -> dict[str, Any]:
    import ace_lite.chunking.builder as builder
    from ace_lite.cli_app.orchestrator_factory import run_plan

    captured: dict[str, Any] = {}
    original = builder.apply_graph_closure_bonus

    def recording(**kwargs: Any) -> Any:
        rows, payload = original(**kwargs)
        captured.setdefault("rows", list(rows))
        return rows, payload

    builder.apply_graph_closure_bonus = recording
    kwargs: dict[str, Any] = {}
    if policy:
        kwargs["retrieval_policy"] = policy
    try:
        index = run_plan(
            root=root,
            repo="dsh-rust",
            skills_dir=str(Path(root) / "skills"),
            top_k_files=8,
            chunk_disclosure="refs",
            query=case["query"],
            **kwargs,
        )["index"]
    finally:
        builder.apply_graph_closure_bonus = original

    files = [str(r.get("path") or "") for r in index.get("candidate_files", [])]
    evidence = (index.get("docs") or {}).get("evidence") or []
    evidence_paths = {str(r.get("path") or "") for r in evidence}

    rows = sorted(
        captured.get("rows") or [],
        key=lambda item: (
            -float(item.get("score") or 0.0),
            str(item.get("path") or ""),
            int(item.get("lineno") or 0),
        ),
    )
    preselect = max(16, 24 * 6, 8 * 3 * 8)

    out: dict[str, Any] = {
        "case_id": case["case_id"],
        "policy": policy or "auto",
        "files_top8": files,
        "n_chunk_pool": len(rows),
        "preselect": preselect,
        "anchors": {},
    }
    for anchor in case["anchors"]:
        file_rank = files.index(anchor) + 1 if anchor in files else 0
        chunk_ranks = [
            idx + 1
            for idx, row in enumerate(rows)
            if str(row.get("path") or "") == anchor
        ]
        best_chunk = min(chunk_ranks) if chunk_ranks else 0
        out["anchors"][anchor] = {
            "file_rank": file_rank,
            "in_evidence": anchor in evidence_paths,
            "best_chunk_rank": best_chunk,
            "chunk_in_preselect": 0 < best_chunk <= preselect,
            "lost_at": (
                "file"
                if not file_rank
                else "evidence"
                if anchor not in evidence_paths
                else "preselect"
                if not (0 < best_chunk <= preselect)
                else "final"
            ),
        }
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: m1_layer_probe.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    results = []
    for case in CASES:
        for policy in (None, "doc_intent"):
            results.append(layer_for(root=root, case=case, policy=policy))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(results, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    for row in results:
        print(f"=== {row['case_id']}  (policy={row['policy']})")
        print(f"    pool={row['n_chunk_pool']} preselect={row['preselect']}")
        print(f"    files: {row['files_top8']}")
        for anchor, data in row["anchors"].items():
            print(
                f"    {anchor:44} file_rank={data['file_rank']} "
                f"evi={data['in_evidence']!s:5} chunk_rank={data['best_chunk_rank']:>4} "
                f"-> {data['lost_at']}"
            )
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
