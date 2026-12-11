"""Is the code-intent table really symmetric across the two languages?

The Chinese `zh-which-directory-each-stage` case ("每个阶段哪些目录被允许存在")
routes to `general` while its careful English equivalent routes to `doc_intent`:

    which directory is allowed to exist at each stage of the migration  -> doc_intent
    每个阶段哪些目录被允许存在                                          -> general

The stated reason was that `目录` is in `QUERY_CODE_INTENT_MARKERS` and `code_intent`
outranks question words. That is true, but it raises the real question: **is the
table itself symmetric?**

A 29-vs-10 marker count is not by itself a defect -- the English list is mostly
file extensions (`".py"`, `".rs"`) which have no Chinese analogue. The defect, if
any, is that the Chinese list contains *generic nouns* (`目录` directory, `文件`
file) that the English list deliberately does NOT contain (`directory`, `file` are
absent). So the same question gets different treatment depending on language.

This probe measures that asymmetry directly:

  A. For each Chinese marker, is there an English marker that means the same?
     Report the ones with no English counterpart, since those are the asymmetric
     entries.
  B. For each such entry, does swapping it for its literal English translation
     flip the route? That is the cleanest demonstration that language alone
     changes the outcome.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def flags(query: str) -> tuple[str, bool, bool]:
    from ace_lite.index_stage.policy import resolve_retrieval_policy
    from ace_lite.plan_quick_strategies_shared import QueryFlags

    name = str(
        resolve_retrieval_policy(
            query=query,
            retrieval_policy="auto",
            policy_version="v1",
            cochange_enabled=False,
            embedding_enabled=True,
        ).get("name")
    )
    f = QueryFlags.from_query(query)
    return name, bool(f.code_intent), bool(f.doc_sync)


# Chinese marker -> its literal English translation. If the paired English phrase
# routes differently, the asymmetry is in the table, not in the question.
ZH_TO_EN = {
    "代码": "code",
    "源码": "source",
    "文件": "file",
    "函数": "function",
    "方法": "method",
    "类": "class",
    "模块": "module",
    "路径": "path",
    "目录": "directory",
    "接口": "interface",
}

# Same question in both languages. The Chinese uses a generic noun that sits in
# QUERY_CODE_INTENT_MARKERS; the English uses that noun's translation, which does
# not. Only the noun differs.
PAIRS = [
    (
        "目录",
        "每个阶段哪些目录被允许存在",
        "which directory is allowed to exist at each stage",
    ),
    (
        "文件",
        "哪个文件定义了阶段门",
        "which file defines the stage gate",
    ),
    (
        "路径",
        "哪些路径在每个阶段被允许",
        "which path is allowed at each stage",
    ),
    (
        "模块",
        "哪些模块负责加载文档",
        "which module loads the documentation",
    ),
]


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_code_intent_asymmetry.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    from ace_lite.plan_quick_strategies_shared import QUERY_CODE_INTENT_MARKERS

    # A. Which Chinese markers have no English counterpart in the table?
    asymmetric = []
    for zh, en in ZH_TO_EN.items():
        zh_in = zh in QUERY_CODE_INTENT_MARKERS
        en_in = en in QUERY_CODE_INTENT_MARKERS
        if zh_in and not en_in:
            asymmetric.append({"zh": zh, "en": en})
            print(f"asymmetric: {zh} in table, but '{en}' is NOT")
        elif zh_in and en_in:
            print(f"symmetric : {zh} / {en} both in table")

    # B. Does language alone flip the route?
    print()
    flips = []
    for marker, zh_query, en_query in PAIRS:
        zh_route, zh_code, _ = flags(zh_query)
        en_route, en_code, _ = flags(en_query)
        flipped = zh_route != en_route
        flips.append(
            {
                "marker": marker,
                "zh": {"query": zh_query, "route": zh_route, "code_intent": zh_code},
                "en": {"query": en_query, "route": en_route, "code_intent": en_code},
                "route_differs": flipped,
            }
        )
        flag = "<<< language flips the route" if flipped else ""
        print(f"{marker}: zh={zh_route:12}(code={zh_code!s:5}) en={en_route:12}(code={en_code!s:5}) {flag}")

    report = {
        "asymmetric_markers": asymmetric,
        "pairs": flips,
        "n_asymmetric": len(asymmetric),
        "n_pairs_where_language_flips_route": sum(1 for f in flips if f["route_differs"]),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print()
    print(f"asymmetric markers: {len(asymmetric)}")
    print(f"pairs where language alone flips the route: {report['n_pairs_where_language_flips_route']}/{len(flips)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
