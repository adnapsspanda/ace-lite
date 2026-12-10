"""The test-path prior must work in Cargo workspaces, not just at the repo root.

The original implementation tested ``path.startswith("tests/")``. That is only
true for a repository that keeps its tests in a top-level ``tests/`` directory.
A Cargo workspace keeps them at ``crates/<crate>/tests/...``, so in this repo the
penalty matched zero files out of 592 while 161 of them were tests.

Fixing the matcher alone was not enough either: ``plan_quick`` ranks on its own
``fused_score`` and never calls ``apply_candidate_priors``, so the policy's
``tests_path_penalty`` reached only the ``ace_plan`` pipeline. Both paths are
covered here.
"""

from __future__ import annotations

import pytest

from ace_lite.index_stage.priors import (
    _is_implementation_path,
    _is_test_path,
    _path_area,
    apply_candidate_priors,
)

TEST_PATHS = [
    "tests/unit/test_thing.py",
    "test/thing.py",
    "crates/app-server/tests/e2e_stdio.rs",
    "crates/core/tests/e2e_subagent_approval.rs",
    "crates/tools/tests/security/approval_binding.rs",
    "crates/core/tests.rs",
    "src/pkg/__tests__/thing.js",
    "src/pkg/thing_test.py",
    "src/pkg/thing.spec.ts",
    "src/pkg/conftest.py",
]

IMPL_PATHS = [
    "crates/session-store/src/legacy_zstd.rs",
    "src/ace_lite/indexer.py",
    "lib/util.rb",
    "internal/server/handler.go",
    "scripts/check-layout.ps1",
    "docs/directory-conventions.md",
]


@pytest.mark.parametrize("path", TEST_PATHS)
def test_cargo_style_test_paths_are_recognised(path: str) -> None:
    assert _is_test_path(path) is True


@pytest.mark.parametrize("path", IMPL_PATHS)
def test_non_test_paths_are_not_penalised(path: str) -> None:
    assert _is_test_path(path) is False


def test_implementation_paths_exclude_scripts_and_docs() -> None:
    assert _is_implementation_path("crates/session-store/src/legacy_zstd.rs") is True
    assert _is_implementation_path("scripts/check-layout.ps1") is False
    assert _is_implementation_path("docs/directory-conventions.md") is False


def test_path_area_groups_by_crate() -> None:
    assert _path_area("crates/session-store/src/legacy_zstd.rs") == "crates/session-store"
    assert _path_area("crates/app-server/tests/e2e.rs") == "crates/app-server"
    assert _path_area("scripts/check-layout.ps1") == "scripts"


def _priors(candidates: list[dict], *, query: str, query_terms: list[str]):
    files_map = {row["path"]: {"symbols": [], "imports": []} for row in candidates}
    return apply_candidate_priors(
        candidates=candidates,
        files_map=files_map,
        docs_payload={"enabled": False, "section_count": 0, "hints": {}},
        worktree_prior={
            "enabled": False,
            "changed_count": 0,
            "changed_paths": [],
            "seed_paths": [],
        },
        policy={
            "name": "doc_intent",
            "source": "auto",
            "tests_path_penalty": 7.0,
            "impl_path_boost": 2.0,
            "docs_weight": 0.0,
            "worktree_weight": 0.0,
            "worktree_expand_candidates": False,
        },
        top_k_files=8,
        query=query,
        query_terms=query_terms,
    )


def test_cargo_test_file_is_penalised_and_implementation_is_boosted() -> None:
    """The scenario that made the original prefix check a silent no-op."""

    candidates = [
        {"path": "crates/session-store/tests/legacy_zstd.rs", "score": 10.0, "score_breakdown": {}},
        {"path": "crates/session-store/src/legacy_zstd.rs", "score": 5.0, "score_breakdown": {}},
    ]

    ranked, summary = _priors(
        candidates,
        query="how are old compressed session logs decoded frame by frame",
        query_terms=["compressed", "session", "logs"],
    )

    assert summary["tests_penalized_candidate_count"] == 1
    assert ranked[0]["path"] == "crates/session-store/src/legacy_zstd.rs"
    assert ranked[0]["score_breakdown"]["prior_impl_path_boost"] == pytest.approx(2.0)
    assert ranked[1]["score_breakdown"]["prior_tests_path_penalty"] == pytest.approx(-7.0)


def test_unrelated_area_is_not_boosted() -> None:
    """A penalised test must not hand its slot to an unrelated area's src file."""

    candidates = [
        {"path": "crates/session-store/tests/legacy_zstd.rs", "score": 10.0, "score_breakdown": {}},
        {"path": "crates/session-store/src/legacy_zstd.rs", "score": 5.0, "score_breakdown": {}},
        {"path": "crates/cli/src/web/auth.rs", "score": 5.0, "score_breakdown": {}},
    ]

    ranked, _ = _priors(
        candidates,
        query="how are old compressed session logs decoded frame by frame",
        query_terms=["compressed", "logs"],
    )
    by_path = {row["path"]: row for row in ranked}

    assert "prior_impl_path_boost" in by_path["crates/session-store/src/legacy_zstd.rs"]["score_breakdown"]
    assert "prior_impl_path_boost" not in by_path["crates/cli/src/web/auth.rs"]["score_breakdown"]


def test_test_focused_query_keeps_tests_unpenalised() -> None:
    candidates = [
        {"path": "crates/session-store/tests/legacy_zstd.rs", "score": 10.0, "score_breakdown": {}},
        {"path": "crates/session-store/src/legacy_zstd.rs", "score": 5.0, "score_breakdown": {}},
    ]

    ranked, summary = _priors(
        candidates,
        query="where is the legacy zstd test that covers frame decoding",
        query_terms=["test", "legacy", "zstd"],
    )

    assert summary["tests_penalized_candidate_count"] == 0
    assert ranked[0]["path"] == "crates/session-store/tests/legacy_zstd.rs"