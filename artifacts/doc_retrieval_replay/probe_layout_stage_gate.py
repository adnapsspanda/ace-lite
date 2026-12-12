"""Layered diagnosis: `layout-stage-gate` (round 27, diagnosis only).

Query: "which script enforces that only the allowed crates exist in each stage"
Target file: scripts/check-layout.ps1 (frozen truth: file only)

Per the lead's brief, compare the REAL pipeline (`run_plan`, cold corpus
5583019) under three policies -- auto / doc_intent / general -- and report:
  * target rank in candidate_files (and in priors' candidate pool if visible)
  * candidate pool size
  * target score / score_breakdown before-after priors where observable
  * whether the first loss layer is initial lexical score, docs crowding,
    or priors/rerank

`run_plan` exposes `retrieval_policy` directly, so this does NOT re-implement
ranking. Wide-pool rank (top_k large) is used only to locate the target;
the user-visible verdict stays top_k=8. Scores across policies are labelled
by policy and never compared as if commensurable without a note.

Run:
    .\\.venv\\Scripts\\python.exe -X utf8 artifacts\\doc_retrieval_replay\\probe_layout_stage_gate.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

from known_ceilings import prepare  # noqa: E402

QUERY = "which script enforces that only the allowed crates exist in each stage"
TARGET = "scripts/check-layout.ps1"
POLICIES = ("auto", "doc_intent", "general")
TOP_K_VISIBLE = 8


def run_one(root: Path, policy: str, top_k: int) -> dict:
    from ace_lite.cli_app.orchestrator_factory import run_plan  # noqa: PLC0415

    idx = run_plan(
        root=str(root), repo="dsh-rust", skills_dir=str(root / "skills"),
        top_k_files=top_k, chunk_disclosure="refs", query=QUERY,
        retrieval_policy=policy,
    )["index"]
    docs = idx.get("docs") or {}
    files = idx.get("candidate_files") or []
    paths = [str(r.get("path") or "") for r in files]
    rank = (paths.index(TARGET) + 1) if TARGET in paths else None
    row = next((r for r in files if str(r.get("path") or "") == TARGET), None)
    return {
        "policy_req": policy,
        "policy_name": idx.get("policy_name"),
        "policy_source": idx.get("policy_source"),
        "docs_enabled": docs.get("enabled"),
        "docs_reason": docs.get("reason"),
        "evidence_count": len(docs.get("evidence") or []),
        "n_candidates": len(paths),
        "rank": rank,
        "row": row,
        "paths": paths,
        "docs_summary_keys": [k for k in docs.keys() if "prior" in k or "inject" in k or "promot" in k],
        "index_keys": [k for k in idx.keys() if "prior" in k or "summary" in k],
    }


def fmt_row(row) -> str:
    if row is None:
        return "(absent)"
    keys = ("path", "score", "score_breakdown", "retrieval_pass", "docs_self_promoted")
    return " ".join(f"{k}={row.get(k)!r}" for k in keys if k in row)


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="layout-") as tmp:
        root = prepare(Path(tmp))
        print(f"query : {QUERY}")
        print(f"target: {TARGET}")
        print()
        for policy in POLICIES:
            vis = run_one(root, policy, TOP_K_VISIBLE)
            print("=" * 78)
            print(f"POLICY={policy}  top_k={TOP_K_VISIBLE} (user-visible)")
            print(f"  resolved_name={vis['policy_name']} source={vis['policy_source']} "
                  f"docs_enabled={vis['docs_enabled']} reason={vis['docs_reason']} evidence={vis['evidence_count']}")
            print(f"  candidates={vis['n_candidates']} target_rank={vis['rank']}")
            print(f"  target_row: {fmt_row(vis['row'])}")
            print(f"  paths={vis['paths']}")
            print(f"  priors-related keys: docs={vis['docs_summary_keys']} index={vis['index_keys']}")

        print()
        print("=" * 78)
        print("WIDE POOL (top_k=200) -- locate target; rank only, not a verdict")
        print("=" * 78)
        for policy in POLICIES:
            wide = run_one(root, policy, 200)
            print(f"\nPOLICY={policy} wide: resolved={wide['policy_name']} pool_returned={wide['n_candidates']} "
                  f"target_rank={wide['rank']}")
            print(f"  target_row: {fmt_row(wide['row'])}")
            print(f"  top5: {wide['paths'][:5]}")
            if wide["rank"]:
                lo = max(0, wide["rank"] - 3)
                print(f"  neighbours: {wide['paths'][lo:wide['rank']+2]}")
            docs = wide["row"]
            # priors summary, if surfaced anywhere in index payload
            print(f"  docs_enabled={wide['docs_enabled']} evidence={wide['evidence_count']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
