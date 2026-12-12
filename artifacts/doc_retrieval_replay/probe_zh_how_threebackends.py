"""Narrow verification: `zh-how-does-docs-channel-load` (round 30). Diagnosis only.

Checks, with the REAL pipeline (`run_plan`) as the authority and the docs
channel internals labelled by backend (scores are never compared across
backends -- ranks only):

  L1  token chain: extract_terms -> expanded -> query_tokens. Do Chinese
      content words (文档/通道/加载/章节) survive into query tokens?
  L2  per-backend target rank in the SECTION pool (docs/directory-conventions.md):
      Python BM25 (_rank_sections), FTS5 mirror (_rank_sections_mirror_fts5),
      and the fused `run_plan` evidence. `None` = absent from that backend.
  L3  first-loss layer: token / section ranking / chunk selection.

Run:
    .\\.venv\\Scripts\\python.exe -X utf8 artifacts\\doc_retrieval_replay\\probe_zh_how_threebackends.py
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
CONTENT_WORDS = ("文档", "通道", "加载", "章节")
TOP_K = 8


def _best_rank(rows) -> tuple[int | None, object, object]:
    best_rank, best_score, best_heading = None, None, None
    for i, r in enumerate(rows, 1):
        if str(r.get("path") or "") == TARGET_FILE:
            if best_rank is None:
                best_rank, best_score, best_heading = i, r.get("score"), r.get("heading")
                break
    return best_rank, best_score, best_heading


def main() -> int:
    from ace_lite.cli_app.orchestrator_factory import run_plan  # noqa: PLC0415
    from ace_lite.index_stage import docs_channel as dc  # noqa: PLC0415
    from ace_lite.index_stage.docs_concept_map import expand_query_terms  # noqa: PLC0415
    from ace_lite.index_stage.terms import extract_terms  # noqa: PLC0415

    terms = extract_terms(query=QUERY, memory_stage={})
    expanded, applied = expand_query_terms([str(t) for t in terms])
    tokens = dc._build_query_tokens(query=QUERY, terms=expanded)
    tok_list = list(tokens) if not hasattr(tokens, "keys") else list(tokens.keys())

    print("=" * 78)
    print("LAYER 1  token chain (Chinese content words?)")
    print("=" * 78)
    print(f"query    : {QUERY}")
    print(f"extract  : {terms}")
    print(f"expanded : {expanded} applied={applied}")
    print(f"query_tok: {tok_list}")
    for w in CONTENT_WORDS:
        print(f"  content word {w!r}: in_extract={w in terms} in_expanded={w in expanded} in_tokens={w in tok_list}")
    print(f"ANY Chinese content word in tokens: {any(w in tok_list for w in CONTENT_WORDS)}")
    print()

    with tempfile.TemporaryDirectory(prefix="zhhow30-") as tmp:
        root = prepare(Path(tmp))

        print("=" * 78)
        print("LAYER 2  per-backend target rank (SECTION pool; ranks only)")
        print("=" * 78)
        loaded = dc._load_sections(root=root, max_files=160, max_section_chars=2600)
        sections = loaded[0] if isinstance(loaded, tuple) else loaded
        print(f"section pool: {len(sections)}")

        # Python BM25 (single backend, direct)
        py_rows = dc._rank_sections(sections=sections, query_tokens=tokens, intent_weight=1.0)
        pr, ps, ph = _best_rank(py_rows)
        print(f"[python_bm25] rows={len(py_rows)} target_best_rank={pr} score={ps} heading={ph}")

        # FTS5 mirror (the backend the fused pipeline prefers)
        try:
            from ace_lite.sqlite_mirror import ensure_docs_fts_mirror, resolve_mirror_db_path  # noqa: PLC0415

            fp = loaded[1] if isinstance(loaded, tuple) and len(loaded) > 1 else "nofp"
            db = resolve_mirror_db_path(root=root)
            res = ensure_docs_fts_mirror(db_path=db, docs_fingerprint=fp, sections=sections)
            print(f"[mirror] enabled={res.enabled} path={db}")
            if res.enabled:
                fts_rows = dc._rank_sections_mirror_fts5(
                    sections=sections, query_tokens=tokens, intent_weight=1.0,
                    db_path=db, limit=min(len(sections), 512),
                )
                fr, fs, fh = _best_rank(fts_rows)
                print(f"[fts5_mirror] rows={len(fts_rows)} target_best_rank={fr} score={fs} heading={fh}")
                # fused rank (same helper the pipeline uses): RRF of fts + python
                try:
                    fused_rows = dc._fuse_ranked_sections(fts_rows, py_rows)
                    fur, fus, fuh = _best_rank(fused_rows)
                    print(f"[fused_sections] rows={len(fused_rows)} target_best_rank={fur} score={fus} heading={fuh}")
                except Exception as exc2:  # noqa: BLE001
                    print(f"[fused_sections] ERROR {type(exc2).__name__}: {exc2}")
            else:
                print("[fts5_mirror] disabled; skipping")
        except Exception as exc:  # noqa: BLE001
            print(f"[fts5_mirror] ERROR {type(exc).__name__}: {exc}")

        # Fused real pipeline (authoritative verdict)
        idx = run_plan(
            root=str(root), repo="dsh-rust", skills_dir=str(root / "skills"),
            top_k_files=TOP_K, chunk_disclosure="refs", query=QUERY,
        )["index"]
        docs = idx.get("docs") or {}
        ev = docs.get("evidence") or []
        files = [str(r.get("path") or "") for r in idx.get("candidate_files", [])]
        print(f"[fused run_plan] backend={docs.get('backend')} enabled={docs.get('enabled')} "
              f"reason={docs.get('reason')} evidence={len(ev)}")
        print(f"  target_in_evidence={any(str(e.get('path')) == TARGET_FILE for e in ev)} "
              f"target_in_candidates={TARGET_FILE in files}")
        dps = (docs.get("hints") or {}).get("doc_path_scores") or []
        tr = [i for i, r in enumerate(dps, 1) if r.get("value") == TARGET_FILE]
        print(f"  doc_path_scores target_rank={tr[0] if tr else None} entries={len(dps)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
