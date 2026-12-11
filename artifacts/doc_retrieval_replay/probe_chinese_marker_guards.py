"""Verify the Chinese what/which markers work AND do not break the guards.

Adding `什么` / `哪些` / `哪个` to `strong_doc_markers` is safe only if the
existing guards still win where they should. `strong_doc_markers` sits behind
`not is_definition_lookup` and `not has_bugfix_markers`, so a Chinese locator or
bug question must still avoid `doc_intent`.

Two things are checked, both against the real `resolve_retrieval_policy`:

  A. The markers fire: Chinese what/which questions reach `doc_intent`.
  B. The guards hold: Chinese definition-lookup, bugfix, and code-intent
     questions keep their old route despite now containing a question word.

The second half is the part that matters -- `什么` is a substring of `为什么`,
so a careless addition could flip why-questions or swallow locator questions.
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


# A. Should now be doc_intent (they were `general` before the markers).
SHOULD_BE_DOCS = [
    ("zh-what-exist", "工作区里有什么 crate"),
    ("zh-what-is", "检索流程是什么"),
    ("zh-which-dirs", "哪些目录在每个阶段被允许存在"),
    ("zh-which-file", "哪个文件定义了阶段门"),
    ("zh-which-one", "哪一个阶段负责校验布局"),
]

# B. Guards must still win. These must NOT become doc_intent.
SHOULD_NOT_BE_DOCS = [
    # definition lookup: locator + type word
    ("zh-def-where-class", "哪个类在哪里定义了会话存储"),
    ("zh-def-where-func", "哪些函数在哪儿实现了审批校验"),
    # bugfix markers
    ("zh-bugfix", "哪个环节报错了导致请求失败"),
    ("zh-bugfix2", "哪些地方会崩溃需要修复"),
    # code intent (explicit code artifact)
    ("zh-code-file", "哪些 src/ 目录下的函数处理重试"),
]


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_chinese_marker_guards.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    fires = []
    for label, query in SHOULD_BE_DOCS:
        name = route(query)
        ok = name == "doc_intent"
        fires.append({"label": label, "query": query, "routed_to": name, "ok": ok})
        print(f"{'OK ' if ok else 'FAIL'} {label:22} -> {name:12} | {query}")

    print()
    guards = []
    for label, query in SHOULD_NOT_BE_DOCS:
        name = route(query)
        ok = name != "doc_intent"
        guards.append({"label": label, "query": query, "routed_to": name, "ok": ok})
        print(f"{'OK ' if ok else 'FAIL'} {label:22} -> {name:12} | {query}")

    report = {
        "markers_fire": fires,
        "guards_hold": guards,
        "all_markers_fire": all(r["ok"] for r in fires),
        "all_guards_hold": all(r["ok"] for r in guards),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print()
    print(f"markers fire: {report['all_markers_fire']}")
    print(f"guards hold : {report['all_guards_hold']}")
    return 0 if (report["all_markers_fire"] and report["all_guards_hold"]) else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
