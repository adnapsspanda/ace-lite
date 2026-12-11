"""Which side of a paraphrase pair is right when the two disagree?

The manager measured 5/11 paraphrase groups inconsistent at the file layer and
deliberately left them unfixed, on the grounds that "A gains, B loses" and "B
gains, A loses" are opposite shapes and there is no evidence for which wording
*should* hit. That is the right caution, but the question is answerable without
guessing: a paraphrase group targets one document, and the truth is the same
document in both phrasings. So "which is right" is not a matter of taste -- if
one wording delivers the document and the other does not, the one that does not is
the failure, regardless of which arm it is.

This checks that assumption before it is used: for each inconsistent group, what
document does each wording actually return, and is the target reachable at all.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

TOP_K = 8


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: paraphrase_disagreement.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    from ace_lite.cli_app.orchestrator_factory import run_plan
    from ace_lite.index_stage.policy import resolve_retrieval_policy
    from cases_v2 import PARAPHRASE_QUERIES, V2_CASES

    truth = {case.case_id: case for case in V2_CASES}

    rows: list[dict[str, Any]] = []
    for case_id, (main_q, para_q) in PARAPHRASE_QUERIES.items():
        case = truth.get(case_id)
        if case is None:
            continue
        targets = {str(p) for p in case.files}

        arms: dict[str, dict[str, Any]] = {}
        for label, query in (("A", main_q), ("B", para_q)):
            policy = resolve_retrieval_policy(
                query=query,
                retrieval_policy="auto",
                policy_version="v1",
                cochange_enabled=True,
                embedding_enabled=False,
            )
            index = run_plan(
                root=root,
                repo="dsh-rust",
                skills_dir=str(Path(root) / "skills"),
                top_k_files=TOP_K,
                chunk_disclosure="refs",
                query=query,
            )["index"]
            files = [str(r.get("path") or "") for r in index.get("candidate_files", [])]
            hit = next((i + 1 for i, p in enumerate(files[:TOP_K]) if p in targets), 0)
            arms[label] = {
                "query": query,
                "route": policy["name"],
                "file_rank": hit,
                "top5": files[:5],
            }

        a_hit = arms["A"]["file_rank"] > 0
        b_hit = arms["B"]["file_rank"] > 0
        if a_hit and b_hit:
            shape = "both"
        elif a_hit:
            shape = "A-only"
        elif b_hit:
            shape = "B-only"
        else:
            shape = "neither"

        rows.append(
            {
                "case_id": case_id,
                "targets": sorted(targets),
                "shape": shape,
                "route_a": arms["A"]["route"],
                "route_b": arms["B"]["route"],
                "rank_a": arms["A"]["file_rank"],
                "rank_b": arms["B"]["file_rank"],
                "a": arms["A"],
                "b": arms["B"],
            }
        )

    counts: dict[str, int] = {}
    for row in rows:
        counts[row["shape"]] = counts.get(row["shape"], 0) + 1

    report = {"counts": counts, "rows": rows}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"shapes: {counts}\n")
    for row in rows:
        if row["shape"] == "both":
            continue
        print(f"=== {row['case_id']}  [{row['shape']}]  targets={row['targets']}")
        print(f"    A rank={row['rank_a']:2} route={row['route_a']:12} {row['a']['query'][:56]}")
        print(f"      top5: {row['a']['top5'][:3]}")
        print(f"    B rank={row['rank_b']:2} route={row['route_b']:12} {row['b']['query'][:56]}")
        print(f"      top5: {row['b']['top5'][:3]}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
