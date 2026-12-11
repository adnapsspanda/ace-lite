"""Exercise the REAL routing predicate to find table gaps.

This probe deliberately does NOT reimplement routing. It calls
`resolve_retrieval_policy` -- the production function -- and reads the `selected`
field it returns. Reimplementing the route is what produced a 15/20 baseline last
round when the real baseline was 16/20; the trap was that the imitation never set
`source`, so code-biased priors did not apply.

What it checks, all on the real predicate:

  A. Question-word coverage. `strong_doc_markers` gained "what "/"which " after
     three docs questions failed on exactly that gap. The obvious follow-up is
     whether the *same* gap exists on the Chinese side, which has "如何"/"怎么"/
     "怎样" (how) and "为什么"/"为何"/"为啥" (why) but no equivalent of
     what/which.

  B. Substring vs word-boundary. `_text_contains_marker` is word-bounded for
     non-space markers, but `is_definition_lookup` and `where_lookup` use raw
     `in lowered`. Those two disagree, so a locator word embedded in a longer
     word ("elsewhere", "nowhere") can fire the locator route.

Output is JSON so the numbers can be quoted without re-deriving them.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def route(query: str) -> dict[str, object]:
    """Call the production router; never imitate it."""
    from ace_lite.index_stage.policy import resolve_retrieval_policy

    result = resolve_retrieval_policy(
        query=query,
        retrieval_policy="auto",
        policy_version="v1",
        cochange_enabled=False,
        embedding_enabled=True,
    )
    return {
        "selected": result.get("name"),
        "source": result.get("source"),
        "docs_weight": result.get("docs_weight"),
        "docs_enabled": result.get("docs_enabled"),
    }


# A. Question words. `how`/`why`/`what`/`which` now route to docs.
#    The Chinese equivalents should behave the same way; if the Chinese side is
#    missing what/which, that is the identical defect on the other language.
QUESTION_WORDS = [
    # English -- expected doc_intent after the 0a554c6 fix
    ("en-how", "how does the docs channel load sections"),
    ("en-why", "why is the core crate named dsh-core"),
    ("en-what", "what crates exist in the workspace"),
    ("en-which", "which directory is allowed at each stage"),
    # English -- question words never added to the table
    ("en-who", "who owns the session store"),
    ("en-when", "when is the cache invalidated"),
    # Chinese -- how/why are present in the table
    ("zh-how", "文档通道如何加载章节"),
    ("zh-how2", "检索机制怎么工作"),
    ("zh-why", "为什么核心 crate 这样命名"),
    # Chinese -- what/which: expected to be MISSING if the gap is symmetric
    ("zh-what", "工作区里有什么 crate"),
    ("zh-what2", "检索流程是什么"),
    ("zh-which", "哪些目录在每个阶段被允许存在"),
    ("zh-which2", "哪个文件定义了阶段门"),
]

# B. Locator words used as raw substrings rather than whole words.
LOOPHOLE_QUERIES = [
    ("clean-locator", "where is the approval registry defined"),
    ("embedded-where-elsewhere", "what happens to data stored elsewhere"),
    ("embedded-where-nowhere", "what rejects a token when nowhere matches"),
    ("embedded-defined-undefined", "what happens on undefined behaviour"),
    ("embedded-class-classification", "how does the classification step work"),
    ("embedded-class-classic", "how does the classic path differ"),
]


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_question_word_table.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    rows = []
    for label, query in QUESTION_WORDS:
        r = route(query)
        rows.append({"label": label, "query": query, **r})
        print(f"{label:26} -> {str(r['selected']):12} src={r['source']:10} | {query}")

    print()
    loophole = []
    for label, query in LOOPHOLE_QUERIES:
        r = route(query)
        loophole.append({"label": label, "query": query, **r})
        print(f"{label:28} -> {str(r['selected']):12} src={r['source']:10} | {query}")

    report = {"question_words": rows, "loophole": loophole}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
