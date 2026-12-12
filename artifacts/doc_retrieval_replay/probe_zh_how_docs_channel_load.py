"""Diagnosis: `zh-how-does-docs-channel-load` (round 24, diagnosis only).

Query: 文档通道如何加载章节
Target (cases_zh truth): docs/directory-conventions.md (file asserted)

Questions:
  1. Real pipeline (`run_plan`, cold corpus): policy, docs_enabled,
     extract_terms non-empty?, evidence, candidate_files.
  2. Is the target truncated by the docs-self quota (4) in priors?
     Check `doc_path_scores` rank/score for the target file and whether it
     is present at all (quota can only truncate what is present).
  3. If absent earlier: section-layer overlap (direct `_rank_sections` is
     labelled relative-only; absolute scores are NOT the pipeline's).

Run:
    .\\.venv\\Scripts\\python.exe -X utf8 artifacts\\doc_retrieval_replay\\probe_zh_how_docs_channel_load.py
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

QUERY = "文档通道如何加载章节"
TARGET_FILE = "docs/directory-conventions.md"
TOP_K = 8


def main() -> int:
    from ace_lite.cli_app.orchestrator_factory import run_plan  # noqa: PLC0415
    from ace_lite.index_stage.policy import QueryFlags, resolve_retrieval_policy  # noqa: PLC0415
    from ace_lite.index_stage.terms import extract_terms  # noqa: PLC0415

    pol = resolve_retrieval_policy(
        query=QUERY, retrieval_policy="auto", policy_version="",
        cochange_enabled=False, embedding_enabled=False,
    )
    terms = extract_terms(query=QUERY, memory_stage={})
    print(f"query        : {QUERY}")
    print(f"policy       : name={pol.get('name')} docs_enabled={pol.get('docs_enabled')} "
          f"docs_weight={pol.get('docs_weight')} docs_expand={pol.get('docs_expand_candidates')}/"
          f"{pol.get('docs_expand_limit')} self_limit={pol.get('docs_self_expand_limit')}")
    print(f"QueryFlags   : {QueryFlags.from_query(QUERY)!r}")
    print(f"extract_terms: {terms} nonempty={bool(terms)}")
    print()

    with tempfile.TemporaryDirectory(prefix="zhhow-") as tmp:
        root = prepare(Path(tmp))
        idx = run_plan(
            root=str(root), repo="dsh-rust", skills_dir=str(root / "skills"),
            top_k_files=TOP_K, chunk_disclosure="refs", query=QUERY,
        )["index"]
        docs = idx.get("docs") or {}
        ev = docs.get("evidence") or []
        hints = docs.get("hints") or {}
        dps = hints.get("doc_path_scores") or []
        files = [str(r.get("path") or "") for r in idx.get("candidate_files", [])]

        print("=" * 78)
        print("LAYER 1  real pipeline (authoritative)")
        print("=" * 78)
        print(f"docs.enabled={docs.get('enabled')} reason={docs.get('reason')} "
              f"backend={docs.get('backend')} evidence={len(ev)}")
        print(f"target_in_evidence={any(str(e.get('path')) == TARGET_FILE for e in ev)} "
              f"target_in_candidates={TARGET_FILE in files}")
        print(f"candidate_files={files}")
        print()
        print("evidence:")
        for i, e in enumerate(ev, 1):
            print(f"  {i}. {e.get('path')} | {str(e.get('heading'))[:40]} | mt={e.get('matched_terms')}")
        print()
        print("doc_path_scores (priors doc-self input, ranked):")
        for i, row in enumerate(dps, 1):
            mark = "  <== TARGET" if row.get("value") == TARGET_FILE else ""
            print(f"  {i}. {row.get('value')} score={row.get('score')}{mark}")
        tr = [i for i, row in enumerate(dps, 1) if row.get("value") == TARGET_FILE]
        print(f"TARGET doc_path_scores rank={tr[0] if tr else None} "
              f"(quota truncation requires presence; absent => not quota-truncated)")

        print()
        print("=" * 78)
        print("LAYER 2  section overlap (relative only; scores NOT pipeline scores)")
        print("=" * 78)
        from ace_lite.index_stage import docs_channel as dc  # noqa: PLC0415
        from ace_lite.index_stage.docs_concept_map import expand_query_terms  # noqa: PLC0415

        loaded = dc._load_sections(root=root, max_files=160, max_section_chars=2600)
        sections = loaded[0] if isinstance(loaded, tuple) else loaded
        expanded, applied = expand_query_terms([str(t) for t in terms])
        tokens = dc._build_query_tokens(query=QUERY, terms=expanded)
        rows = dc._rank_sections(sections=sections, query_tokens=tokens, intent_weight=1.0)
        print(f"expanded={expanded} applied={applied}")
        print(f"tokens={list(tokens) if not hasattr(tokens, 'keys') else dict(tokens)}")
        print(f"pool={len(sections)} ranked_rows={len(rows)}")
        hits = [(i + 1, r) for i, r in enumerate(rows) if str(r.get("path") or "") == TARGET_FILE]
        print(f"target-file sections ranked: {len(hits)}")
        for rank, r in hits[:6]:
            print(f"  #{rank} {r.get('score'):.4f} {str(r.get('heading'))[:44]} mt={r.get('matched_terms')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
