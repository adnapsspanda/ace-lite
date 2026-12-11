"""Was WS-D's third experiment ever run? And does the table hypothesis hold?

The M4 exit record says "all three experiments ineffective" and closes the
workstream. Reading `m4_ws_d_experiment.py` shows D3 ("table/body handling --
table rows tokenise poorly") is only a docstring; the code runs D1 (heading
weight) and D2 (heading-path weight) and never D3.

Separately, the ceiling table attributes "stemming ineffective" to M5, but
`m5_morphology_probe.py` iterates `m5_symbol_classify.TARGETS`, which are the
six *code* cases. `doc-crate-inventory` was never fed through it.

So two recorded ceilings rest on experiments that did not cover the case they
are cited for. This measures the missing one directly: is a table-style section
losing recall because its body tokens do not overlap the query's terms at all,
or because the ranker discounts them?
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

TARGET_PATH = "docs/directory-conventions.md"
TARGET_ANCHOR = "2.1"
QUERY = "what crates exist in the workspace"


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: d3_table_hypothesis.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    import ace_lite.index_stage.docs_channel as dc
    from ace_lite.index_stage.terms import extract_terms

    sections, *_ = dc._load_sections(
        root=Path(root), max_files=160, max_section_chars=2600
    )

    # Locate the target section and dump exactly what the ranker sees.
    target: dict[str, Any] | None = None
    for row in sections:
        if str(row.get("path") or "") != TARGET_PATH:
            continue
        heading = str(row.get("heading_path") or "") + " " + str(row.get("heading") or "")
        if TARGET_ANCHOR in heading:
            target = row
            break
    if target is None:
        print("target section not found")
        return 1

    terms = [str(t) for t in extract_terms(query=QUERY, memory_stage={})]
    body_tokens = dict(target.get("body_tokens") or {})
    heading_tokens = dict(target.get("heading_tokens") or {})

    # Which query terms survive tokenisation, and do they appear in the section?
    hits_body = [t for t in terms if t in body_tokens]
    hits_heading = [t for t in terms if t in heading_tokens]

    # The stem question for this specific case: query says "crate", the table
    # says "crates" and "dsh-*". Do they collapse under a trivial plural rule?
    def stem(word: str) -> str:
        w = str(word or "").lower()
        if len(w) > 3 and w.endswith("s"):
            return w[:-1]
        return w

    stemmed_body = {stem(t) for t in body_tokens}
    stems_hit = [t for t in terms if stem(t) in stemmed_body]

    body_text = str(target.get("body") or "")

    report = {
        "query": QUERY,
        "terms": terms,
        "body_token_count": len(body_tokens),
        "heading_token_count": len(heading_tokens),
        "query_terms_in_body": hits_body,
        "query_terms_in_heading": hits_heading,
        "query_terms_hit_after_plural_stem": stems_hit,
        "body_chars": len(body_text),
        "body_looks_like_table": body_text.count("|") >= 6,
        "pipe_count": body_text.count("|"),
        "sample_body_tokens": sorted(body_tokens)[:25],
        "sample_terms_not_in_body": [t for t in terms if t not in body_tokens],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"query terms        : {terms}")
    print(f"body tokens        : {report['body_token_count']}")
    print(f"in body            : {hits_body}")
    print(f"in heading         : {hits_heading}")
    print(f"after plural stem  : {stems_hit}")
    print(f"looks like a table : {report['body_looks_like_table']} (pipes={report['pipe_count']})")
    print(f"missing from body  : {report['sample_terms_not_in_body']}")
    print(f"body token sample  : {report['sample_body_tokens']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
