"""Why do two Chinese cases miss after routing is correct?

Current zh state: 3/5. The two misses are different problems and must not be
lumped together:

  1. `zh-which-directory-each-stage` -> routes to `general` because `目录` is a
     code-intent word. Measured: removing `目录` flips the route to `doc_intent`
     and the file STILL misses. So routing is not the blocker -- recall is.

  2. `zh-how-does-docs-channel-load` -> already routes to `doc_intent`, still
     misses. Pure recall.

Both are therefore recall failures on Chinese queries. This probe measures where
the recall breaks, using the real pipeline plus the docs channel's own diagnostics:

  * what query tokens the docs channel actually builds for the Chinese question
  * how many sections the channel ranks, and the target's rank in that pool
  * whether the target file is in candidate_files at all, at what wide rank

That separates "channel never ran" from "channel ran and ranked it poorly" from
"channel ranked it well but the file prior did not carry it into the top-8".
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

DOCS = "docs/directory-conventions.md"
QUERIES = {
    "zh-which-directory-each-stage": "每个阶段哪些目录被允许存在",
    "zh-how-does-docs-channel-load": "文档通道如何加载章节",
    "zh-what-crates-exist": "工作区里有什么 crate",
}


def probe(root: Path, query: str) -> dict[str, object]:
    from ace_lite.cli_app.orchestrator_factory import run_plan
    from ace_lite.index_stage.docs_channel import _build_query_tokens, _load_sections, _rank_sections
    from ace_lite.index_stage.docs_concept_map import expand_query_terms
    from ace_lite.index_stage.terms import extract_terms

    # 1. What the real pipeline delivers.
    index = run_plan(
        root=str(root),
        repo="dsh-rust",
        skills_dir=str(root / "skills"),
        top_k_files=8,
        chunk_disclosure="refs",
        query=query,
    )["index"]
    top8 = [str(r.get("path") or "") for r in index.get("candidate_files", [])]
    docs = index.get("docs") or {}

    wide = run_plan(
        root=str(root),
        repo="dsh-rust",
        skills_dir=str(root / "skills"),
        top_k_files=200,
        chunk_disclosure="refs",
        query=query,
    )["index"]
    wide_files = [str(r.get("path") or "") for r in wide.get("candidate_files", [])]
    wide_rank = wide_files.index(DOCS) + 1 if DOCS in wide_files else 0

    # 2. What the docs channel does with the query, bypassing routing.
    terms = [str(t) for t in extract_terms(query=query, memory_stage={})]
    expanded, applied = expand_query_terms(terms)
    tokens = _build_query_tokens(query=query, terms=expanded)
    sections, *_ = _load_sections(root=root, max_files=160, max_section_chars=2600)
    rows = _rank_sections(sections=sections, query_tokens=tokens, intent_weight=1.0)

    target_rank = 0
    for idx, row in enumerate(rows):
        if str(row.get("path") or "") == DOCS:
            target_rank = idx + 1
            break

    return {
        "query": query,
        "route_docs_enabled": docs.get("enabled"),
        "route_docs_reason": docs.get("reason"),
        "extract_terms": terms,
        "expanded_terms": expanded,
        "expansion_applied": bool(applied),
        "query_tokens": tokens,
        "section_pool": len(sections),
        "target_section_rank_in_channel": target_rank,
        "in_top8": DOCS in top8,
        "wide_rank": wide_rank,
        "top8": top8[:8],
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_zh_recall.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    report: dict[str, object] = {}
    with tempfile.TemporaryDirectory(prefix="zhrec-") as tmp:
        root = prepare(Path(tmp))
        for name, query in QUERIES.items():
            row = probe(root, query)
            report[name] = row
            print(f"== {name}: {query}")
            print(f"   docs_enabled={row['route_docs_enabled']} reason={row['route_docs_reason']}")
            print(f"   extract_terms = {row['extract_terms']}")
            print(f"   expanded      = {row['expanded_terms']}  (applied={row['expansion_applied']})")
            print(f"   query_tokens  = {row['query_tokens']}")
            print(f"   pool={row['section_pool']}  target_section_rank={row['target_section_rank_in_channel']}")
            print(f"   in_top8={row['in_top8']}  wide_rank={row['wide_rank']}")
            print()

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
