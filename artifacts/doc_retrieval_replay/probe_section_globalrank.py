"""Global-rank diagnosis for parent-section chunks.

Calls build_candidate_chunks with the *real* top-8 file candidates and the
real docs payload, then reports the parent section row's rank at every
stage the builder exposes: raw score order (recomputed from the selected
breakdowns is not available, so instead we re-run with oversized top_k
and budget), the preselect window, and the final selection.

Also varies the two knobs a narrow fix could plausibly turn:
  (a) markdown_section_per_file_limit 2 -> 6
  (b) chunk_section_evidence_weight 2.2 -> 6.0
and reports parent rank + whether it survives into the selected set.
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
)
TARGET = "docs/directory-conventions.md"


def parent_row(rows, anchor: str, line_start: int, line_end: int):
    for i, c in enumerate(rows, 1):
        if (
            str(c.get("path") or "") == TARGET
            and anchor in str(c.get("qualified_name") or "")
            and int(c.get("lineno") or 0) == line_start
            and int(c.get("end_lineno") or 0) == line_end
        ):
            return i, c
    return 0, None


def main() -> int:
    from ace_lite.chunking.builder import build_candidate_chunks
    from ace_lite.cli_app.orchestrator_factory import run_plan
    from ace_lite.indexer import build_index

    truths = {c.case_id: c for c in (*DOCS_CASES, *MIXED_CASES)}
    with tempfile.TemporaryDirectory(prefix="globalrank-") as td:
        root = prepare(Path(td))
        built = build_index(root_dir=str(root), languages=["rust", "markdown", "powershell"])
        files_map = built.get("files", built) if isinstance(built, dict) else built

        for case_id in CASE_IDS:
            truth = truths[case_id]
            query = VERDICT_QUERIES[case_id]
            spec = truth.sections[0]
            idx = run_plan(
                root=str(root), repo="dsh-rust", skills_dir=str(root / "skills"),
                top_k_files=8, chunk_disclosure="refs", query=query,
            )["index"]
            docs_payload = idx.get("docs") or {}
            candidates = idx.get("candidate_files") or []
            terms = idx.get("terms") or []
            print(f"\n=== {case_id}: {query}")
            print(f"  truth {spec.heading_anchor!r} {spec.line_start}-{spec.line_end} candidates={len(candidates)} terms={terms}")
            arms = [
                ("base(cap2,w2.2,top24)", 2, 2.2, 24, 1200, 3, True),
                ("cap6", 6, 2.2, 24, 1200, 3, True),
                ("w6.0", 2, 6.0, 24, 1200, 3, True),
                ("cap6+w6.0", 6, 6.0, 24, 1200, 3, True),
                ("wide(top500,bigbudget,cap99)", 99, 2.2, 500, 10**9, 99, False),
            ]
            for name, cap, weight, topk, budget, pfl, div in arms:
                rows, metrics = build_candidate_chunks(
                    root=str(root),
                    files_map=files_map,
                    candidates=candidates,
                    terms=[str(t) for t in terms],
                    top_k_files=8,
                    top_k_chunks=topk,
                    per_file_limit=pfl,
                    token_budget=budget,
                    disclosure_mode="refs",
                    snippet_max_lines=18,
                    snippet_max_chars=1200,
                    policy={
                        "chunk_weight": 1.05,
                        "markdown_section_per_file_limit": cap,
                        "chunk_section_evidence_enabled": True,
                    },
                    tokenizer_model="gpt-4o-mini",
                    diversity_enabled=div,
                    diversity_path_penalty=0.20,
                    diversity_symbol_family_penalty=0.30,
                    diversity_kind_penalty=0.10,
                    diversity_locality_penalty=0.0,
                    diversity_locality_window=24,
                    docs_payload=docs_payload,
                    section_evidence_weight=weight,
                )
                rank, row = parent_row(rows, spec.heading_anchor, spec.line_start, spec.line_end)
                tgt = [r for r in rows if str(r.get("path") or "") == TARGET]
                print(f"  [{name}] n={len(rows)} parent_rank={rank} target_chunks={len(tgt)} boosted={metrics.get('section_evidence_boosted_chunk_count')}")
                if row is not None:
                    bd = row.get("score_breakdown") or {}
                    print(f"    score={row.get('score')} bonus={bd.get('section_evidence_bonus')} reason={bd.get('section_evidence_reason')} heading={bd.get('section_evidence_heading')!r} file_prior={bd.get('file_prior')}")
                for r in tgt[:6]:
                    print(f"    tgt lines={r.get('lineno')}-{r.get('end_lineno')} score={r.get('score')} qn={str(r.get('qualified_name'))[-60:]!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
