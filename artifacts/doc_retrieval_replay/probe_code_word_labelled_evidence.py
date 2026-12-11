"""Is a generic noun like `目录`/`directory` actually evidence of code intent?

The asymmetry is measured: `每个阶段哪些目录被允许存在` routes to `general` while
`which directory is allowed to exist at each stage` routes to `doc_intent`, purely
because `目录` is in `QUERY_CODE_INTENT_MARKERS` and `directory` is not.

Two opposite repairs are possible, so the right one has to be earned:

  Repair A: drop the generic nouns from the Chinese table  (match English)
  Repair B: add the English nouns to the table             (match Chinese)

Repair B is testable and dangerous: if the English words went into the table,
`which directory is allowed to exist at each stage of the migration` would become
`general` and `doc-stage-gate` would break. So Repair B is wrong unless the words
are genuinely code-only.

Repair A is testable too: dropping a Chinese marker is safe only if no question
relies on it to stay out of `doc_intent`.

This probe supplies the evidence for the decision:

  A. Does any frozen (English) question -- the only labelled data there is --
     contain the English translation of each Chinese marker, and what group is it
     in? A docs question containing the word is evidence the word does not
     signal code intent.
  B. Conversely, is there any labelled code case that depends on the word to be
     routed away from docs? If not, the word is not carrying its weight.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

# Chinese marker -> English word(s) a question would use for the same concept.
WORD_PAIRS = {
    "目录": ("directory", "directories", "folder"),
    "文件": ("file", "files"),
    "路径": ("path", "paths"),
    "模块": ("module", "modules"),
    "函数": ("function", "functions"),
    "方法": ("method", "methods"),
    "接口": ("interface", "interfaces"),
    "类": ("class", "classes"),
    "代码": ("code",),
    "源码": ("source",),
}


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_code_word_labelled_evidence.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    from ace_lite.plan_quick_strategies_shared import QUERY_CODE_INTENT_MARKERS
    from cases_frozen import ALL_CASES, GROUPS, VERDICT_QUERIES

    def group_of(truth) -> str:
        return next((n for n, cs in GROUPS.items() if truth in cs), "unknown")

    labelled = [
        {
            "case_id": t.case_id,
            "group": group_of(t),
            "query": VERDICT_QUERIES[t.case_id],
        }
        for t in ALL_CASES
    ]

    report: dict[str, object] = {"labelled_cases": labelled, "words": {}}
    print(f"{'zh':6} {'en word':14} {'docs cases with it':24} {'code cases with it':20}")
    print("-" * 74)

    for zh, ens in WORD_PAIRS.items():
        pattern = r"\b(" + "|".join(ens) + r")\b"
        containing = [c for c in labelled if re.search(pattern, c["query"], re.I)]
        docs_hits = [c["case_id"] for c in containing if c["group"].startswith("doc")]
        code_hits = [c["case_id"] for c in containing if not c["group"].startswith("doc")]
        report["words"][zh] = {
            "in_zh_code_table": zh in QUERY_CODE_INTENT_MARKERS,
            "english_forms": ens,
            "docs_cases_containing_it": docs_hits,
            "other_cases_containing_it": code_hits,
            "appears_in_labelled_docs_question": bool(docs_hits),
        }
        print(
            f"{zh:6} {','.join(ens)[:13]:14} "
            f"{(','.join(docs_hits) or '-')[:23]:24} "
            f"{(','.join(code_hits) or '-')[:19]:20}"
        )

    # The decision signal: words that appear in a *docs* question cannot be
    # treating that question as code intent without breaking it.
    blockers = [
        zh
        for zh, row in report["words"].items()
        if row["appears_in_labelled_docs_question"] and row["in_zh_code_table"]
    ]
    report["markers_that_block_a_labelled_docs_question"] = blockers
    report["note"] = (
        "A word appearing in a labelled docs question is evidence it does not "
        "signal code intent. The English table omits these words; the Chinese one "
        "contains them, which is the measured asymmetry."
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print()
    print(f"zh markers that would block a labelled docs question: {blockers or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
