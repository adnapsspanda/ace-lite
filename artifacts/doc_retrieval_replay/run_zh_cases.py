"""Run the Chinese case set, so the Chinese word tables have a metric.

The frozen set is 20 English questions, which is why a Chinese-side word-table
defect survived every gate. This runs `cases_zh.py` through the same public entry
and prints the columns, plus the route each question takes, so a regression in the
Chinese tables shows up as a number instead of as silence.

This is not wired into the regression gate on purpose: the Chinese set is new and
its baseline has to be established first. Adoption is a separate decision.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

TOP_K = 8
COLUMNS = ("file_hit", "section_hit", "answer_visible")


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: run_zh_cases.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    from ace_lite.cli_app.orchestrator_factory import run_plan
    from ace_lite.index_stage.policy import resolve_retrieval_policy
    from cases_zh import CHINESE_CASES, CHINESE_VERDICT_QUERIES, self_check
    from gate import evaluate

    issues = self_check()
    if issues:
        for issue in issues:
            print(f"PROBLEM: {issue}", file=sys.stderr)
        return 2

    rows = []
    for truth in CHINESE_CASES:
        query = CHINESE_VERDICT_QUERIES[truth.case_id]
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
        result = evaluate(
            truth=truth,
            candidate_files=index.get("candidate_files", []) or [],
            candidate_chunks=index.get("candidate_chunks", []) or [],
            top_k_files=TOP_K,
        )
        row = result.as_dict()
        row["query"] = query
        row["route"] = policy["name"]
        docs = index.get("docs") or {}
        row["docs_enabled"] = docs.get("enabled")
        rows.append(row)

    totals = {col: sum(1 for r in rows if r.get(col)) for col in COLUMNS}
    # The gate reads `summary` with the same column names as the English set, so
    # emit that shape too rather than making the gate special-case this runner.
    summary = {
        "file_hits": totals["file_hit"],
        "file_n": len(rows),
        "section_hits": totals["section_hit"],
        "section_n": sum(1 for r in rows if r.get("requires_section")),
        "symbol_hits": 0,
        "symbol_n": 0,
        "answer_visible": totals["answer_visible"],
        "answer_n": sum(1 for r in rows if r.get("requires_answer")),
        "mrr": round(
            sum(
                (1.0 / r["file_rank"]) if r.get("file_hit") and r.get("file_rank") else 0.0
                for r in rows
            )
            / max(1, len(rows)),
            6,
        ),
    }
    report = {"totals": totals, "summary": summary, "rows": rows}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"{'case':36} {'route':11} {'file':>5} {'sect':>5} {'ans':>5}  query")
    for row in rows:
        print(
            f"{row['case_id']:36} {row['route']:11} "
            f"{('Y' if row['file_hit'] else '-'):>5} "
            f"{('Y' if row['section_hit'] else '-'):>5} "
            f"{('Y' if row['answer_visible'] else '-'):>5}  {row['query']}"
        )
    print(f"\ntotals: {totals}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
