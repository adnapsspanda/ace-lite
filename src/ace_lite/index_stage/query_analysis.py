"""Single source of query intent signals.

Why this module exists: `resolve_retrieval_policy()` (routing) and
`QueryFlags.from_query()` (scoring) each carried their own copy of the marker
tables and their own guards. When one side gained a guard the other did not, the
route said `general` while scoring still read `doc_sync=True` and boosted docs
above the code answer (measured on "会话状态机在哪里实现"). Three commits were
spent re-syncing the two sides; this module exists so there is only one place
to change.

`analyze_query()` returns the **raw signals** (what the query contains). Deciding
what a signal means for routing or scoring is the decision layer's job, not
theirs — but both consumers now read those signals from the same object.

Public surface:
    QuerySignals          frozen dataclass of raw signals
    analyze_query(q)      pure, no config, no I/O
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from ace_lite.plan_quick_strategies_shared import (
    QueryFlags,
)

# Requirement ID pattern (EXPL-01, REQ-01, ...). Kept here so both consumers
# share one definition.
REQ_ID_PATTERN = re.compile(r"\b([A-Z]{2,})-(\d+)\b", re.IGNORECASE)

# A normative question naming a concrete file ("what are the rules for
# lib.rs ...") asks what the project says about that file. The filename trips
# code_intent, which would veto the doc channel; the exception is kept narrow
# (normative wording + explicit filename) so locator questions stay on the code
# path.
NORMATIVE_NAMED_FILE_RE = re.compile(
    r"\b(?:rules?|guidelines?|conventions?|requirements?|constraints?)\b"
    r"[^?.!]{0,80}?"
    r"\b[\w.-]+\.(?:rs|py|ts|tsx|js|jsx|go|java|rb|php|md|toml|yaml|yml|json|sh|ps1|psm1|psd1)\b",
    re.IGNORECASE,
)

# Signal marker tables. These are the *same* tuples the strategy module uses;
# they live here so a change lands once.
DEFINITION_LOOKUP_LOCATOR_WORDS: tuple[str, ...] = ("where", "defined", "implemented", "located")
DEFINITION_LOOKUP_ENTITY_WORDS: tuple[str, ...] = (
    "class",
    "function",
    "method",
    "symbol",
    "interface",
    "exception",
    "module",
    "variable",
    "constant",
)
DEFINITION_LOOKUP_ZH_LOCATOR: tuple[str, ...] = (
    "在哪",
    "在哪里",
    "位置",
    "位于",
    "哪个文件",
    "哪一个文件",
    "源码",
    "源代码",
    "定义",
    "实现",
)
DEFINITION_LOOKUP_ZH_ENTITY: tuple[str, ...] = (
    "类",
    "函数",
    "方法",
    "接口",
    "异常",
    "符号",
    "模块",
    "变量",
    "常量",
)
BUGFIX_MARKERS: tuple[str, ...] = (
    "test",
    "pytest",
    "junit",
    "assert",
    "failure",
    "failing",
    "error",
    "stacktrace",
    "traceback",
    "fix",
    "bug",
    "报错",
    "错误",
    "异常",
    "失败",
    "崩溃",
    "修复",
    "排查",
    "超时",
)
STRONG_DOC_MARKERS: tuple[str, ...] = (
    "how ",
    "why ",
    "what ",
    "which ",
    "architecture",
    "design",
    "mechanism",
    "workflow",
    "principle",
    "overview",
    "explain",
    "架构",
    "设计",
    "机制",
    "流程",
    "原理",
    "概览",
    "解释",
    "为什么",
    "为何",
    "为啥",
    "如何",
    "怎么",
    "怎样",
    "什么",
    "哪些",
    "哪个",
    "哪一个",
    "docs",
    "doc ",
    "markdown",
    "readme",
    "planning",
    "progress",
    "report",
    "roadmap",
    "runbook",
    "requirements",
    "milestone",
    "explainability",
    "contract",
    "文档",
    "说明",
    "进展",
    "报告",
    "路线图",
    "需求",
    "里程碑",
    "可解释性",
    "合同",
    "契约",
)
REFACTOR_MARKERS: tuple[str, ...] = (
    "refactor",
    "rename",
    "cleanup",
    "restructure",
    "重构",
    "改名",
    "重命名",
    "清理",
    "整理",
    "重组",
)
FEATURE_MARKERS: tuple[str, ...] = (
    "add",
    "implement",
    "feature",
    "build",
    "create",
    "新增",
    "增加",
    "添加",
    "实现",
    "功能",
    "构建",
    "创建",
)

CHINESE_LOCATOR_WORDS: tuple[str, ...] = ("在哪", "哪里", "哪儿", "何处", "何地")


@dataclass(frozen=True)
class QuerySignals:
    """Raw intent signals extracted from one query.

    Consumers decide what a signal means; nothing here is a routing decision.
    """

    query: str
    lowered: str
    flags: QueryFlags
    inferred_intent: str
    is_definition_lookup: bool
    has_bugfix_markers: bool
    strong_doc_markers: bool
    where_lookup: bool
    has_req_id: bool
    normative_named_file: bool
    is_refactor_lookup: bool
    is_feature_lookup: bool


def normalize_query(query: str) -> str:
    return str(query or "").strip()


def _contains_marker(lowered: str, markers: tuple[str, ...]) -> bool:
    return any(_marker_in_text(lowered, marker) for marker in markers)


def _marker_in_text(lowered: str, marker: str) -> bool:
    normalized_marker = str(marker or "").strip().lower()
    if not normalized_marker:
        return False
    if any("\u4e00" <= char <= "\u9fff" for char in normalized_marker):
        return normalized_marker in lowered
    if any(char.isspace() for char in normalized_marker):
        return normalized_marker in lowered
    return bool(
        re.search(
            rf"(?<![a-z0-9_]){re.escape(normalized_marker)}(?![a-z0-9_])",
            lowered,
        )
    )


def analyze_query(query: str) -> QuerySignals:
    """Extract raw intent signals. Pure and deterministic."""

    from ace_lite.pipeline.stages.skills import infer_intent

    raw = normalize_query(query)
    lowered = raw.lower()
    flags = QueryFlags.from_query(raw)

    is_definition_lookup = (
        any(token in lowered for token in DEFINITION_LOOKUP_LOCATOR_WORDS)
        and any(token in lowered for token in DEFINITION_LOOKUP_ENTITY_WORDS)
    ) or (
        any(token in lowered for token in DEFINITION_LOOKUP_ZH_LOCATOR)
        and any(token in lowered for token in DEFINITION_LOOKUP_ZH_ENTITY)
    )
    has_bugfix_markers = _contains_marker(lowered, BUGFIX_MARKERS)
    strong_doc_markers = _contains_marker(lowered, STRONG_DOC_MARKERS)
    where_lookup = lowered.strip().startswith("where ") or any(
        token in lowered for token in CHINESE_LOCATOR_WORDS
    )
    has_req_id = bool(flags.has_req_id)
    normative_named_file = bool(
        NORMATIVE_NAMED_FILE_RE.search(lowered)
        and not is_definition_lookup
        and not where_lookup
        and not has_bugfix_markers
    )
    is_refactor_lookup = any(token in lowered for token in REFACTOR_MARKERS)
    is_feature_lookup = any(token in lowered for token in FEATURE_MARKERS)
    return QuerySignals(
        query=raw,
        lowered=lowered,
        flags=flags,
        inferred_intent=infer_intent(raw),
        is_definition_lookup=is_definition_lookup,
        has_bugfix_markers=has_bugfix_markers,
        strong_doc_markers=strong_doc_markers,
        where_lookup=where_lookup,
        has_req_id=has_req_id,
        normative_named_file=normative_named_file,
        is_refactor_lookup=is_refactor_lookup,
        is_feature_lookup=is_feature_lookup,
    )


# Profile names the routing decision may choose. Kept as a tuple so the
# decision layer never has to import the profiles table from policy.py.
PROFILE_NAMES: tuple[str, ...] = (
    "bugfix_test",
    "doc_intent",
    "feature",
    "refactor",
    "general",
)

_REFACTOR_WORDS: tuple[str, ...] = (
    "refactor",
    "rename",
    "cleanup",
    "restructure",
    "重构",
    "改名",
    "重命名",
    "清理",
    "整理",
    "重组",
)
_FEATURE_WORDS: tuple[str, ...] = (
    "add",
    "implement",
    "feature",
    "build",
    "create",
    "新增",
    "增加",
    "添加",
    "实现",
    "功能",
    "构建",
    "创建",
)


@dataclass(frozen=True)
class RetrievalDecision:
    """The single routing decision for one query.

    Scoring, doc-seat reservation and rebalancing consume this object instead
    of re-deriving flags from the raw query. `intent_drift` is the defect this
    type exists to prevent: a route that says `general` while scoring still
    reads `doc_sync=True`.
    """

    profile: str
    configured_source: str
    normative_named_file: bool
    signals: QuerySignals
    reasons: tuple[str, ...]


def decide_profile_name(
    signals: QuerySignals,
    *,
    configured: str,
    profile_names: tuple[str, ...] = PROFILE_NAMES,
) -> tuple[str, bool]:
    """Choose a profile name and the normative-named-file flag from signals.

    This is the only place the profile name is decided. The order of the
    branches is load-bearing: doc_intent first, then definition/where lookup
    -> general, then bugfix, refactor, feature, general. It mirrors the
    original `resolve_retrieval_policy()` chain exactly.
    """

    if configured in profile_names:
        return configured, False

    lowered = signals.lowered
    query_flags = signals.flags
    is_definition_lookup = signals.is_definition_lookup
    has_bugfix_markers = signals.has_bugfix_markers
    strong_doc_markers = signals.strong_doc_markers
    where_lookup = signals.where_lookup
    has_req_id = signals.has_req_id
    normative_named_file = signals.normative_named_file

    if (
        (
            (
                strong_doc_markers
                or (query_flags.doc_sync and not where_lookup)
                or has_req_id
            )
            and not query_flags.code_intent
        )
        or normative_named_file
    ) and not is_definition_lookup and not has_bugfix_markers:
        selected = "doc_intent"
    elif (is_definition_lookup or where_lookup) and not has_bugfix_markers:
        selected = "general"
    elif has_bugfix_markers or (
        signals.inferred_intent == "troubleshoot" and not is_definition_lookup
    ):
        selected = "bugfix_test"
    elif any(token in lowered for token in _REFACTOR_WORDS):
        selected = "refactor"
    elif any(token in lowered for token in _FEATURE_WORDS):
        selected = "feature"
    else:
        selected = "general"
    return selected, bool(normative_named_file)


def resolve_retrieval_decision(
    query: str,
    *,
    retrieval_policy: str = "auto",
) -> RetrievalDecision:
    """Analyze the query and decide the routing profile once."""

    signals = analyze_query(query)
    configured = str(retrieval_policy or "auto").strip().lower()
    profile, normative_named_file = decide_profile_name(
        signals, configured=configured
    )
    configured_source = "configured" if configured in PROFILE_NAMES else "auto"
    reasons: list[str] = []
    if configured in PROFILE_NAMES:
        reasons.append(f"configured:{configured}")
    else:
        reasons.append(f"decided:{profile}")
    if normative_named_file:
        reasons.append("normative_named_file")
    if signals.where_lookup:
        reasons.append("locator")
    if signals.has_bugfix_markers:
        reasons.append("bugfix_markers")
    return RetrievalDecision(
        profile=profile,
        configured_source=configured_source,
        normative_named_file=normative_named_file,
        signals=signals,
        reasons=tuple(reasons),
    )


__all__ = [
    "CHINESE_LOCATOR_WORDS",
    "NORMATIVE_NAMED_FILE_RE",
    "PROFILE_NAMES",
    "REQ_ID_PATTERN",
    "QuerySignals",
    "RetrievalDecision",
    "analyze_query",
    "decide_profile_name",
    "normalize_query",
    "resolve_retrieval_decision",
]
