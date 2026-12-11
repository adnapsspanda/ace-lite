from __future__ import annotations

import inspect

import pytest

from ace_lite.cli_app import orchestrator_factory_retrieval_payloads
from ace_lite.cli_app.orchestrator_factory import create_orchestrator
from ace_lite.cli_app.orchestrator_factory_retrieval_payloads import (
    _GROUP_ONLY_RETRIEVAL_FIELDS,
)
from ace_lite.cli_app.orchestrator_factory_support import (
    build_chunking_payload,
    build_retrieval_payload,
)
from ace_lite.orchestrator_config import RetrievalConfig

_POLICY_VERSIONS = ("v1", "v2")
_FLAG_VALUES = (None, False, True)


def test_orchestrator_factory_support_reexports_retrieval_payload_builders() -> None:
    assert (
        build_retrieval_payload
        is orchestrator_factory_retrieval_payloads.build_retrieval_payload
    )
    assert (
        build_chunking_payload
        is orchestrator_factory_retrieval_payloads.build_chunking_payload
    )


def test_group_only_retrieval_defaults_match_config_defaults() -> None:
    """Every group-only default must equal the ``RetrievalConfig`` default.

    A stale default here would silently rewrite the value the model would have
    used, which is the same class of bug this table exists to prevent.
    """
    mismatches = {
        field: (default, RetrievalConfig.model_fields[field].default)
        for field, default in _GROUP_ONLY_RETRIEVAL_FIELDS
        if RetrievalConfig.model_fields[field].default != default
    }
    assert mismatches == {}


def test_retrieval_payload_projects_every_config_field() -> None:
    """Guard against newly added ``RetrievalConfig`` fields being dropped.

    ``build_retrieval_payload`` used to declare only the flat CLI keywords, so
    any field that a caller had to pass through ``retrieval_config={...}`` was
    discarded before it reached the typed config.
    """
    flat_fields = set(inspect.signature(build_retrieval_payload).parameters) - {
        "retrieval_group",
        "adaptive_router_group",
    }
    group_only_fields = {field for field, _ in _GROUP_ONLY_RETRIEVAL_FIELDS}
    projected = flat_fields | group_only_fields
    config_fields = set(RetrievalConfig.model_fields)

    assert sorted(config_fields - projected) == []
    assert sorted(projected - config_fields) == []


def test_retrieval_payload_keeps_explicit_multi_channel_rrf_flag() -> None:
    payload = build_retrieval_payload(
        retrieval_group={
            "multi_channel_rrf_enabled": True,
            "multi_channel_rrf_k": 7,
            "multi_channel_rrf_docs_cap": 4,
            "heur_path_exact": 9.5,
        },
        adaptive_router_group={},
        top_k_files=8,
        min_candidate_score=2,
        candidate_relative_threshold=0.0,
        candidate_ranker="heuristic",
        exact_search_enabled=False,
        deterministic_refine_enabled=True,
        exact_search_time_budget_ms=40,
        exact_search_max_paths=24,
        hybrid_re2_fusion_mode="linear",
        hybrid_re2_rrf_k=60,
        hybrid_re2_bm25_weight=0.0,
        hybrid_re2_heuristic_weight=0.0,
        hybrid_re2_coverage_weight=0.0,
        hybrid_re2_combined_scale=0.0,
        retrieval_policy="auto",
        policy_version="v1",
        adaptive_router_enabled=False,
        adaptive_router_mode="observe",
        adaptive_router_model_path="context-map/router/model.json",
        adaptive_router_state_path="context-map/router/state.json",
        adaptive_router_arm_set="retrieval_policy_v1",
        adaptive_router_online_bandit_enabled=False,
        adaptive_router_online_bandit_experiment_enabled=False,
    )

    assert payload["multi_channel_rrf_enabled"] is True
    assert payload["multi_channel_rrf_k"] == 7
    assert payload["multi_channel_rrf_docs_cap"] == 4
    assert payload["heur_path_exact"] == 9.5
    # Untouched group-only fields still fall back to their configured default.
    assert payload["multi_channel_rrf_pool_cap"] == 0


@pytest.mark.parametrize("policy_version", _POLICY_VERSIONS)
@pytest.mark.parametrize("explicit_flag", _FLAG_VALUES)
def test_explicit_multi_channel_rrf_flag_reaches_create_orchestrator(
    policy_version: str,
    explicit_flag: bool | None,
) -> None:
    """The documented v1/v2 compatibility matrix must survive the factory.

    v1 defaults remember the flag exactly as given; v2 forces fusion on through
    the effective-switch rule shared by the plan stage and the cache key.
    """
    retrieval_config = (
        {} if explicit_flag is None else {"multi_channel_rrf_enabled": explicit_flag}
    )
    orchestrator = create_orchestrator(
        retrieval_config=retrieval_config,
        policy_version=policy_version,
    )
    retrieval_cfg = orchestrator.config.retrieval

    expected_configured = bool(explicit_flag)
    expected_effective = expected_configured or policy_version.startswith("v2")

    assert retrieval_cfg.multi_channel_rrf_enabled is expected_configured
    assert retrieval_cfg.policy_version.startswith(policy_version)
    assert (
        bool(retrieval_cfg.multi_channel_rrf_enabled)
        or retrieval_cfg.policy_version.startswith("v2")
    ) is expected_effective
