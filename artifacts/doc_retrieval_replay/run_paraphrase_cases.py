"""Run the v2 paraphrase holdout, so wording-sensitivity has a metric.

`cases_v2.py` has carried 11 paraphrase pairs since M1. Each pair asks the same
question two ways, precisely so that "learned the wording" shows up as a gap
between the phrasings. M1 even recorded routing instability (5/11) as a hard
requirement for M3's predicate work.

That requirement never became a gate. Measured now, on the current build:

    routing level   2/11 unstable   (was 5/11 in M1 -- the question-word fix helped)
    file level      5/11 disagree   (3 lose the hit, 2 gain one)

So the pair set is doing its job as a probe and no gate reads it. This runner
exists to fix the second half. It reports one question: **does the same concept
asked two ways still land in the same place?** It deliberately does not report a
score to maximise -- a higher A or B number is not the goal, consistency is.

Wired into `regression_gate.py` as mode `para`, compared on the *set of
disagreeing pairs* rather than on hit counts, so it can never be satisfied by
trading one phrasing against the other.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

TOP_K = 8


def _run_one(root: str, truth, query: str) -> dict[str, object]:
    from ace_lite.cli_app.orchestrator_factory import run_plan
    from ace_lite.index_stage.policy import resolve_retrieval_policy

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
    targets = tuple(str(p) for p in (truth.files or ()))
    hits = [p for p in files[:TOP_K] if p in targets]
    return {
        "route": policy["name"],
        "file_hit": bool(hits),
        "file_rank": (files.index(hits[0]) + 1) if hits else 0,
    }


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: run_paraphrase_cases.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    from cases_v2 import PARAPHRASE_QUERIES, V2_CASES

    rows = []
    for truth in V2_CASES:
        pair = PARAPHRASE_QUERIES.get(truth.case_id)
        if not pair:
            continue
        a = _run_one(root, truth, pair[0])
        b = _run_one(root, truth, pair[1])
        rows.append(
            {
                "case_id": truth.case_id,
                "query_a": pair[0],
                "query_b": pair[1],
                "a": a,
                "b": b,
                "route_agree": a["route"] == b["route"],
                "file_agree": a["file_hit"] == b["file_hit"],
            }
        )

    # The gate compares per-case booleans, so expose them under the same field
    # names the other modes use: a pair is "sane" when both phrasings agree on
    # file delivery AND on route. Letting either drift is the failure mode this
    # set exists to catch, so both are folded into one judged boolean per case.
    # Four classes, because "the phrasings agree" is not the same as "delivery
    # works". An earlier version judged a pair on agreement alone, which made
    # `both` (both phrasings hit) and `neither` (both phrasings miss) score
    # identically -- so a pair sliding from both to neither was invisible, and
    # 2 both + 4 neither added up to the reported 6/11. Agreement is necessary
    # but not sufficient: the judged column is "both phrasings delivered".
    for row in rows:
        a_hit = bool(row["a"]["file_hit"])
        b_hit = bool(row["b"]["file_hit"])
        if a_hit and b_hit:
            row["class"] = "both"
        elif a_hit:
            row["class"] = "a_only"
        elif b_hit:
            row["class"] = "b_only"
        else:
            row["class"] = "neither"
        row["file_hit"] = row["class"] == "both"
        row["agrees"] = bool(row["file_agree"] and row["route_agree"])

    disagree_file = [r["case_id"] for r in rows if not r["file_agree"]]
    disagree_route = [r["case_id"] for r in rows if not r["route_agree"]]
    consistent = [r for r in rows if r["agrees"]]
    delivered = [r for r in rows if r["file_hit"]]

    counts = {name: 0 for name in ("both", "a_only", "b_only", "neither")}
    for row in rows:
        counts[row["class"]] += 1

    summary = {
        "n_cases": len(rows),
        # Judged column: both phrasings delivered. `neither` does NOT count --
        # agreement between two failures is not success.
        "file_hits": len(delivered),
        "file_n": len(rows),
        "section_hits": 0,
        "section_n": 0,
        "symbol_hits": 0,
        "symbol_n": 0,
        "answer_visible": 0,
        "answer_n": 0,
        "mrr": 0.0,
        # Layering travels with the summary so the gate output itself shows the
        # decomposition; a single number hid `neither` once already.
        "para_both": counts["both"],
        "para_a_only": counts["a_only"],
        "para_b_only": counts["b_only"],
        "para_neither": counts["neither"],
        "para_agreeing": len(consistent),
        "file_disagreements": disagree_file,
        "route_disagreements": disagree_route,
        "neither_cases": [r["case_id"] for r in rows if r["class"] == "neither"],
    }
    report = {"mode": "para", "summary": summary, "rows": rows, "disagreements": {
        "file": disagree_file,
        "route": disagree_route,
    }}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"{'class':9} {'case':32} {'routeA':11} {'routeB':11} {'A':>3} {'B':>3}")
    for row in rows:
        print(
            f"{row['class']:9} {row['case_id']:30} {row['a']['route']:11} "
            f"{row['b']['route']:11} "
            f"{('Y' if row['a']['file_hit'] else '-'):>3} "
            f"{('Y' if row['b']['file_hit'] else '-'):>3}"
        )
    print()
    print(
        f"layering: both={counts['both']} a_only={counts['a_only']} "
        f"b_only={counts['b_only']} neither={counts['neither']} (n={len(rows)})"
    )
    print(f"both phrasings delivered: {len(delivered)}/{len(rows)}")
    print(f"phrasings agreeing on delivery+route: {len(consistent)}/{len(rows)}")
    print(f"file disagreements ({len(disagree_file)}): {disagree_file or 'none'}")
    print(f"route disagreements ({len(disagree_route)}): {disagree_route or 'none'}")
    print(f"neither (both phrasings missed): {summary['neither_cases'] or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
