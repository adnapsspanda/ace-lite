"""Shared staging probe for the doc-retrieval §1.1 replay.

Builds one corpus snapshot once and reports, for every mode, what the public
``run_plan`` entry returns plus the stage-by-stage position of the §1.1 section.

Usage:
    python doc_stage_probe.py <corpus-snapshot-root> <output-dir>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

QUERY = "why can the core crate not be named core and what package name is used instead"
TARGET_PATH = "docs/directory-conventions.md"
TARGET_HEADING_PREFIX = "1.1"

MODES: dict[str, dict[str, Any]] = {
    "v1": {},
    "v1-request": {"retrieval_config": {"multi_channel_rrf_enabled": True}},
    "v2": {"policy_version": "v2"},
}


def _find_target_section(chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in chunks:
        if str(item.get("path") or "") != TARGET_PATH:
            continue
        rows.append(
            {
                "qualified_name": str(item.get("qualified_name") or ""),
                "kind": str(item.get("kind") or ""),
                "lineno": int(item.get("lineno") or 0),
                "end_lineno": int(item.get("end_lineno") or 0),
                "score": float(item.get("score") or 0.0),
            }
        )
    return rows


def _find_target_evidence(evidence: list[dict[str, Any]]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for item in evidence:
        if str(item.get("path") or "") != TARGET_PATH:
            continue
        rows.append(
            {
                "heading": str(item.get("heading") or ""),
                "heading_path": str(item.get("heading_path") or ""),
                "line_start": int(item.get("line_start") or 0),
                "line_end": int(item.get("line_end") or 0),
                "score": float(item.get("score") or 0.0),
                "is_target": str(item.get("heading") or "")
                .strip()
                .startswith(TARGET_HEADING_PREFIX),
            }
        )
    return rows


def run_mode(root: str, mode: str) -> dict[str, Any]:
    from ace_lite.cli_app.orchestrator_factory import run_plan

    opts = MODES[mode]
    index = run_plan(
        root=root,
        repo="dsh-rust",
        skills_dir=str(Path(root) / "skills"),
        top_k_files=8,
        query=QUERY,
        **opts,
    )["index"]

    files = [str(row.get("path") or "") for row in index.get("candidate_files", [])]
    chunks = index.get("candidate_chunks", [])
    evidence_container = index.get("docs") or {}
    evidence = evidence_container.get("evidence", [])
    fusion = index.get("multi_channel_fusion") or {}
    cache = index.get("candidate_cache") or {}
    prior = index.get("candidate_priors") or {}

    target_evidence = _find_target_evidence(evidence)
    target_chunks = _find_target_section(chunks)

    return {
        "mode": mode,
        "fusion": {
            "enabled": bool(fusion.get("enabled")),
            "applied": bool(fusion.get("applied")),
            "reason": str(fusion.get("reason") or ""),
        },
        "cache": {
            "hit": bool(cache.get("hit")),
            "content_version": str(cache.get("content_version") or ""),
        },
        "files": files,
        "target_file_rank": (files.index(TARGET_PATH) + 1) if TARGET_PATH in files else None,
        "n_chunks": len(chunks),
        "n_evidence": len(evidence),
        "target_evidence": target_evidence,
        "target_evidence_hit": any(row["is_target"] for row in target_evidence),
        "target_chunks": target_chunks,
        "target_chunk_hit": bool(target_chunks),
        "priors": {
            key: prior.get(key)
            for key in (
                "docs_injected_count",
                "docs_self_injected_count",
                "docs_self_promoted_count",
                "docs_expand_limit",
                "docs_expand_candidates",
            )
            if key in prior
        },
    }


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: doc_stage_probe.py <corpus-root> <output-dir>", file=sys.stderr)
        return 2
    root, output = argv[1], Path(argv[2])
    output.mkdir(parents=True, exist_ok=True)

    results: dict[str, Any] = {"query": QUERY, "target": TARGET_PATH, "modes": {}}
    for mode in MODES:
        payload = run_mode(root, mode)
        results["modes"][mode] = payload
        (output / f"stage_{mode}.json").write_text(
            json.dumps(payload, indent=2, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )

    # Cold/warm differential on the default v1 mode.
    cold = results["modes"]["v1"]["cache"]["hit"]
    warm_payload = run_mode(root, "v1")
    results["cold_warm"] = {
        "cold_hit": cold,
        "warm_hit": warm_payload["cache"]["hit"],
        "warm_files": warm_payload["files"],
        "files_stable": warm_payload["files"] == results["modes"]["v1"]["files"],
        "warm_target_chunks": warm_payload["target_chunks"],
    }

    (output / "stage_summary.json").write_text(
        json.dumps(results, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )
    print(json.dumps(results, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
