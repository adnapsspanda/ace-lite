"""PR-1: one query-analysis object, shared by routing and scoring.

Before this module, `resolve_retrieval_policy()` and `QueryFlags.from_query()`
each carried their own copy of the marker tables and their own guards. The two
drifted: a Chinese locator query could be routed `general` by policy while
scoring still read `doc_sync=True`. The analysis layer is the single place that
extracts raw signals; both consumers read the same object.

These tests pin:
  * the analysis object is pure and deterministic
  * the signals it returns match `QueryFlags.from_query`
  * routing and scoring agree on the locator decision for the same query
"""

from __future__ import annotations

import pytest

from ace_lite.index_stage.policy import resolve_retrieval_policy
from ace_lite.index_stage.query_analysis import QuerySignals, analyze_query
from ace_lite.plan_quick_strategies_shared import QueryFlags


def _route(query: str) -> str:
    return str(
        resolve_retrieval_policy(
            query=query,
            retrieval_policy="auto",
            policy_version="v1",
            cochange_enabled=False,
            embedding_enabled=True,
        )["name"]
    )


@pytest.mark.parametrize(
    "query",
    (
        "会话状态机在哪里实现",
        "where is turn state machine implemented",
        "文档通道如何加载章节",
        "what are the rules for lib.rs in a crate",
        "what causes the pytest failure in approval test",
        "refactor the parser",
        "add a new feature for caching",
        "what is the latest status",
    ),
)
def test_analyze_query_returns_a_stable_frozen_object(query: str) -> None:
    first = analyze_query(query)
    second = analyze_query(query)
    assert isinstance(first, QuerySignals)
    assert first == second
    assert first.query == query.strip()
    assert first.lowered == query.strip().lower()


def test_analyze_query_flags_match_query_flags_from_query() -> None:
    for query in (
        "会话状态机在哪里实现",
        "where is turn state machine implemented",
        "文档通道如何加载章节",
        "状态在哪里更新",
    ):
        analysis = analyze_query(query)
        flags = QueryFlags.from_query(query)
        assert analysis.flags == flags, query


def test_locator_query_disables_doc_sync_in_analysis_and_scoring() -> None:
    """The exact drift: policy said general, scoring still boosted docs."""
    analysis = analyze_query("会话状态机在哪里实现")
    assert analysis.where_lookup is True
    assert analysis.flags.doc_sync is False
    assert _route("会话状态机在哪里实现") == "general"

    # The docs question keeps doc_sync on (primary marker 文档).
    docs = analyze_query("文档通道如何加载章节")
    assert docs.where_lookup is False
    assert docs.flags.doc_sync is True
    assert _route("文档通道如何加载章节") == "doc_intent"


def test_analysis_does_not_import_routing_decisions() -> None:
    """Signals only: the analysis layer must not decide a policy name."""
    analysis = analyze_query("where is the SessionManager class defined")
    assert not hasattr(analysis, "profile")
    assert not hasattr(analysis, "selected")
    assert analysis.is_definition_lookup is True


def test_normative_named_file_needs_normative_wording_and_filename() -> None:
    assert analyze_query("what are the rules for lib.rs in a crate").normative_named_file is True
    assert analyze_query("where is the SessionManager class defined").normative_named_file is False
    assert analyze_query("what crates exist in the workspace").normative_named_file is False


def test_bugfix_and_refactor_feature_signals() -> None:
    bug = analyze_query("what causes the pytest failure in approval test")
    assert bug.has_bugfix_markers is True
    refactor = analyze_query("refactor the parser")
    assert refactor.is_refactor_lookup is True
    feat = analyze_query("add a new feature for caching")
    assert feat.is_feature_lookup is True


def test_retrieval_decision_is_single_source_for_route_and_scoring() -> None:
    """PR-2: routing and scoring read one decision object."""
    from ace_lite.index_stage.query_analysis import resolve_retrieval_decision
    from ace_lite.plan_quick import _decision_flags

    decision = resolve_retrieval_decision("会话状态机在哪里实现")
    assert decision.profile == "general"
    assert decision.configured_source == "auto"
    assert decision.signals.where_lookup is True
    assert "locator" in decision.reasons
    flags = _decision_flags(decision)
    assert flags["doc_sync"] is False
    assert flags["code_intent"] is False

    docs = resolve_retrieval_decision("文档通道如何加载章节")
    assert docs.profile == "doc_intent"
    assert _decision_flags(docs)["doc_sync"] is True


def test_configured_policy_wins_over_analysis() -> None:
    from ace_lite.index_stage.query_analysis import resolve_retrieval_decision

    configured = resolve_retrieval_decision(
        "会话状态机在哪里实现", retrieval_policy="doc_intent"
    )
    assert configured.profile == "doc_intent"
    assert configured.configured_source == "configured"
    assert any(reason.startswith("configured:") for reason in configured.reasons)


def test_decision_matches_resolve_retrieval_policy_name() -> None:
    """The two must never disagree again (the defect this layer exists for)."""
    from ace_lite.index_stage.policy import resolve_retrieval_policy
    from ace_lite.index_stage.query_analysis import resolve_retrieval_decision

    for query in (
        "会话状态机在哪里实现",
        "where is turn state machine implemented",
        "文档通道如何加载章节",
        "what are the rules for lib.rs in a crate",
        "fix the login bug",
        "refactor the parser",
        "add a new feature for caching",
        "what crates exist in the workspace",
    ):
        decision = resolve_retrieval_decision(query)
        payload = resolve_retrieval_policy(
            query=query,
            retrieval_policy="auto",
            policy_version="v1",
            cochange_enabled=True,
            embedding_enabled=True,
        )
        assert decision.profile == payload["name"], query
