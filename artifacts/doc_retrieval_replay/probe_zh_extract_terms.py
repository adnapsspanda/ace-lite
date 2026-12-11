"""Can `extract_terms` extract anything at all from a Chinese question?

The recall probe turned up something bigger than the routing asymmetry:

    每个阶段哪些目录被允许存在          -> extract_terms = []      (nothing!)
    文档通道如何加载章节                -> extract_terms = ['docs_channel', 'docs_channel.py',
                                           'docs/', 'workflow', 'mechanism', 'overview']
    工作区里有什么 crate                -> extract_terms = ['worktree_prior', 'vcs_worktree.py',
                                           'index_cache', 'crate']

The second and third only work because a *compound phrase table* happens to match
them ("文档通道" -> docs_channel, "工作区" -> worktree_prior). The first matches no
compound phrase, and `extract_terms` yields **an empty list**, which means the code
channel and the docs channel both have nothing to score with.

That is the Chinese analogue of the stopword defect, on the input side: the ASCII
token regex `[a-z0-9_]+` finds nothing in Chinese text, exactly as documented in
the M3 Chinese-tokenisation fix -- but that fix was applied to *section* tokens
(heading/body), not to *query terms*.

This probe measures how widespread it is: for a range of Chinese questions, does
`extract_terms` return anything, and does it return the words that actually carry
the question's meaning?
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_zh_extract_terms.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    from ace_lite.index_stage.terms import extract_terms, _STOPWORDS

    QUESTIONS = [
        ("gated-dir", "每个阶段哪些目录被允许存在"),
        ("gated-deps", "哪些依赖方向在 crate 之间被允许"),
        ("how-load", "文档通道如何加载章节"),
        ("what-crates", "工作区里有什么 crate"),
        ("why-naming", "为什么 core crate 不能命名为 core"),
        ("plain-what", "检索里有什么规则"),
        ("plain-how", "缓存如何失效"),
        ("plain-where", "会话存储在哪里实现"),
        ("mixed", "这个 crate 的依赖方向规则是什么"),
        ("short", "规则"),
    ]

    rows = []
    for label, query in QUESTIONS:
        terms = [str(t) for t in extract_terms(query=query, memory_stage={})]
        has_cjk = bool(re.search(r"[\u4e00-\u9fff]", query))
        cjk_terms = [t for t in terms if re.search(r"[\u4e00-\u9fff]", t)]
        rows.append(
            {
                "label": label,
                "query": query,
                "has_cjk": has_cjk,
                "n_terms": len(terms),
                "terms": terms,
                "cjk_terms": cjk_terms,
                "empty": len(terms) == 0,
            }
        )
        flag = "  <<< EMPTY" if not terms else ""
        print(f"{label:12} n={len(terms):2} cjk_terms={len(cjk_terms):2} | {query}{flag}")
        print(f"{'':12} -> {terms}")

    empty = [r["label"] for r in rows if r["empty"]]
    no_cjk_kept = [
        r["label"]
        for r in rows
        if r["has_cjk"] and not r["empty"] and not r["cjk_terms"]
    ]

    report = {
        "rows": rows,
        "empty_result_queries": empty,
        "queries_keeping_no_chinese_term": no_cjk_kept,
        "note": (
            "A Chinese question that yields no Chinese term is matched only through "
            "the English compound-phrase table; anything it does not cover returns "
            "an empty term list."
        ),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print()
    print(f"queries returning an EMPTY term list: {empty or 'none'}")
    print(f"queries keeping no Chinese term     : {no_cjk_kept or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
