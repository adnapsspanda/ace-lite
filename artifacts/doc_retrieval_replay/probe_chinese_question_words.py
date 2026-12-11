"""Is the what/which gap symmetric on the Chinese side?

`strong_doc_markers` gained `"what "` / `"which "` because three English docs
questions failed on exactly that gap. The Chinese entries in the same table list
`如何` / `怎么` / `怎样` (how) and `为什么` / `为何` / `为啥` (why) -- the same two
families -- but nothing corresponding to what/which.

If that is true, it is the identical defect on the other language, and it has
survived every round because **the frozen case set contains no Chinese query at
all** (Chinese appears only inside section anchors like "3. 依赖方向"). A defect
that no metric can see is exactly the kind this project keeps finding.

This calls the real `resolve_retrieval_policy`; it does not imitate routing.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def route(query: str) -> str:
    from ace_lite.index_stage.policy import resolve_retrieval_policy

    return str(
        resolve_retrieval_policy(
            query=query,
            retrieval_policy="auto",
            policy_version="v1",
            cochange_enabled=False,
            embedding_enabled=True,
        ).get("name")
    )


# Grouped so the symmetry is visible: each Chinese family next to its English
# counterpart. A family that routes differently across languages is the defect.
FAMILIES = {
    "how": (
        ("en", "how does the docs channel load sections"),
        ("zh", "文档通道如何加载章节"),
        ("zh", "检索机制怎么工作"),
    ),
    "why": (
        ("en", "why is the core crate named dsh-core"),
        ("zh", "为什么核心 crate 这样命名"),
    ),
    "what": (
        ("en", "what crates exist in the workspace"),
        ("zh", "工作区里有什么 crate"),
        ("zh", "检索流程是什么"),
    ),
    "which": (
        ("en", "which directory is allowed at each stage"),
        ("zh", "哪些目录在每个阶段被允许存在"),
        ("zh", "哪个文件定义了阶段门"),
    ),
}


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_chinese_question_words.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    report: dict[str, object] = {}
    for family, items in FAMILIES.items():
        rows = []
        for lang, query in items:
            name = route(query)
            rows.append({"lang": lang, "query": query, "routed_to": name})
            print(f"{family:6} {lang}  {name:12} | {query}")
        by_lang: dict[str, set[str]] = {}
        for row in rows:
            by_lang.setdefault(row["lang"], set()).add(row["routed_to"])
        consistent = all(len(v) == 1 for v in by_lang.values()) and (
            len({next(iter(v)) for v in by_lang.values()}) == 1
        )
        report[family] = {"rows": rows, "consistent_across_languages": consistent}
        print(f"       -> consistent={consistent}\n")

    gaps = [f for f, v in report.items() if not v["consistent_across_languages"]]
    report["families_with_language_gap"] = gaps
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"families with a language gap: {gaps or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
