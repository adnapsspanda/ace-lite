"""Ablation: is the gain from CJK tokenization, or from the concept map?

The previous run changed two things at once (CJK bigrams on the section side AND
injected concept terms on the query side). That is not a single-variable test.

This runs the four combinations so the cause is unambiguous:

  A  baseline                      ascii section tokens, ascii query
  B  cjk sections only             cjk section tokens, ascii query
  C  cjk sections + concept map    cjk section tokens, ascii + mapped query
  D  concept map only              ascii section tokens, ascii + mapped query

If B already moves the target, translation was never the blocker.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from m2_cjk_tokenization import CASES, cjk_terms, with_cjk_tokens  # noqa: E402

MAX_SECTIONS = 8


def query_ascii(query: str) -> list[str]:
    import ace_lite.index_stage.docs_channel as dc
    from ace_lite.index_stage.terms import extract_terms

    terms = [str(t) for t in extract_terms(query=query, memory_stage={})]
    return dc._build_query_tokens(query=query, terms=terms)


def query_with_map(query: str) -> list[str]:
    import ace_lite.index_stage.docs_channel as dc
    from ace_lite.index_stage.terms import extract_terms
    from concept_map import expand_terms

    base = [str(t) for t in extract_terms(query=query, memory_stage={})]
    _expanded, applied = expand_terms(base, extra_per_term=2)
    injected = [t for targets in applied.values() for t in targets]
    return dc._build_query_tokens(query=query, terms=[*base, *injected])


def rank(
    *, sections: list[dict[str, Any]], tokens: list[str], path: str, anchor: str
) -> int:
    import ace_lite.index_stage.docs_channel as dc

    rows = dc._rank_sections(
        sections=sections, query_tokens=tokens, intent_weight=1.0
    )
    for idx, row in enumerate(rows):
        if str(row.get("path") or "") != path:
            continue
        heading = str(row.get("heading_path") or "") + " " + str(row.get("heading") or "")
        if anchor in heading:
            return idx + 1
    return 0


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: m2_ablation.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    import ace_lite.index_stage.docs_channel as dc

    sections, *_ = dc._load_sections(
        root=Path(root), max_files=160, max_section_chars=2600
    )
    sections_cjk = with_cjk_tokens(sections)

    rows = []
    for case_id, path, anchor, query in CASES:
        arms = {
            "A_baseline": rank(
                sections=sections,
                tokens=query_ascii(query),
                path=path,
                anchor=anchor,
            ),
            "B_cjk_sections": rank(
                sections=sections_cjk,
                tokens=query_ascii(query),
                path=path,
                anchor=anchor,
            ),
            "C_both": rank(
                sections=sections_cjk,
                tokens=query_with_map(query),
                path=path,
                anchor=anchor,
            ),
            "D_map_only": rank(
                sections=sections,
                tokens=query_with_map(query),
                path=path,
                anchor=anchor,
            ),
        }
        rows.append({"case_id": case_id, "anchor": anchor, "arms": arms})

    report = {"rows": rows}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    labels = ["A_baseline", "B_cjk_sections", "C_both", "D_map_only"]
    print(f"{'case':32} " + " ".join(f"{l:>16}" for l in labels))
    for row in rows:
        cells = [str(row["arms"][l] or "absent") for l in labels]
        print(f"{row['case_id']:32} " + " ".join(f"{c:>16}" for c in cells))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
