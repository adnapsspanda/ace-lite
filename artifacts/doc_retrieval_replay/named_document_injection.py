"""Inject only the document the question names, instead of every match.

Everything tried so far gates the channel on a *score*, and scores do not
separate docs questions from code questions (measured: wants-docs 8.9-29.0 vs
wants-code 11.2-30.9, fully overlapping, with a code case at the very top).

There is one behavioural signal that is not a score: does the question name a
file? Among the four cases the channel can recover:

    doc-lib-rs-rules            names `lib.rs`            -> a specific document
    doc-dependency-direction    names nothing             -> no target document

and the case the channel costs names nothing either. If the channel only injects
a document that the question explicitly named, the cost should disappear while
the named-document question still wins.

This measures that rule against the frozen set.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

TOP_K = 8
COLUMNS = ("file_hit", "section_hit", "symbol_hit", "answer_visible")
FILE_RE = re.compile(
    r"\b([\w-]+\.(?:rs|py|ts|tsx|js|jsx|go|sh|bash|ps1|psm1|md|toml|yaml|yml|json))\b"
)


def named_files(query: str) -> set[str]:
    return {m.lower() for m in FILE_RE.findall(str(query or ""))}


def run_all(root: str, *, mode: str) -> dict[str, dict[str, Any]]:
    from ace_lite.cli_app.orchestrator_factory import run_plan
    from cases_frozen import ALL_CASES, VERDICT_QUERIES
    from gate import evaluate

    out: dict[str, dict[str, Any]] = {}
    for truth in ALL_CASES:
        query = VERDICT_QUERIES.get(truth.case_id, "")
        if not query:
            continue
        wants = named_files(query)
        kwargs: dict[str, Any] = {}
        if mode == "forced":
            kwargs["retrieval_policy"] = "doc_intent"
        elif mode == "named" and wants:
            # Only open the channel when the question points at a document.
            kwargs["retrieval_policy"] = "doc_intent"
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
        row["named_files"] = sorted(wants)
        row["forced"] = bool(kwargs)
        out[truth.case_id] = row
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: named_document_injection.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    arms = {m: run_all(root, mode=m) for m in ("default", "forced", "named")}
    base = arms["default"]

    summary = {}
    for name, rows in arms.items():
        totals = {c: sum(1 for r in rows.values() if r.get(c)) for c in COLUMNS}
        changes = []
        for case_id in base:
            for col in COLUMNS:
                before = bool(base[case_id].get(col))
                after = bool(rows[case_id].get(col))
                if before != after:
                    changes.append(
                        {"case_id": case_id, "column": col, "before": before, "after": after}
                    )
        summary[name] = {"totals": totals, "changes": changes}

    report = {"summary": summary, "arms": arms}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    for name, data in summary.items():
        gains = [c for c in data["changes"] if c["after"]]
        losses = [c for c in data["changes"] if not c["after"]]
        print(f"{name:8} {data['totals']}  gain={len(gains)} loss={len(losses)}")
        for item in losses:
            print(f"     LOSS {item['case_id']:32} {item['column']}")

    print("\nqueries that name a file:")
    for case_id, row in arms["named"].items():
        if row["named_files"]:
            print(f"   {case_id:32} {row['named_files']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
