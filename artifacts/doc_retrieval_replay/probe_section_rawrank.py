"""Raw-rank diagnosis for parent-section chunks.

For each case, builds chunks for the target file alone (huge budget) and
reports the parent section's rank/score under:
  A) section evidence bonus ON (docs_payload from the real pipeline)
  B) section evidence bonus OFF
  C) A but with the default markdown per-file cap (2) and default-like
     top_k/budget, to see whether selection (not raw score) is the loss

Direct-call scores are only used for within-file relative ranking.
"""
from __future__ import annotations

import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

from cases_frozen import DOCS_CASES, MIXED_CASES, VERDICT_QUERIES  # noqa: E402
from known_ceilings import prepare  # noqa: E402

CASE_IDS = (
    "doc-crate-inventory",
    "doc-dependency-direction",
    "doc-stage-gate",
    "mixed-layout-gate-and-script",
)
TARGET = "docs/directory-conventions.md"


def find_parent(rows, anchor: str, line_start: int, line_end: int):
    for i, c in enumerate(rows, 1):
        qn = str(c.get("qualified_name") or "")
        if (
            anchor in qn
            and int(c.get("lineno") or 0) == line_start
            and int(c.get("end_lineno") or 0) == line_end
        ):
            return i, c
    return 0, None


def main() -> int:
    from ace_lite.chunking.builder import build_candidate_chunks
    from ace_lite.cli_app.orchestrator_factory import run_plan
    from ace_lite.indexer import build_index
    from ace_lite.index_stage.terms import extract_terms

    truths = {c.case_id: c for c in (*DOCS_CASES, *MIXED_CASES)}
    with tempfile.TemporaryDirectory(prefix="rawrank-") as td:
        root = prepare(Path(td))
        built = build_index(root_dir=str(root), languages=["rust", "markdown", "powershell"])
        files_map = built.get("files", built) if isinstance(built, dict) else built
        entry = files_map.get(TARGET, {})
        print(f"target symbols={len(entry.get('symbols', [])) if isinstance(entry, dict) else '?'}")

        for case_id in CASE_IDS:
            truth = truths[case_id]
            query = VERDICT_QUERIES[case_id]
            spec = truth.sections[0]
            terms = [str(t) for t in extract_terms(query=query, memory_stage={})]
            idx = run_plan(
                root=str(root), repo="dsh-rust", skills_dir=str(root / "skills"),
                top_k_files=8, chunk_disclosure="refs", query=query,
            )["index"]
            docs_payload = idx.get("docs") or {}
            cand = next(
                (r for r in idx.get("candidate_files", []) if str(r.get("path")) == TARGET),
                {"path": TARGET, "score": 10.0},
            )
            file_score = float(cand.get("score") or 0.0)
            print(f"\n=== {case_id}: {query}")
            print(f"  truth anchor={spec.heading_anchor!r} lines={spec.line_start}-{spec.line_end} file_score={file_score} terms={terms}")
            arms = [
                # name, evidence_weight, markdown_cap, top_k, budget, per_file, diversity
                ("A bonus+nocap", 2.2, 99, 500, 10**9, 99, False),
                ("B nobonus+nocap", 0.0, 99, 500, 10**9, 99, False),
                ("C bonus+cap2-defaultlike", 2.2, 2, 24, 1200, 3, True),
                ("D bonus+cap2-nodiv", 2.2, 2, 500, 10**9, 99, False),
            ]
            for name, ev_w, cap, topk, budget, pfl, div in arms:
                rows, _metrics = build_candidate_chunks(
                    root=str(root),
                    files_map=files_map,
                    candidates=[{"path": TARGET, "score": file_score}],
                    terms=terms,
                    top_k_files=1,
                    top_k_chunks=topk,
                    per_file_limit=pfl,
                    token_budget=budget,
                    disclosure_mode="refs",
                    snippet_max_lines=18,
                    snippet_max_chars=1200,
                    policy={
                        "chunk_weight": 1.05,
                        "markdown_section_per_file_limit": cap,
                    },
                    tokenizer_model="gpt-4o-mini",
                    diversity_enabled=div,
                    diversity_path_penalty=0.20,
                    diversity_symbol_family_penalty=0.30,
                    diversity_kind_penalty=0.10,
                    diversity_locality_penalty=0.0,
                    diversity_locality_window=24,
                    docs_payload=docs_payload,
                    section_evidence_weight=ev_w,
                )
                rank, row = find_parent(rows, spec.heading_anchor, spec.line_start, spec.line_end)
                print(f"  [{name}] n={len(rows)} parent_rank={rank}")
                if row is not None:
                    bd = row.get("score_breakdown") or {}
                    keys = {k: bd.get(k) for k in (
                        "file_prior", "path", "module", "symbol", "signature",
                        "reference", "section_evidence_bonus",
                        "section_evidence_heading", "section_evidence_reason",
                        "diversity_penalty",
                    ) if k in bd}
                    print(f"    score={row.get('score')} bd={keys}")
                else:
                    tgt = [r for r in rows if spec.heading_anchor in str(r.get("qualified_name") or "")]
                    print(f"    anchor-chunks={[(r.get('lineno'), r.get('end_lineno'), r.get('score')) for r in tgt]}")
                    print(f"    top3={[(r.get('lineno'), r.get('score')) for r in rows[:3]]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
