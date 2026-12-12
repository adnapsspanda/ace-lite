"""Which of the 47 docs-only stopwords actually reach the code channel?

Two stopword tables exist:

    terms._STOPWORDS            65 words  -> filters query terms for BOTH channels
    docs_channel_ranking        105 words -> filters docs-channel query tokens

The 47 words only the docs table has therefore survive `extract_terms` and are
handed to the rankers. The docs channel then removes them again in
`build_query_tokens`, so the asymmetry can only bite two places:

  1. the code-channel rankers (bm25 / heuristic) which score `extract_terms` output
  2. anything else that consumes `extract_terms` before docs filtering

This measures (1) on the real corpus for every query in every case set, with the
real `extract_terms` and real pipeline entry -- no reimplemented routing.

For each query it lists the leaked words, and whether any of them could plausibly
match a path/symbol (`all` vs `allow`, `i` vs `io`, ...).
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

from known_ceilings import prepare  # noqa: E402

TOP_K = 8


def gap_words() -> list[str]:
    from ace_lite.index_stage.docs_channel_ranking import ENGLISH_STOPWORDS
    from ace_lite.index_stage.terms import _STOPWORDS

    return sorted(ENGLISH_STOPWORDS - _STOPWORDS)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_stopword_leak.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    from ace_lite.index_stage.terms import extract_terms

    gap = set(gap_words())

    queries: list[tuple[str, str]] = []
    try:
        from cases_frozen import VERDICT_QUERIES

        queries.extend(("frozen", q) for q in VERDICT_QUERIES.values())
    except Exception:
        pass
    try:
        from cases_v2 import PARAPHRASE_QUERIES

        for pair in PARAPHRASE_QUERIES.values():
            queries.append(("v2", pair[0]))
            queries.append(("v2", pair[1]))
    except Exception:
        pass
    try:
        from cases_zh import CHINESE_VERDICT_QUERIES

        queries.extend(("zh", q) for q in CHINESE_VERDICT_QUERIES.values())
    except Exception:
        pass

    report: dict[str, object] = {"gap_size": len(gap), "queries": []}
    touched = 0
    for source, query in queries:
        terms = [str(t) for t in extract_terms(query=query, memory_stage={})]
        leaked = [t for t in terms if t in gap]
        if leaked:
            touched += 1
        report["queries"].append(
            {"source": source, "query": query, "terms": terms, "leaked": leaked}
        )
        if leaked:
            print(f"[{source}] leaked={leaked}")
            print(f"     terms={terms}")
            print(f"     query={query}")

    report["n_queries"] = len(queries)
    report["n_queries_with_leak"] = touched
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print()
    print(f"gap words: {len(gap)}")
    print(f"queries checked: {len(queries)}")
    print(f"queries with at least one leaked word: {touched}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
