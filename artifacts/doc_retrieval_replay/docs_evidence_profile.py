"""Which docs questions actually deserve the channel, judged by their evidence?

Forcing doc_intent gains four hits and loses one:

    GAIN doc-crate-inventory      file
    GAIN doc-dependency-direction file
    GAIN doc-lib-rs-rules         file + section
    LOSS legacy-zstd-decode       file   (a code question; four documents took
                                          ranks 1,3,4 and one more, pushing its
                                          source file to rank 9)

So the channel is not wrong in principle -- the questions it recovers are real
documentation questions. What it does wrong is inject *every* matched document
for every query, which costs a slot that a code question needed.

This measures the per-question evidence profile so a rule can be stated from data
rather than guessed: for each case, how many docs sections match, how high does
the best score go, and does the case actually want documentation.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: docs_evidence_profile.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    import ace_lite.index_stage.docs_channel as dc
    from ace_lite.index_stage.terms import extract_terms
    from cases_frozen import ALL_CASES, VERDICT_QUERIES

    rows = []
    for truth in ALL_CASES:
        query = VERDICT_QUERIES.get(truth.case_id, "")
        if not query:
            continue
        terms = [str(t) for t in extract_terms(query=query, memory_stage={})]
        payload = dc.collect_docs_signals(
            root=root, query=query, terms=terms, enabled=True, intent_weight=1.0
        )
        evidence = [r for r in (payload.get("evidence") or []) if isinstance(r, dict)]
        scores = []
        for row in evidence:
            try:
                scores.append(float(row.get("score") or 0.0))
            except (TypeError, ValueError):
                pass

        # Does the case's own truth involve a document?
        wants_docs = any(
            str(path).startswith("docs/") for path in truth.files
        )

        rows.append(
            {
                "case_id": truth.case_id,
                "group": "docs" if wants_docs else "code/mixed",
                "wants_docs": wants_docs,
                "section_count": int(payload.get("section_count") or 0),
                "top_score": round(max(scores), 2) if scores else 0.0,
                "min_score": round(min(scores), 2) if scores else 0.0,
                "spread": round(max(scores) - min(scores), 2) if scores else 0.0,
                "distinct_docs": len({str(r.get("path") or "") for r in evidence}),
            }
        )

    report = {"rows": rows}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"{'case':34} {'wants':>5} {'n':>2} {'top':>7} {'spread':>7} {'docs':>4}")
    for row in sorted(rows, key=lambda r: -r["top_score"]):
        print(
            f"{row['case_id']:34} {str(row['wants_docs']):>5} {row['section_count']:>2} "
            f"{row['top_score']:>7} {row['spread']:>7} {row['distinct_docs']:>4}"
        )

    wants = [r for r in rows if r["wants_docs"]]
    not_wants = [r for r in rows if not r["wants_docs"]]
    print(f"\nwants docs   : top score min={min(r['top_score'] for r in wants):.1f} "
          f"max={max(r['top_score'] for r in wants):.1f}")
    print(f"wants code   : top score min={min(r['top_score'] for r in not_wants):.1f} "
          f"max={max(r['top_score'] for r in not_wants):.1f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
