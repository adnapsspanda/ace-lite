"""What separates a real docs question from a code question in the evidence?

The evidence-gated-priors idea needs a signal available inside priors.py, at the
moment the code-oriented priors are about to fire. Candidates:

    evidence top score         absolute confidence of the best section
    evidence count             how many sections matched
    evidence target spread     gap between best and worst
    docs intent weight         the profile's own weight for docs

`legacy-zstd-decode` is a code question whose top evidence score is 19.6, which
is not obviously low, so an absolute threshold is unlikely to separate the two
classes. This measures the distribution over the whole frozen set before
choosing anything.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: s_evidence_signal.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    import ace_lite.index_stage.priors as priors_module
    import ace_lite.pipeline.stages.index as index_stage
    from ace_lite.cli_app.orchestrator_factory import run_plan
    from cases_frozen import ALL_CASES, VERDICT_QUERIES

    records: dict[str, dict[str, Any]] = {}
    original = index_stage.apply_candidate_priors

    current_query = {"q": ""}

    def spy(**kwargs: Any) -> Any:
        docs_payload = kwargs.get("docs_payload") or {}
        evidence = [r for r in (docs_payload.get("evidence") or []) if isinstance(r, dict)]
        scores = []
        for row in evidence:
            try:
                scores.append(float(row.get("score") or 0.0))
            except (TypeError, ValueError):
                continue
        policy = kwargs.get("policy") or {}
        records[current_query["q"]] = {
            "evidence_count": len(evidence),
            "top_score": round(max(scores), 4) if scores else 0.0,
            "min_score": round(min(scores), 4) if scores else 0.0,
            "score_spread": round((max(scores) - min(scores)), 4) if scores else 0.0,
            "distinct_paths": len({str(r.get("path") or "") for r in evidence}),
            "docs_weight": policy.get("docs_weight"),
            "policy_name": policy.get("name"),
        }
        return original(**kwargs)

    index_stage.apply_candidate_priors = spy
    try:
        for truth in ALL_CASES:
            query = VERDICT_QUERIES.get(truth.case_id, "")
            if not query:
                continue
            current_query["q"] = truth.case_id
            run_plan(
                root=root,
                repo="dsh-rust",
                skills_dir=str(Path(root) / "skills"),
                top_k_files=8,
                chunk_disclosure="refs",
                query=query,
            )
    finally:
        index_stage.apply_candidate_priors = original

    from cases_frozen import GROUPS

    group_of = {
        case.case_id: group for group, cases in GROUPS.items() for case in cases
    }
    enriched = {
        cid: {**data, "group": group_of.get(cid, "?")}
        for cid, data in records.items()
    }
    report = {"rows": enriched}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"{'case':34} {'grp':9} {'n':>2} {'top':>8} {'min':>8} {'spread':>8} {'paths':>5} {'docs_w':>6}")
    for cid, data in sorted(enriched.items(), key=lambda kv: -kv[1]["top_score"]):
        print(
            f"{cid:34} {data['group']:9} {data['evidence_count']:>2} "
            f"{data['top_score']:>8} {data['min_score']:>8} {data['score_spread']:>8} "
            f"{data['distinct_paths']:>5} {str(data['docs_weight']):>6}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
