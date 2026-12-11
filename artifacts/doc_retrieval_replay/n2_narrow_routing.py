"""N2: can a narrow routing change fix doc-lib-rs-rules without disturbing others?

M3 recorded that forcing `doc_intent` puts this case at file rank 2 with its
section delivered, so the question is purely whether the routing change can be
narrowed enough to avoid the regression that killed the global predicate
(file 15/20 -> 14/20).

The global predicate was rolled back because it flipped many questions at once.
This measures the specific candidate from M3: a question that names a file
(`lib.rs`) *and* asks about rules/conventions. It reports, for every frozen
case, the channel it takes now and the channel it would take under each
candidate predicate, so the blast radius is visible before any code changes.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


# Candidate A: normative wording + a path-like token, and nothing else.
NORMATIVE = ("rules", "rule", "convention", "standard", "规范", "规则", "约定")
PATH_LIKE = re.compile(r"\b[\w./-]+\.(rs|py|ts|go|sh|ps1|md|toml)\b")

# Candidate B: same as A, but requires an explicit "what/when/which" question
# opener, so a bare mention of a file plus a rule word is not enough.
QUESTION_OPENERS = ("what ", "which ", "when ", "how ", "where ")


def channel(query: str) -> tuple[str, bool]:
    from ace_lite.index_stage.policy import resolve_retrieval_policy

    payload = resolve_retrieval_policy(
        query=query,
        retrieval_policy="auto",
        policy_version="v1",
        cochange_enabled=False,
        embedding_enabled=True,
    )
    return str(payload["name"]), bool(payload["docs_enabled"])


def candidate_a(query: str) -> bool:
    lowered = query.lower()
    has_normative = any(token in lowered for token in NORMATIVE)
    return bool(has_normative and PATH_LIKE.search(lowered))


def candidate_b(query: str) -> bool:
    lowered = query.lower().strip()
    if not candidate_a(query):
        return False
    return lowered.startswith(QUESTION_OPENERS)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: n2_narrow_routing.py <output.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    from cases_frozen import ALL_CASES, VERDICT_QUERIES
    from cases_v2 import PARAPHRASE_QUERIES

    rows = []
    for case in ALL_CASES:
        query = VERDICT_QUERIES.get(case.case_id, "")
        if not query:
            continue
        name, docs = channel(query)
        rows.append(
            {
                "set": "v1",
                "case_id": case.case_id,
                "query": query,
                "channel": name,
                "docs_enabled": docs,
                "would_flip_a": candidate_a(query) and not docs,
                "would_flip_b": candidate_b(query) and not docs,
            }
        )
    for case_id, (main_q, para_q) in PARAPHRASE_QUERIES.items():
        for variant, query in (("main", main_q), ("paraphrase", para_q)):
            name, docs = channel(query)
            rows.append(
                {
                    "set": "v2",
                    "case_id": case_id,
                    "variant": variant,
                    "query": query,
                    "channel": name,
                    "docs_enabled": docs,
                    "would_flip_a": candidate_a(query) and not docs,
                    "would_flip_b": candidate_b(query) and not docs,
                }
            )

    flips_a = [r for r in rows if r["would_flip_a"]]
    flips_b = [r for r in rows if r["would_flip_b"]]

    report = {
        "rows": rows,
        "flips_a": [
            {"case_id": r["case_id"], "set": r["set"], "query": r["query"]}
            for r in flips_a
        ],
        "flips_b": [
            {"case_id": r["case_id"], "set": r["set"], "query": r["query"]}
            for r in flips_b
        ],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"total queries: {len(rows)}")
    print(f"\ncandidate A (normative word + path-like token) would flip {len(flips_a)}:")
    for r in flips_a:
        print(f"  [{r['set']}] {r['case_id']:32} {r['query'][:64]}")
    print(f"\ncandidate B (A + question opener) would flip {len(flips_b)}:")
    for r in flips_b:
        print(f"  [{r['set']}] {r['case_id']:32} {r['query'][:64]}")

    target_hits = [
        r
        for r in flips_b
        if r["case_id"] == "doc-lib-rs-rules"
    ]
    print(
        f"\ndoc-lib-rs-rules covered by B: {bool(target_hits)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
