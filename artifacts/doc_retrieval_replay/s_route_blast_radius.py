"""Is `doc-lib-rs-rules` fixable by routing alone, and is that route safe?

The S round showed that "which evidence is present" cannot gate the priors. But
it also produced a cleaner fact: four docs cases have zero evidence because the
route sent them to `general`, and forcing `doc_intent` recovers exactly one of
them:

    doc-crate-inventory        general  absent   doc_intent  absent   (recall gap)
    doc-dependency-direction   general  absent   doc_intent  absent   (recall gap)
    doc-lib-rs-rules           general  absent   doc_intent  RANK 1   (route only)
    doc-stage-gate             general  RANK 5   doc_intent  RANK 8   (route is worse)

So the only case routing can win is `doc-lib-rs-rules`, and one existing case
gets worse if the route is widened carelessly. This measures the blast radius of
the narrowest possible rule for it: a question that both asks for *rules* and
names a *file*.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

NORMATIVE = ("rules", "rule", "convention", "conventions", "standard", "standards")
FILE_MENTION = re.compile(
    r"\b[\w./-]+\.(?:rs|py|ts|tsx|js|jsx|go|sh|bash|ps1|psm1|md|toml|yaml|yml|json)\b"
)


def wants_docs(query: str) -> bool:
    lowered = str(query or "").lower()
    return any(t in lowered for t in NORMATIVE) and bool(FILE_MENTION.search(lowered))


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: s_route_blast_radius.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    from ace_lite.cli_app.orchestrator_factory import run_plan
    from ace_lite.index_stage.policy import resolve_retrieval_policy
    from cases_frozen import ALL_CASES, VERDICT_QUERIES
    from gate import evaluate

    flips = []
    for truth in ALL_CASES:
        query = VERDICT_QUERIES.get(truth.case_id, "")
        if not query:
            continue
        current = resolve_retrieval_policy(
            query=query,
            retrieval_policy="auto",
            policy_version="v1",
            cochange_enabled=True,
            embedding_enabled=False,
        )["name"]
        if wants_docs(query) and current != "doc_intent":
            flips.append({"case_id": truth.case_id, "from": current, "query": query})

    rows = []
    for truth in ALL_CASES:
        query = VERDICT_QUERIES.get(truth.case_id, "")
        if not query:
            continue
        kwargs = {"retrieval_policy": "doc_intent"} if wants_docs(query) else {}
        index = run_plan(
            root=root,
            repo="dsh-rust",
            skills_dir=str(Path(root) / "skills"),
            top_k_files=8,
            chunk_disclosure="refs",
            query=query,
            **kwargs,
        )["index"]
        result = evaluate(
            truth=truth,
            candidate_files=index.get("candidate_files", []) or [],
            candidate_chunks=index.get("candidate_chunks", []) or [],
            top_k_files=8,
        )
        rows.append(result.as_dict() | {"case_id": truth.case_id})

    summary = {
        col: sum(1 for r in rows if r.get(col))
        for col in ("file_hit", "section_hit", "symbol_hit", "answer_visible")
    }
    report = {"would_flip": flips, "summary": summary, "rows": rows}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"queries the rule would flip: {len(flips)}")
    for item in flips:
        print(f"   {item['case_id']:30} {item['from']:12} {item['query'][:50]}")
    print("\nwith the rule applied:")
    print("   ", summary)
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
