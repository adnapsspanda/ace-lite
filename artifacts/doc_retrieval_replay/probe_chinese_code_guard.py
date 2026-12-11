"""Is the remaining Chinese `which` miss a table gap, or the code-intent guard?

The guard probe showed two of five Chinese what/which questions still route to
`general` even after the markers were added. The cause is not a missing word:
`目录` ("directory") and `文件` ("file") are in `QUERY_CODE_INTENT_MARKERS`, and
`code_intent` outranks question words by design.

That distinction decides what to do:

  * If the marker is missing  -> add it (a table gap, like last round's fix).
  * If the guard is firing   -> leave it. `lib.rs` firing `code_intent` is the
    same designed behaviour, and there is already a test pinning it.

This measures the contrast pair explicitly: same question, with and without a
word from the code-intent table. If removing only that word flips the route, the
guard -- not the marker -- is what decides.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def route(query: str) -> tuple[str, bool]:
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
    return name, bool(QueryFlags.from_query(query).code_intent)


# Pairs: the left query contains a code-intent word, the right one is the same
# question with that word swapped for a neutral synonym.
PAIRS = [
    (
        "哪些目录在每个阶段被允许存在",
        "哪些限制在每个阶段被允许存在",
        "目录",
    ),
    (
        "哪个文件定义了阶段门",
        "哪个环节定义了阶段门",
        "文件",
    ),
    (
        "工作区里有什么 crate",
        "工作区里有什么 crate",
        "(no code word)",
    ),
]


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_chinese_code_guard.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    rows = []
    for with_code, without_code, word in PAIRS:
        a_name, a_code = route(with_code)
        b_name, b_code = route(without_code)
        rows.append(
            {
                "code_word": word,
                "with_code_word": {"query": with_code, "route": a_name, "code_intent": a_code},
                "without_code_word": {
                    "query": without_code,
                    "route": b_name,
                    "code_intent": b_code,
                },
                "guard_decides": a_code and not b_code and b_name == "doc_intent",
            }
        )
        print(f"code word: {word}")
        print(f"   with    code_intent={a_code!s:5} -> {a_name:12} | {with_code}")
        print(f"   without code_intent={b_code!s:5} -> {b_name:12} | {without_code}")
        print(f"   -> guard decides: {rows[-1]['guard_decides']}\n")

    report = {"pairs": rows}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    n = sum(1 for r in rows if r["guard_decides"])
    print(f"pairs where the code-intent guard (not a missing marker) decides: {n}/{len(rows)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
