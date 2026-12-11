"""Locate the exact stage where section 1.1 is dropped for the tracked query.

The probe does not reimplement selection logic. It wraps the production
functions and records what they saw, so every number below comes from the same
code path that serves a real ``run_plan`` call.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

TARGET_PATH = "docs/directory-conventions.md"
QUERY = "why can the core crate not be named core and what package name is used instead"


def _is_target(row: dict[str, Any]) -> bool:
    return str(row.get("path") or "") == TARGET_PATH


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: locate_drop_stage.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root = argv[1]
    out_path = Path(argv[2])

    import ace_lite.chunking.builder as builder
    from ace_lite.cli_app.orchestrator_factory import run_plan

    stage1: list[dict[str, Any]] = []
    captured: dict[str, Any] = {}

    original_score = builder.score_chunk_candidate

    def score_recording(**kwargs: Any) -> Any:
        result = original_score(**kwargs)
        score, breakdown = result
        stage1.append(
            {
                "path": str(kwargs.get("path") or ""),
                "qualified_name": str(kwargs.get("qualified_name") or ""),
                "score": float(score),
                "file_prior": float(breakdown.get("file_prior") or 0.0),
                "path_score": float(breakdown.get("path") or 0.0),
                "module": float(breakdown.get("module") or 0.0),
                "symbol": float(breakdown.get("symbol") or 0.0),
                "reference": float(breakdown.get("reference") or 0.0),
            }
        )
        return result

    original_graph_prior = builder.apply_query_aware_graph_prior
    original_graph_closure = builder.apply_graph_closure_bonus

    def record_graph(_name: str, rows: list[dict[str, Any]], payload: Any) -> None:
        target_rows = [row for row in rows if _is_target(row)]
        captured[_name] = {
            "n_rows": len(rows),
            "target_rows": [
                {
                    "qualified_name": str(row.get("qualified_name") or ""),
                    "lineno": int(row.get("lineno") or 0),
                    "score": float(row.get("score") or 0.0),
                    "score_breakdown": row.get("score_breakdown"),
                }
                for row in target_rows
            ],
        }

    def graph_prior_recording(**kwargs: Any) -> Any:
        rows, payload = original_graph_prior(**kwargs)
        record_graph("graph_prior", rows, payload)
        return rows, payload

    def graph_closure_recording(**kwargs: Any) -> Any:
        rows, payload = original_graph_closure(**kwargs)
        record_graph("graph_closure", rows, payload)
        return rows, payload

    builder.score_chunk_candidate = score_recording
    builder.apply_query_aware_graph_prior = graph_prior_recording
    builder.apply_graph_closure_bonus = graph_closure_recording
    try:
        index = run_plan(
            root=root,
            repo="dsh-rust",
            skills_dir=str(Path(root) / "skills"),
            top_k_files=8,
            query=QUERY,
        )["index"]
    finally:
        builder.score_chunk_candidate = original_score
        builder.apply_query_aware_graph_prior = original_graph_prior
        builder.apply_graph_closure_bonus = original_graph_closure

    # The builder may be invoked more than once per run; keep the population from
    # the widest pass, which is the one that feeds preselection.
    post_graph = captured.get("graph_closure", {}).get("target_rows", [])
    target_stage1 = [row for row in stage1 if row["path"] == TARGET_PATH]

    ranked = sorted(
        stage1,
        key=lambda row: (
            -float(row["score"]),
            str(row["path"]),
            str(row["qualified_name"]),
        ),
    )
    ranks = {
        f"{row['path']}::{row['qualified_name']}": idx + 1
        for idx, row in enumerate(ranked)
    }

    docs_payload = index.get("docs") or {}
    evidence = [
        row for row in docs_payload.get("evidence", []) if _is_target(row)
    ]

    report = {
        "query": QUERY,
        "target_path": TARGET_PATH,
        "n_scored_rows": len(stage1),
        "stage_score_breakdown_target": sorted(
            target_stage1, key=lambda row: -row["score"]
        )[:6],
        "target_rank_before_graph": {
            f"{row['path']}::{row['qualified_name']}": ranks[
                f"{row['path']}::{row['qualified_name']}"
            ]
            for row in target_stage1
        },
        "graph_stages": {
            name: {
                "n_rows": payload["n_rows"],
                "target_rows": payload["target_rows"],
            }
            for name, payload in captured.items()
        },
        "docs_evidence_target": evidence,
        "final_chunks": [
            {
                "path": str(row.get("path") or ""),
                "qualified_name": str(row.get("qualified_name") or ""),
                "score": float(row.get("score") or 0.0),
                "lineno": int(row.get("lineno") or 0),
                "end_lineno": int(row.get("end_lineno") or 0),
                "score_breakdown": row.get("score_breakdown"),
            }
            for row in index.get("candidate_chunks", [])
        ],
        "chunk_metrics": index.get("chunk_metrics"),
        "policy": index.get("policy"),
        "chunking_config": index.get("chunking_config")
        or (index.get("index_metadata") or {}).get("chunking"),
        "target_chunks_in_result": [
            row
            for row in index.get("candidate_chunks", [])
            if _is_target(row)
        ],
        "candidate_files": [
            str(row.get("path") or "") for row in index.get("candidate_files", [])
        ],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(json.dumps(report, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
