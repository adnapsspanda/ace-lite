"""capability-A: python BM25 ranks target #2, real pipeline misses it. Which backend?

Production collect_docs_signals picks FTS5 (mirror/in-memory) when available, else
python BM25. My pool probe called _rank_sections (python) directly. This calls the
real collector with max_sections=64 and reports the backend it actually used, the
target's rank/score there, and the same for python BM25 on identical tokens.
"""
from __future__ import annotations
import json, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from known_ceilings import prepare  # noqa

QUERIES = [
    ("capability-A", "which session and storage capabilities are supported", "docs/capability-matrix.md", "二、Session"),
    ("reuse-A", "how many crates are there really", "docs/dsh-reuse-policy.md", "1.3"),
    ("toolA", "what are the steps of a tool execution", "docs/dsh-rust-architecture-v2.md", "8.2"),
]

def main():
    import ace_lite.index_stage.docs_channel as dc
    from ace_lite.index_stage.terms import extract_terms
    from ace_lite.index_stage.docs_concept_map import expand_query_terms
    out = {}
    with tempfile.TemporaryDirectory(prefix="div-") as tmp:
        root = prepare(Path(tmp))
        for name, q, target, anchor in QUERIES:
            terms = [str(t) for t in extract_terms(query=q, memory_stage={})]
            expanded, _ = expand_query_terms(terms)
            tokens = dc._build_query_tokens(query=q, terms=expanded)
            # REAL collector (production backend selection), wide window
            payload = dc.collect_docs_signals(root=root, query=q, terms=expanded,
                                              enabled=True, intent_weight=1.35, max_sections=64)
            ev = payload.get("evidence") or []
            ev_rank = 0; ev_score = None; ev_matched = None
            for i, e in enumerate(ev):
                if str(e.get("path")) == target:
                    ev_rank = i + 1; ev_score = round(float(e.get("score") or 0), 2)
                    ev_matched = e.get("matched_terms")
                    break
            # anchor-specific: best target row whose heading contains anchor
            anchor_rank = 0; anchor_score = None
            for i, e in enumerate(ev):
                if str(e.get("path")) == target and anchor in str(e.get("heading") or "") + str(e.get("heading_path") or ""):
                    anchor_rank = i + 1; anchor_score = round(float(e.get("score") or 0), 2)
                    break
            # PYTHON BM25 on identical tokens/sections
            sections, *_ = dc._load_sections(root=root, max_files=160, max_section_chars=2600)
            py_rows = dc._rank_sections(sections=sections, query_tokens=tokens, intent_weight=1.35)
            py_rank = 0; py_score = None
            for i, r in enumerate(py_rows):
                h = str(r.get("heading_path") or "") + " " + str(r.get("heading") or "")
                if str(r.get("path")) == target and anchor in h:
                    py_rank = i + 1; py_score = round(float(r.get("score") or 0), 2)
                    break
            out[name] = {
                "query": q, "tokens": tokens,
                "backend": payload.get("backend") or payload.get("retrieval_backend"),
                "payload_keys": sorted(payload.keys()),
                "real_evidence_n": len(ev),
                "real_target_rank": ev_rank, "real_target_score": ev_score, "real_matched": ev_matched,
                "real_anchor_rank": anchor_rank, "real_anchor_score": anchor_score,
                "python_anchor_rank": py_rank, "python_anchor_score": py_score,
                "real_top3": [(str(e.get("path")), round(float(e.get("score") or 0),2)) for e in ev[:3]],
            }
            print(f"=== {name}")
            print(f"  backend={out[name]['backend']} ev_n={len(ev)} tokens={tokens}")
            print(f"  REAL collector: target_rank={ev_rank} score={ev_score} matched={ev_matched} anchor_rank={anchor_rank} anchor_score={anchor_score}")
            print(f"  PYTHON BM25   : anchor_rank={py_rank} score={py_score}")
    Path("artifacts/doc_retrieval_replay/out_divergence.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("\nwrote out_divergence.json")

if __name__ == "__main__":
    main()
