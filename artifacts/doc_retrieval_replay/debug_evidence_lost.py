"""Trace why evidence#4 document does not reach candidate_files[:8].

Uses prepare() from known_ceilings (pinned, cold), then run_plan with the exact
B phrasing, then dumps:
- docs evidence (path, heading, score) in order
- candidate_files full list with ranks
- candidate_priors/summary keys if present (docs injected counts)
- index top-level keys
- policy docs_weight / docs_injection_min_overlap resolution if accessible

No monkeypatching: read only what run_plan returns.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

from known_ceilings import prepare  # noqa: E402

QUERY = "how does a tool call get validated, approved and executed"
TARGET = "docs/dsh-rust-architecture-v2.md"
TOP_K = 8


def main(argv: list[str]) -> int:
    out_path = Path(argv[1]) if len(argv) > 1 else None
    from ace_lite.cli_app.orchestrator_factory import run_plan
    from ace_lite.index_stage.policy import resolve_retrieval_policy

    policy = resolve_retrieval_policy(
        query=QUERY, retrieval_policy="auto", policy_version="v1",
        cochange_enabled=False, embedding_enabled=False,
    )
    print(f"policy name={policy.get('name')} docs_weight={policy.get('docs_weight')} "
          f"docs_injection_min_overlap={policy.get('docs_injection_min_overlap')} "
          f"docs_expand={policy.get('docs_expand_candidates')} docs_expand_limit={policy.get('docs_expand_limit')} "
          f"tests_path_penalty={policy.get('tests_path_penalty')} impl_path_boost={policy.get('impl_path_boost')}")

    with tempfile.TemporaryDirectory(prefix="e2fdbg-") as tmp:
        root = prepare(Path(tmp))
        result = run_plan(
            root=str(root), repo="dsh-rust",
            skills_dir=str(root / "skills"), top_k_files=TOP_K,
            chunk_disclosure="refs", query=QUERY,
        )
        index = result["index"]
        print("index keys:", sorted(index.keys()))
        docs = index.get("docs") or {}
        print(f"\ndocs.enabled={docs.get('enabled')} reason={docs.get('reason')} section_count={docs.get('section_count')}")
        evidence = docs.get("evidence") or []
        print(f"evidence ({len(evidence)}):")
        for i, e in enumerate(evidence):
            mark = " <-- TARGET" if str(e.get("path")) == TARGET else ""
            print(f"  {i+1}. {e.get('path')} | {str(e.get('heading'))[:40]!r} score={round(float(e.get('score') or 0),3)}{mark}")
        print(f"  hints keys: {sorted((docs.get('hints') or {}).keys())}")
        hints = docs.get("hints") or {}
        for k in ("path_scores", "module_scores"):
            v = hints.get(k) or []
            print(f"  hints.{k} ({len(v)}):")
            for row in v[:12]:
                mark = " <-- TARGET" if str(row.get("value")) == TARGET else ""
                print(f"      {row}{mark}")
        files = [str(r.get("path") or "") for r in index.get("candidate_files", [])]
        print(f"\ncandidate_files ({len(files)}):")
        for i, p in enumerate(files):
            mark = " <-- TARGET" if p == TARGET else ""
            print(f"  {i+1:2}. {p}{mark}")
        print(f"\ntarget in files[:8]: {TARGET in files[:TOP_K]}  in all candidate_files: {TARGET in files}")
        if TARGET in files:
            print(f"target file_rank={files.index(TARGET)+1}")
        # priors payload if present under various keys
        for key in ("candidate_priors", "priors", "prior_payload", "candidate_summary"):
            if key in index:
                print(f"\nindex['{key}'] type={type(index[key]).__name__} keys={sorted(index[key].keys()) if isinstance(index[key], dict) else index[key]}")
                if isinstance(index[key], dict):
                    for kk, vv in index[key].items():
                        if "docs" in kk or "inject" in kk or "penal" in kk or "boost" in kk:
                            print(f"    {kk}={vv}")
        # chunks: is target chunk present beyond top8 files?
        chunks = index.get("candidate_chunks") or []
        chunk_paths = [str(c.get("path") or "") for c in chunks]
        print(f"\ncandidate_chunks={len(chunks)} target_chunks={chunk_paths.count(TARGET)} first_chunk_rank={(chunk_paths.index(TARGET)+1) if TARGET in chunk_paths else 0}")
        # check files_map presence via index metadata if available
        for key in ("files_map", "files"):
            if key in index:
                fm = index[key]
                print(f"index['{key}'] contains target: {TARGET in fm if hasattr(fm,'__contains__') else '?'}")

        report = {
            "policy": {k: policy.get(k) for k in ("name","docs_weight","docs_injection_min_overlap","docs_expand_candidates","docs_expand_limit")},
            "docs_enabled": docs.get("enabled"),
            "evidence": [{"path": e.get("path"), "heading": e.get("heading"), "score": e.get("score")} for e in evidence],
            "candidate_files": files,
            "target_in_top8": TARGET in files[:TOP_K],
            "target_rank": (files.index(TARGET)+1) if TARGET in files else 0,
            "chunk_target_count": chunk_paths.count(TARGET),
        }
        if out_path:
            out_path.parent.mkdir(parents=True, exist_ok=True)
            out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
