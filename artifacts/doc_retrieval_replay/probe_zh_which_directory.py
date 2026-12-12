"""Layered diagnosis: `zh-which-directory-each-stage` (round 21, diagnosis only).

Query: 每个阶段哪些目录被允许存在
Target (per cases_zh truth): docs/directory-conventions.md
  (the case asserts the FILE; the natural anchor is `7. 阶段门`)

Prior readings claimed a double block. This probe verifies each layer with the
REAL pipeline first, then the routing internals for the mechanism:

  L1  run_plan (auto): policy, docs_enabled/reason, extract_terms, evidence,
      candidate_files. Authoritative for what a user gets.
  L2  QueryFlags / resolve_retrieval_policy internals: which guard fires
      (code_intent words? definition lookup? doc markers missing?) and which
      trigger words are responsible.
  L3  forced doc_intent (still via run_plan with an explicit policy override
      if the API exposes one, else via the docs channel directly): if the
      channel is forced open, can the target section enter evidence top 8?
      This separates ROUTING_GAP from TOKEN_GAP. Scores are labelled by口径
      and never compared across layers.

Run:
    .\\.venv\\Scripts\\python.exe -X utf8 artifacts\\doc_retrieval_replay\\probe_zh_which_directory.py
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

QUERY = "每个阶段哪些目录被允许存在"
TARGET_FILE = "docs/directory-conventions.md"
TARGET_ANCHOR = "7. 阶段门"
TOP_K = 8


def l1_pipeline(root: Path) -> None:
    from ace_lite.cli_app.orchestrator_factory import run_plan  # noqa: PLC0415

    idx = run_plan(root=str(root), repo="dsh-rust", skills_dir=str(root / "skills"),
                   top_k_files=TOP_K, chunk_disclosure="refs", query=QUERY)["index"]
    docs = idx.get("docs") or {}
    ev = docs.get("evidence") or []
    files = [str(r.get("path") or "") for r in idx.get("candidate_files", [])]
    print("=" * 78)
    print("LAYER 1  real pipeline, auto routing (authoritative)")
    print("=" * 78)
    print(f"query          : {QUERY}")
    print(f"docs.enabled   : {docs.get('enabled')}  reason={docs.get('reason')}")
    print(f"backend        : {docs.get('backend')}  backend_fallback={docs.get('backend_fallback_reason')}")
    print(f"evidence_count : {len(ev)}  pool={docs.get('section_pool_size')}")
    print(f"candidate_files: {files}")
    print(f"target_file_rank_in_candidates: {(files.index(TARGET_FILE)+1) if TARGET_FILE in files else None}")
    for i, e in enumerate(ev, 1):
        print(f"  {i}. {e.get('score')} {e.get('path')} sec={str(e.get('heading'))[:32]} mt={e.get('matched_terms')}")


def l2_routing() -> None:
    print()
    print("=" * 78)
    print("LAYER 2  routing internals: which guard fires, which words trigger")
    print("=" * 78)
    # Discover the real API instead of guessing names.
    import ace_lite  # noqa: PLC0415
    from ace_lite.index_stage import terms as terms_mod  # noqa: PLC0415

    print(f"extract_terms({QUERY!r}) = {terms_mod.extract_terms(query=QUERY, memory_stage={})!r}")

    # Real routing API (discovered, not guessed).
    from ace_lite.index_stage.policy import QueryFlags, resolve_retrieval_policy  # noqa: PLC0415

    import inspect  # noqa: PLC0415
    print(f"  resolve_retrieval_policy signature: {inspect.signature(resolve_retrieval_policy)}")
    print(f"  QueryFlags fields: {[f for f in vars(QueryFlags())] if QueryFlags() else '?'}")
    flags = QueryFlags.from_query(QUERY) if hasattr(QueryFlags, "from_query") else None
    if flags is None:
        try:
            flags = QueryFlags(query=QUERY)  # type: ignore[call-arg]
        except Exception as exc:  # noqa: BLE001
            print(f"  QueryFlags construction failed: {exc}")
            flags = None
    if flags is not None:
        print(f"  QueryFlags({QUERY!r}) = {flags!r}")
        for name in ("code_intent", "doc_intent", "is_doc_query", "is_code_query",
                     "definition_lookup", "bugfix", "is_definition_lookup"):
            if hasattr(flags, name):
                print(f"    flags.{name} = {getattr(flags, name)!r}")
    try:
        pol = resolve_retrieval_policy(flags) if flags is not None else None
    except Exception as exc:  # noqa: BLE001
        print(f"  resolve_retrieval_policy(flags) failed: {exc}")
        pol = None
    print(f"  resolved policy: {pol!r}")
    if pol is not None:
        for name in ("name", "policy", "docs_enabled", "enabled"):
            if hasattr(pol, name):
                print(f"    policy.{name} = {getattr(pol, name)!r}")


def l3_forced(root: Path) -> None:
    print()
    print("=" * 78)
    print("LAYER 3  forced doc_intent: can the target enter evidence top 8?")
    print("=" * 78)
    from ace_lite.index_stage import docs_channel as dc  # noqa: PLC0415
    from ace_lite.index_stage.docs_concept_map import expand_query_terms  # noqa: PLC0415
    from ace_lite.index_stage.terms import extract_terms  # noqa: PLC0415

    loaded = dc._load_sections(root=root, max_files=160, max_section_chars=2600)
    sections = loaded[0] if isinstance(loaded, tuple) else loaded
    terms = [str(t) for t in extract_terms(query=QUERY, memory_stage={})]
    expanded, applied = expand_query_terms(terms)
    tokens = dc._build_query_tokens(query=QUERY, terms=expanded)
    print(f"terms={terms} expanded={expanded} applied={applied}")
    print(f"tokens={list(tokens) if not hasattr(tokens,'keys') else dict(tokens)}")
    rows = dc._rank_sections(sections=sections, query_tokens=tokens, intent_weight=1.0)
    print(f"ranked rows={len(rows)} pool={len(sections)}")
    for i, r in enumerate(rows, 1):
        if str(r.get("path") or "") == TARGET_FILE and TARGET_ANCHOR in str(r.get("heading_path") or "") + str(r.get("heading") or ""):
            print(f"  TARGET {TARGET_ANCHOR} rank={i} score={r.get('score')} mt={r.get('matched_terms')}")
            break
    else:
        print(f"  TARGET {TARGET_ANCHOR} NOT in ranked rows at all")

    # Chinese tokenization of the query itself: what terms SHOULD exist?
    print()
    print("  query-side tokenization probes:")
    from ace_lite.index_stage.terms import _STOPWORDS  # noqa: PLC0415
    for w in ("每个", "阶段", "哪些", "目录", "被允许", "允许", "存在", "阶段门"):
        print(f"    {w}: in _STOPWORDS={w in _STOPWORDS}")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="zhdir-") as tmp:
        root = prepare(Path(tmp))
        l1_pipeline(root)
        l2_routing()
        l3_forced(root)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
