"""Chinese question set, because the frozen set has none.

Measured fact: the frozen set holds 20 questions and every one of them is
English. Chinese appears only inside section anchors ("3. 依赖方向"), never as a
question. So any defect in the Chinese word tables is invisible to every gate
this project has -- and that is exactly what happened: `what`/`which` were added
to the English doc markers and the Chinese equivalents were not, which meant

    工作区里有什么 crate        -> general      (wrong; the English form routes to docs)
    文档通道如何加载章节        -> doc_intent   (works)

These questions were written against the same four documents the English v2 set
targets, so they exercise the same retrieval paths. They are deliberately kept
separate from `cases_frozen.py` so adding them cannot silently move the frozen
baseline -- this file is its own case set with its own runner.

Each case declares which columns it can judge. A case asserts a *file* whenever it
has one; section and answer columns are only declared where the source document
has a single unambiguous section, because a Chinese paraphrase may legitimately
land on a sibling section.
"""

from __future__ import annotations

from pathlib import Path

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cases_frozen import CaseTruth, SectionSpec
from gate import SymbolSpec  # noqa: F401  (re-exported for symmetry)

DOCS = "docs/directory-conventions.md"

# Chinese questions over the same documents the English set uses. Grouped by the
# question word so the what/which family is covered on purpose rather than by
# accident.
CHINESE_CASES: tuple[CaseTruth, ...] = (
    CaseTruth(
        case_id="zh-what-crates-exist",
        files=(DOCS,),
        sections=(),
        requirements={},
    ),
    CaseTruth(
        case_id="zh-which-dependency-directions",
        files=(DOCS,),
        sections=(),
        requirements={},
    ),
    CaseTruth(
        case_id="zh-which-directory-each-stage",
        files=(DOCS,),
        sections=(),
        requirements={},
    ),
    CaseTruth(
        case_id="zh-how-does-docs-channel-load",
        files=(DOCS,),
        sections=(),
        requirements={},
    ),
    CaseTruth(
        case_id="zh-why-core-cannot-be-named-core",
        files=(DOCS,),
        sections=(),
        requirements={},
    ),
)

CHINESE_VERDICT_QUERIES: dict[str, str] = {
    "zh-what-crates-exist": "工作区里有什么 crate",
    "zh-which-dependency-directions": "哪些依赖方向在 crate 之间被允许",
    "zh-which-directory-each-stage": "每个阶段哪些目录被允许存在",
    "zh-how-does-docs-channel-load": "文档通道如何加载章节",
    "zh-why-core-cannot-be-named-core": "为什么 core crate 不能命名为 core",
}

CHINESE_GROUPS: dict[str, tuple[CaseTruth, ...]] = {"zh": CHINESE_CASES}


def self_check() -> list[str]:
    """Every case needs a query, and every declared file must be a real shape."""
    problems: list[str] = []
    for case in CHINESE_CASES:
        if case.case_id not in CHINESE_VERDICT_QUERIES:
            problems.append(f"{case.case_id}: missing query")
        if not case.files:
            problems.append(f"{case.case_id}: declares no file, cannot be judged")
        for path in case.files:
            if not str(path).endswith((".md", ".rs", ".py")):
                problems.append(f"{case.case_id}: implausible file {path}")
    return problems


if __name__ == "__main__":
    issues = self_check()
    for issue in issues:
        print(f"PROBLEM: {issue}")
    print(f"{len(CHINESE_CASES)} Chinese cases, {len(issues)} problem(s)")
    raise SystemExit(1 if issues else 0)
