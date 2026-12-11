"""R: switch the code-oriented priors by *evidence*, not by route verdict.

The deadlock found this round:

    route mislabels a code question as doc_intent
      -> the code-oriented priors (tests penalty / impl boost) keep its file in
         the window, so the mistake is invisible
      -> a docs question needs those priors relaxed to win
      -> relaxing them exposes the mislabelled code question
      -> guarding the route needs a vocabulary of "code subjects" that cannot
         be enumerated

This tests the way out that does not depend on the route being right: let the
presence of *strong docs evidence* decide whether to relax the priors.

    docs evidence exists and is confident  -> relax code priors (docs wins)
    no docs evidence                        -> keep code priors (code wins)

A question that is really about code produces no docs evidence, so it keeps its
safety net even if the route mislabelled it. A question that is really about
docs produces evidence, so it gets the relaxed treatment.

Nothing is merged; this measures whether the idea holds.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

TOP_K = 8
# "confident" = the top evidence row scores at least this much. Chosen from the
# observed spread: rewarded docs rows sit above ~12, weak ones below ~8.
CONFIDENT_EVIDENCE_SCORE = 12.0


def run_case(
    root: str,
    truth: Any,
    query: str,
    *,
    relax_by_evidence: bool,
) -> dict[str, Any]:
    import ace_lite.index_stage.priors as priors_module
    import ace_lite.pipeline.stages.index as index_stage
    from ace_lite.cli_app.orchestrator_factory import run_plan
    from gate import evaluate

    original_priors = index_stage.apply_candidate_priors

    def patched_priors(**kwargs: Any) -> Any:
        docs_payload = kwargs.get("docs_payload") or {}
        evidence = docs_payload.get("evidence") or []
        top_score = 0.0
        if evidence and isinstance(evidence[0], dict):
            try:
                top_score = float(evidence[0].get("score") or 0.0)
            except (TypeError, ValueError):
                top_score = 0.0

        policy = dict(kwargs.get("policy") or {})
        if relax_by_evidence and top_score >= CONFIDENT_EVIDENCE_SCORE:
            # Strong docs evidence: this question really is about documentation,
            # so the code-oriented priors must not fight it.
            policy["tests_path_penalty"] = 0.0
            policy["impl_path_boost"] = 0.0
            policy["rankers_focus_boost"] = 0.0
        kwargs = dict(kwargs, policy=policy)
        return original_priors(**kwargs)

    index_stage.apply_candidate_priors = patched_priors
    try:
        index = run_plan(
            root=root,
            repo="dsh-rust",
            skills_dir=str(Path(root) / "skills"),
            top_k_files=TOP_K,
            chunk_disclosure="refs",
            query=query,
        )["index"]
    finally:
        index_stage.apply_candidate_priors = original_priors

    result = evaluate(
        truth=truth,
        candidate_files=index.get("candidate_files", []) or [],
        candidate_chunks=index.get("candidate_chunks", []) or [],
        top_k_files=TOP_K,
    )
    return result.as_dict() | {"case_id": truth.case_id}


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(
            "usage: r_evidence_gated_priors.py <corpus-root> <output.json>",
            file=sys.stderr,
        )
        return 2
    root, out_path = argv[1], Path(argv[2])

    from cases_frozen import ALL_CASES, VERDICT_QUERIES

    def collect(*, relax: bool) -> list[dict[str, Any]]:
        return [
            run_case(root, truth, VERDICT_QUERIES[truth.case_id], relax_by_evidence=relax)
            for truth in ALL_CASES
            if VERDICT_QUERIES.get(truth.case_id)
        ]

    baseline = collect(relax=False)
    candidate = collect(relax=True)

    def summarise(rows: list[dict[str, Any]]) -> dict[str, int]:
        return {
            col: sum(1 for r in rows if r.get(col))
            for col in ("file_hit", "section_hit", "symbol_hit", "answer_visible")
        }

    base_hits = {(r["case_id"], c) for r in baseline for c in ("file_hit", "section_hit", "symbol_hit", "answer_visible") if r.get(c)}
    cand_hits = {(r["case_id"], c) for r in candidate for c in ("file_hit", "section_hit", "symbol_hit", "answer_visible") if r.get(c)}

    report = {
        "threshold": CONFIDENT_EVIDENCE_SCORE,
        "baseline": summarise(baseline),
        "candidate": summarise(candidate),
        "gained": sorted(f"{a}:{b}" for a, b in cand_hits - base_hits),
        "lost": sorted(f"{a}:{b}" for a, b in base_hits - cand_hits),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print("baseline :", report["baseline"])
    print("candidate:", report["candidate"])
    print("\ngained:", report["gained"] or "none")
    print("lost  :", report["lost"] or "none")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
