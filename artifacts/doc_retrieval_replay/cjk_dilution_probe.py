"""Why do Chinese bigrams make things worse? Is it really dilution?

Independently reproduced: adding CJK query tokens after the ASCII terms takes the
Chinese set from 3/5 to 1/5, exactly as the manager reported. Losing
`zh-what-crates-exist` and `zh-why-core-cannot-be-named-core` -- two questions
that were *working* -- is the interesting part, because both already had good
English terms:

    工作区里有什么 crate   -> ['worktree_prior', 'vcs_worktree.py', 'index_cache', 'crate']
    为什么 core crate 不能命名为 core -> (ASCII terms present)

If adding bigrams breaks those, the bigrams must be outranking better terms rather
than merely co-existing with them. This measures the score contribution directly
instead of inferring it: for each Chinese case, which terms actually matched, and
what did the target section score.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

TARGET = "docs/directory-conventions.md"
CASES = (
    ("zh-what-crates-exist", "工作区里有什么 crate"),
    ("zh-why-core-cannot-be-named-core", "为什么 core crate 不能命名为核心 core"),
    ("zh-which-directory-each-stage", "每个阶段哪些目录被允许存在"),
)


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: cjk_dilution_probe.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    import ace_lite.index_stage.docs_channel as dc
    from ace_lite.index_stage.terms import extract_terms
    from ace_lite.index_stage.docs_concept_map import expand_query_terms

    rows: list[dict[str, Any]] = []
    for case_id, query in CASES:
        terms = [str(t) for t in extract_terms(query=query, memory_stage={})]
        expanded, _ = expand_query_terms(terms)
        tokens = dc._build_query_tokens(query=query, terms=expanded)

        sections, *_ = dc._load_sections(
            root=Path(root), max_files=160, max_section_chars=2600
        )
        ranked = dc._rank_sections(
            sections=sections, query_tokens=tokens, intent_weight=1.0
        )
        target_rank = 0
        target_matched: Any = None
        target_score = None
        for idx, row in enumerate(ranked):
            if str(row.get("path") or "") != TARGET:
                continue
            target_rank = idx + 1
            target_matched = row.get("matched_terms")
            target_score = round(float(row.get("score") or 0.0), 3)
            break

        # How many distinct sections contain the first bigram? A rough IDF proxy.
        cjk_terms = [t for t in tokens if not t.isascii() and len(t) == 2]
        doc_freq = {}
        for term in cjk_terms[:3]:
            doc_freq[term] = sum(
                1 for sec in sections if term in (sec.get("body_tokens") or {})
            )

        rows.append(
            {
                "case_id": case_id,
                "query": query,
                "ascii_terms": [t for t in terms if t.isascii()],
                "cjk_terms": cjk_terms,
                "target_rank": target_rank,
                "target_score": target_score,
                "target_matched": target_matched,
                "bigram_doc_freq": doc_freq,
                "section_pool": len(sections),
            }
        )

    report = {"rows": rows}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    for row in rows:
        print(f"=== {row['case_id']}  pool={row['section_pool']}")
        print(f"    ascii terms : {row['ascii_terms']}")
        print(f"    cjk bigrams : {row['cjk_terms']}")
        print(f"    target rank : {row['target_rank']}  score={row['target_score']}")
        print(f"    matched     : {row['target_matched']}")
        print(f"    bigram df   : {row['bigram_doc_freq']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
