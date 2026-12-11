"""Is the negative-sample regression real, or a reporting artefact?

The manager measured forcing doc_intent as:

    file hits: default 16 -> doc_intent 18
    LOSS  legacy-zstd-decode               file_hit + answer
    LOSS  negative-weak-doc-single-evidence section + answer

The second line is suspicious. That case's section spec is deliberately
unmatchable:

    SectionSpec(path=..., heading_anchor="\\u0000never-matches", ...)

so its section can never be credited by design, and a "loss" would mean it was
credited before. Likewise "answer" for a case whose requirement key is
"unreachable" should always be false. Neither can be lost.

This re-measures both arms case by case and prints the raw booleans, so a real
regression is separated from a diff that compared the wrong field.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

TOP_K = 8
COLUMNS = ("file_hit", "section_hit", "symbol_hit", "answer_visible")


def run_all(root: str, policy: str | None) -> dict[str, dict[str, Any]]:
    from ace_lite.cli_app.orchestrator_factory import run_plan
    from cases_frozen import ALL_CASES, VERDICT_QUERIES
    from gate import evaluate

    out: dict[str, dict[str, Any]] = {}
    for truth in ALL_CASES:
        query = VERDICT_QUERIES.get(truth.case_id, "")
        if not query:
            continue
        kwargs: dict[str, Any] = {"retrieval_policy": policy} if policy else {}
        index = run_plan(
            root=root,
            repo="dsh-rust",
            skills_dir=str(Path(root) / "skills"),
            top_k_files=TOP_K,
            chunk_disclosure="refs",
            query=query,
            **kwargs,
        )["index"]
        result = evaluate(
            truth=truth,
            candidate_files=index.get("candidate_files", []) or [],
            candidate_chunks=index.get("candidate_chunks", []) or [],
            top_k_files=TOP_K,
        )
        row = result.as_dict()
        docs = index.get("docs") or {}
        row["docs_enabled"] = docs.get("enabled")
        row["docs_pool"] = docs.get("section_count")
        out[truth.case_id] = row
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: verify_negative_regression.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    base = run_all(root, None)
    forced = run_all(root, "doc_intent")

    totals = {
        name: {col: sum(1 for r in rows.values() if r.get(col)) for col in COLUMNS}
        for name, rows in (("default", base), ("doc_intent", forced))
    }

    changes = []
    for case_id in base:
        for col in COLUMNS:
            before = bool(base[case_id].get(col))
            after = bool(forced[case_id].get(col))
            if before != after:
                changes.append(
                    {
                        "case_id": case_id,
                        "column": col,
                        "before": before,
                        "after": after,
                        "docs_enabled_before": base[case_id].get("docs_enabled"),
                        "docs_enabled_after": forced[case_id].get("docs_enabled"),
                    }
                )

    report = {"totals": totals, "changes": changes, "base": base, "forced": forced}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print("totals:")
    for name, cols in totals.items():
        print(f"  {name:11} {cols}")
    print(f"\nper-case changes: {len(changes)}")
    for item in changes:
        arrow = "GAIN" if item["after"] else "LOSS"
        print(
            f"  {arrow} {item['case_id']:34} {item['column']:14} "
            f"{item['before']} -> {item['after']} "
            f"(docs {item['docs_enabled_before']}->{item['docs_enabled_after']})"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
