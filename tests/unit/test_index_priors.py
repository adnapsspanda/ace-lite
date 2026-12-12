from __future__ import annotations

from ace_lite.index_stage.priors import apply_candidate_priors


def test_apply_candidate_priors_boosts_and_injects_worktree_seeds() -> None:
    files_map = {
        "src/core/auth.py": {
            "language": "python",
            "module": "src.core.auth",
            "symbols": [
                {"name": "refresh_session", "qualified_name": "src.core.auth.refresh_session"}
            ],
            "imports": [],
        },
        "src/core/service.py": {
            "language": "python",
            "module": "src.core.service",
            "symbols": [
                {"name": "run_service", "qualified_name": "src.core.service.run_service"}
            ],
            "imports": [{"module": "src.core.auth"}],
        },
    }
    candidates = [
        {
            "path": "src/core/service.py",
            "score": 3.0,
            "module": "src.core.service",
            "score_breakdown": {"heuristic": 3.0},
        }
    ]
    docs_payload = {
        "enabled": True,
        "section_count": 2,
        "hints": {
            "paths": ["src/core/auth.py"],
            "modules": ["src.core.auth"],
            "symbols": ["refresh_session"],
            "path_scores": [{"value": "src/core/auth.py", "score": 1.0}],
            "module_scores": [{"value": "src.core.auth", "score": 1.0}],
            "symbol_scores": [{"value": "refresh_session", "score": 1.0}],
        },
    }
    worktree_prior = {
        "enabled": True,
        "changed_count": 1,
        "changed_paths": ["src/core/auth.py"],
        "seed_paths": ["src/core/auth.py", "src/core/service.py"],
        "reverse_added_count": 1,
    }
    policy = {
        "docs_weight": 0.6,
        "docs_module_weight": 0.3,
        "docs_symbol_weight": 0.2,
        "worktree_weight": 1.2,
        "worktree_neighbor_weight": 0.6,
        "worktree_expand_candidates": True,
        "worktree_expand_limit": 4,
    }

    ranked, summary = apply_candidate_priors(
        candidates=candidates,
        files_map=files_map,
        docs_payload=docs_payload,
        worktree_prior=worktree_prior,
        policy=policy,
        top_k_files=4,
    )

    assert summary["docs_enabled"] is True
    assert summary["worktree_enabled"] is True
    assert summary["boosted_candidate_count"] >= 1
    assert summary["added_candidate_count"] >= 1
    assert ranked[0]["path"] == "src/core/auth.py"
    assert "worktree_seed_injection" in ranked[0]["score_breakdown"]


def test_apply_candidate_priors_worktree_query_guard_filters_unrelated_paths() -> None:
    files_map = {
        "src/core/auth.py": {
            "language": "python",
            "module": "src.core.auth",
            "symbols": [],
            "imports": [],
        },
        "src/cache/index_cache.py": {
            "language": "python",
            "module": "src.cache.index_cache",
            "symbols": [],
            "imports": [],
        },
    }
    candidates = [
        {"path": "src/core/auth.py", "score": 2.0, "module": "src.core.auth"},
        {"path": "src/cache/index_cache.py", "score": 2.0, "module": "src.cache.index_cache"},
    ]
    docs_payload = {"enabled": False, "section_count": 0, "hints": {}}
    worktree_prior = {
        "enabled": True,
        "changed_count": 2,
        "changed_paths": ["src/core/auth.py", "src/cache/index_cache.py"],
        "seed_paths": ["src/core/auth.py", "src/cache/index_cache.py"],
        "reverse_added_count": 0,
    }
    policy = {
        "docs_weight": 0.0,
        "worktree_weight": 1.0,
        "worktree_neighbor_weight": 0.5,
        "worktree_expand_candidates": False,
        "worktree_query_guard_enabled": True,
        "worktree_query_guard_min_overlap": 1,
    }

    ranked, summary = apply_candidate_priors(
        candidates=candidates,
        files_map=files_map,
        docs_payload=docs_payload,
        worktree_prior=worktree_prior,
        policy=policy,
        top_k_files=4,
        query_terms=["auth", "architecture"],
    )

    assert summary["worktree_guard_enabled"] is True
    assert summary["worktree_guard_applied"] is True
    assert "src/core/auth.py" in summary["worktree_effective_changed_paths"]
    assert "src/cache/index_cache.py" not in summary["worktree_effective_changed_paths"]
    assert ranked[0]["path"] == "src/core/auth.py"


def test_apply_candidate_priors_worktree_query_guard_ignores_repo_path_tokens() -> None:
    files_map = {
        "src/ace_lite/index_stage/docs_channel.py": {
            "language": "python",
            "module": "ace_lite.index_stage.docs_channel",
            "symbols": [],
            "imports": [],
        },
        "src/ace_lite/repomap/cache.py": {
            "language": "python",
            "module": "ace_lite.repomap.cache",
            "symbols": [],
            "imports": [],
        },
    }
    candidates = [
        {
            "path": "src/ace_lite/index_stage/docs_channel.py",
            "score": 2.0,
            "module": "ace_lite.index_stage.docs_channel",
        },
        {
            "path": "src/ace_lite/repomap/cache.py",
            "score": 2.0,
            "module": "ace_lite.repomap.cache",
        },
    ]
    docs_payload = {"enabled": False, "section_count": 0, "hints": {}}
    worktree_prior = {
        "enabled": True,
        "changed_count": 2,
        "changed_paths": [
            "src/ace_lite/index_stage/docs_channel.py",
            "src/ace_lite/repomap/cache.py",
        ],
        "seed_paths": [
            "src/ace_lite/index_stage/docs_channel.py",
            "src/ace_lite/repomap/cache.py",
        ],
        "reverse_added_count": 0,
    }
    policy = {
        "docs_weight": 0.0,
        "worktree_weight": 1.0,
        "worktree_neighbor_weight": 0.5,
        "worktree_expand_candidates": False,
        "worktree_query_guard_enabled": True,
        "worktree_query_guard_min_overlap": 1,
    }

    ranked, summary = apply_candidate_priors(
        candidates=candidates,
        files_map=files_map,
        docs_payload=docs_payload,
        worktree_prior=worktree_prior,
        policy=policy,
        top_k_files=4,
        query_terms=["src/ace_lite/index_stage/docs_channel.py"],
    )

    assert summary["worktree_guard_enabled"] is True
    assert summary["worktree_guard_applied"] is True
    assert "src/ace_lite/index_stage/docs_channel.py" in summary["worktree_effective_changed_paths"]
    assert "src/ace_lite/repomap/cache.py" not in summary["worktree_effective_changed_paths"]
    assert ranked[0]["path"] == "src/ace_lite/index_stage/docs_channel.py"


def test_apply_candidate_priors_injects_docs_hints_when_enabled() -> None:
    files_map = {
        "src/core/auth.py": {
            "language": "python",
            "module": "src.core.auth",
            "symbols": [
                {"name": "refresh_session", "qualified_name": "src.core.auth.refresh_session"}
            ],
            "imports": [],
        },
        "src/core/service.py": {
            "language": "python",
            "module": "src.core.service",
            "symbols": [{"name": "run_service", "qualified_name": "src.core.service.run_service"}],
            "imports": [{"module": "src.core.auth"}],
        },
    }
    candidates = [
        {
            "path": "src/core/service.py",
            "score": 1.0,
            "module": "src.core.service",
            "score_breakdown": {"heuristic": 1.0},
        }
    ]
    docs_payload = {
        "enabled": True,
        "section_count": 1,
        "hints": {
            "paths": ["src/core/auth.py"],
            "modules": ["src.core.auth"],
            "symbols": ["refresh_session"],
            "path_scores": [{"value": "src/core/auth.py", "score": 1.0}],
            "module_scores": [{"value": "src.core.auth", "score": 1.0}],
            "symbol_scores": [{"value": "refresh_session", "score": 1.0}],
        },
    }
    worktree_prior = {
        "enabled": False,
        "changed_count": 0,
        "changed_paths": [],
        "seed_paths": [],
        "reverse_added_count": 0,
    }
    policy = {
        "docs_weight": 0.6,
        "docs_module_weight": 0.3,
        "docs_symbol_weight": 0.2,
        "docs_expand_candidates": True,
        "docs_expand_limit": 3,
        "worktree_weight": 0.0,
        "worktree_neighbor_weight": 0.0,
        "worktree_expand_candidates": False,
    }

    ranked, summary = apply_candidate_priors(
        candidates=candidates,
        files_map=files_map,
        docs_payload=docs_payload,
        worktree_prior=worktree_prior,
        policy=policy,
        top_k_files=4,
    )

    assert summary["docs_injected_candidate_count"] == 1
    assert ranked[0]["path"] == "src/core/auth.py"
    assert ranked[0]["retrieval_pass"] == "docs_hint"
    assert "docs_hint_injection" in ranked[0]["score_breakdown"]


def test_apply_candidate_priors_docs_injection_respects_query_overlap() -> None:
    files_map = {
        "src/core/auth.py": {
            "language": "python",
            "module": "src.core.auth",
            "symbols": [],
            "imports": [],
        },
        "src/core/service.py": {
            "language": "python",
            "module": "src.core.service",
            "symbols": [],
            "imports": [{"module": "src.core.auth"}],
        },
    }
    candidates = [
        {"path": "src/core/service.py", "score": 1.0, "module": "src.core.service"}
    ]
    docs_payload = {
        "enabled": True,
        "section_count": 1,
        "hints": {
            "paths": ["src/core/auth.py"],
            "modules": ["src.core.auth"],
            "symbols": [],
            "path_scores": [{"value": "src/core/auth.py", "score": 1.0}],
            "module_scores": [{"value": "src.core.auth", "score": 1.0}],
            "symbol_scores": [],
        },
    }
    worktree_prior = {
        "enabled": False,
        "changed_count": 0,
        "changed_paths": [],
        "seed_paths": [],
        "reverse_added_count": 0,
    }
    policy = {
        "docs_weight": 0.6,
        "docs_module_weight": 0.3,
        "docs_symbol_weight": 0.0,
        "docs_expand_candidates": True,
        "docs_expand_limit": 3,
        "docs_injection_min_overlap": 1,
        "worktree_weight": 0.0,
        "worktree_neighbor_weight": 0.0,
        "worktree_expand_candidates": False,
    }

    ranked, summary = apply_candidate_priors(
        candidates=candidates,
        files_map=files_map,
        docs_payload=docs_payload,
        worktree_prior=worktree_prior,
        policy=policy,
        top_k_files=4,
        query_terms=["billing", "invoice"],
    )

    assert summary["docs_injected_candidate_count"] == 0
    assert all(item.get("retrieval_pass") != "docs_hint" for item in ranked)

    ranked, summary = apply_candidate_priors(
        candidates=candidates,
        files_map=files_map,
        docs_payload=docs_payload,
        worktree_prior=worktree_prior,
        policy=policy,
        top_k_files=4,
        query_terms=["auth", "refresh"],
    )

    assert summary["docs_injected_candidate_count"] == 1


def test_apply_candidate_priors_penalizes_tests_paths_in_auto_mode() -> None:
    files_map = {
        "src/ace_lite/index_cache.py": {
            "language": "python",
            "module": "src.ace_lite.index_cache",
            "symbols": [],
            "imports": [],
        },
        "tests/unit/test_index_cache.py": {
            "language": "python",
            "module": "tests.unit.test_index_cache",
            "symbols": [],
            "imports": [],
        },
    }
    candidates = [
        {
            "path": "tests/unit/test_index_cache.py",
            "score": 10.0,
            "module": "tests.unit.test_index_cache",
            "score_breakdown": {"heuristic": 10.0},
        },
        {
            "path": "src/ace_lite/index_cache.py",
            "score": 9.0,
            "module": "src.ace_lite.index_cache",
            "score_breakdown": {"heuristic": 9.0},
        },
    ]
    docs_payload = {"enabled": False, "section_count": 0, "hints": {}}
    worktree_prior = {"enabled": False, "changed_count": 0, "changed_paths": [], "seed_paths": []}
    policy = {
        "name": "general",
        "source": "auto",
        "tests_path_penalty": 6.0,
        "docs_weight": 0.0,
        "worktree_weight": 0.0,
        "worktree_expand_candidates": False,
    }

    ranked, summary = apply_candidate_priors(
        candidates=candidates,
        files_map=files_map,
        docs_payload=docs_payload,
        worktree_prior=worktree_prior,
        policy=policy,
        top_k_files=4,
        query="how does the index cache incremental refresh work",
        query_terms=["index", "cache", "incremental", "refresh"],
    )

    assert summary["tests_penalized_candidate_count"] == 1
    assert ranked[0]["path"] == "src/ace_lite/index_cache.py"


def test_apply_candidate_priors_keeps_tests_when_query_mentions_tests() -> None:
    files_map = {
        "src/ace_lite/index_cache.py": {
            "language": "python",
            "module": "src.ace_lite.index_cache",
            "symbols": [],
            "imports": [],
        },
        "tests/unit/test_index_cache.py": {
            "language": "python",
            "module": "tests.unit.test_index_cache",
            "symbols": [],
            "imports": [],
        },
    }
    candidates = [
        {
            "path": "tests/unit/test_index_cache.py",
            "score": 10.0,
            "module": "tests.unit.test_index_cache",
            "score_breakdown": {"heuristic": 10.0},
        },
        {
            "path": "src/ace_lite/index_cache.py",
            "score": 9.0,
            "module": "src.ace_lite.index_cache",
            "score_breakdown": {"heuristic": 9.0},
        },
    ]
    docs_payload = {"enabled": False, "section_count": 0, "hints": {}}
    worktree_prior = {"enabled": False, "changed_count": 0, "changed_paths": [], "seed_paths": []}
    policy = {
        "name": "general",
        "source": "auto",
        "tests_path_penalty": 6.0,
        "docs_weight": 0.0,
        "worktree_weight": 0.0,
        "worktree_expand_candidates": False,
    }

    ranked, summary = apply_candidate_priors(
        candidates=candidates,
        files_map=files_map,
        docs_payload=docs_payload,
        worktree_prior=worktree_prior,
        policy=policy,
        top_k_files=4,
        query="where is the test_index_cache module located",
        query_terms=["test_index_cache", "index", "cache"],
    )

    assert summary["tests_penalized_candidate_count"] == 0
    assert ranked[0]["path"] == "tests/unit/test_index_cache.py"


def test_apply_candidate_priors_keeps_tests_when_query_terms_mention_tests() -> None:
    files_map = {
        "src/ace_lite/index_cache.py": {
            "language": "python",
            "module": "src.ace_lite.index_cache",
            "symbols": [],
            "imports": [],
        },
        "tests/integration/test_orchestrator_cochange_gating.py": {
            "language": "python",
            "module": "tests.integration.test_orchestrator_cochange_gating",
            "symbols": [],
            "imports": [],
        },
    }
    candidates = [
        {
            "path": "tests/integration/test_orchestrator_cochange_gating.py",
            "score": 10.0,
            "module": "tests.integration.test_orchestrator_cochange_gating",
            "score_breakdown": {"heuristic": 10.0},
        },
        {
            "path": "src/ace_lite/index_cache.py",
            "score": 9.0,
            "module": "src.ace_lite.index_cache",
            "score_breakdown": {"heuristic": 9.0},
        },
    ]
    docs_payload = {"enabled": False, "section_count": 0, "hints": {}}
    worktree_prior = {"enabled": False, "changed_count": 0, "changed_paths": [], "seed_paths": []}
    policy = {
        "name": "general",
        "source": "auto",
        "tests_path_penalty": 6.0,
        "docs_weight": 0.0,
        "worktree_weight": 0.0,
        "worktree_expand_candidates": False,
    }

    ranked, summary = apply_candidate_priors(
        candidates=candidates,
        files_map=files_map,
        docs_payload=docs_payload,
        worktree_prior=worktree_prior,
        policy=policy,
        top_k_files=4,
        query="how worktree prior injection works",
        query_terms=["worktree_prior", "index_cache", "test_orchestrator_cochange_gating"],
    )

    assert summary["tests_penalized_candidate_count"] == 0
    assert ranked[0]["path"] == "tests/integration/test_orchestrator_cochange_gating.py"


def test_apply_candidate_priors_boosts_rankers_for_candidate_ranking_queries() -> None:
    files_map = {
        "src/ace_lite/repomap/ranking.py": {
            "language": "python",
            "module": "src.ace_lite.repomap.ranking",
            "symbols": [],
            "imports": [],
        },
        "src/ace_lite/rankers/hybrid_re2.py": {
            "language": "python",
            "module": "src.ace_lite.rankers.hybrid_re2",
            "symbols": [],
            "imports": [],
        },
    }
    candidates = [
        {
            "path": "src/ace_lite/repomap/ranking.py",
            "score": 10.0,
            "module": "src.ace_lite.repomap.ranking",
            "score_breakdown": {"heuristic": 10.0},
        },
        {
            "path": "src/ace_lite/rankers/hybrid_re2.py",
            "score": 9.9,
            "module": "src.ace_lite.rankers.hybrid_re2",
            "score_breakdown": {"heuristic": 9.9},
        },
    ]
    docs_payload = {"enabled": False, "section_count": 0, "hints": {}}
    worktree_prior = {"enabled": False, "changed_count": 0, "changed_paths": [], "seed_paths": []}
    policy = {
        "name": "doc_intent",
        "source": "auto",
        "rankers_focus_boost": 0.35,
        "docs_weight": 0.0,
        "worktree_weight": 0.0,
        "worktree_expand_candidates": False,
    }

    ranked, summary = apply_candidate_priors(
        candidates=candidates,
        files_map=files_map,
        docs_payload=docs_payload,
        worktree_prior=worktree_prior,
        policy=policy,
        top_k_files=4,
        query_terms=["candidate", "files", "rank"],
    )

    assert summary["rankers_focus_boosted_candidate_count"] == 1
    assert ranked[0]["path"] == "src/ace_lite/rankers/hybrid_re2.py"


# --- docs-self: a document's own evidence must not depend on where it started ---
#
# Measured failure this replaces, on "why can the core crate not be named core":
# docs/directory-conventions.md sat at rank 292 of 311 with score 4.15 and kept
# that exact score through priors, while eight results above 15.8 filled the
# window. It never received its own doc score -- the boost loop read path_scores
# only, and the injection branch skipped it for already being in the pool. The
# same document left *out* of the pool would have been injected. Two starting
# positions, two different answers to the same evidence.

_DOC_SELF_FILES = {
    "docs/directory-conventions.md": {
        "language": "markdown",
        "module": "docs.directory-conventions",
        "symbols": [],
        "imports": [],
    },
    "crates/core/src/session/mod.rs": {
        "language": "rust",
        "module": "crates.core.src.session.mod",
        "symbols": [],
        "imports": [],
    },
    "crates/cli/src/profile.rs": {
        "language": "rust",
        "module": "crates.cli.src.profile",
        "symbols": [],
        "imports": [],
    },
}

_DOC_SELF_HINTS = {
    "paths": [],
    "modules": [],
    "symbols": [],
    "path_scores": [],
    "module_scores": [],
    "symbol_scores": [],
    "doc_path_scores": [{"value": "docs/directory-conventions.md", "score": 0.445778}],
}


def _doc_self_policy() -> dict:
    return {
        "name": "doc_intent",
        "source": "auto",
        "docs_weight": 1.35,
        "docs_expand_candidates": True,
        "docs_expand_limit": 3,
        "docs_injection_min_overlap": 1,
        "worktree_weight": 0.0,
        "worktree_expand_candidates": False,
    }


def _run_doc_self(*, include_target_in_pool: bool):
    candidates = [
        {"path": "crates/core/src/session/mod.rs", "score": 19.75, "module": "crates.core.src.session.mod"},
        {"path": "crates/cli/src/profile.rs", "score": 17.05, "module": "crates.cli.src.profile"},
    ]
    if include_target_in_pool:
        # Rank 292-shaped: present, but scored far below the window cut.
        candidates.append(
            {
                "path": "docs/directory-conventions.md",
                "score": 4.15,
                "module": "docs.directory-conventions",
                "score_breakdown": {"heuristic": 4.15},
            }
        )
    return apply_candidate_priors(
        candidates=candidates,
        files_map=dict(_DOC_SELF_FILES),
        docs_payload={"enabled": True, "section_count": 1, "hints": dict(_DOC_SELF_HINTS)},
        worktree_prior={"enabled": False, "changed_count": 0, "changed_paths": [], "seed_paths": []},
        policy=_doc_self_policy(),
        top_k_files=8,
        query="why can the core crate not be named core",
        query_terms=["core", "crate", "named"],
    )


def test_docs_self_evidence_scores_the_same_in_pool_and_out_of_pool() -> None:
    """The whole point: identical evidence, identical score, either starting point."""

    ranked_in, summary_in = _run_doc_self(include_target_in_pool=True)
    ranked_out, summary_out = _run_doc_self(include_target_in_pool=False)

    def score_of(rows: list[dict]) -> float:
        for row in rows:
            if row["path"] == "docs/directory-conventions.md":
                return float(row["score"])
        raise AssertionError("target document missing from priors output")

    in_pool_score = score_of(ranked_in)
    out_pool_score = score_of(ranked_out)
    assert in_pool_score == out_pool_score
    # base (19.75, the highest existing score) + 1.35 * 0.445778
    assert round(in_pool_score, 4) == round(19.75 + 1.35 * 0.445778, 4)

    assert summary_in["docs_self_promoted_candidate_count"] == 1
    assert summary_out["docs_self_injected_candidate_count"] == 1


def test_docs_self_promotes_in_pool_row_above_its_old_rank() -> None:
    """A row that was in the pool still needs to move, not just be present."""

    ranked, summary = _run_doc_self(include_target_in_pool=True)
    assert summary["docs_self_promoted_candidate_count"] == 1
    assert ranked[0]["path"] == "docs/directory-conventions.md"
    assert ranked[0]["docs_self_promoted"] is True
    assert "prior_docs_self" in ranked[0]["score_breakdown"]


def test_docs_self_quota_does_not_compete_with_code_path_hints() -> None:
    """A full shared pool of code hints must not exclude the document entirely.

    This is the defect the separate quota removes: `path_scores`, `module_scores`
    and doc-self all fed one `injection_weights` dict and were cut by the same
    ``docs_expand_limit``. Three code hints at normalised 1.0/0.9/0.8 outbid a
    document at 0.4458, so the document ranked *fifth* in a pool of three and was
    never added. Now doc-self has its own quota, so it is present regardless.

    Note what is deliberately NOT asserted: that the document outranks the code
    hints. A doc at 0.4458 losing to a hint at 1.0 is the correct outcome -- that
    code path genuinely has more support. Only starvation is a bug.
    """

    files_map = dict(_DOC_SELF_FILES)
    # Every extra hint path must overlap the query on >= docs_injection_min_overlap
    # tokens, otherwise the overlap guard drops it and this test measures the
    # guard instead of the quota.
    for extra in (
        "crates/core/src/lib.rs",
        "crates/core/src/crate_naming.rs",
        "crates/core/src/named.rs",
    ):
        files_map[extra] = {
            "language": "rust",
            "module": extra.replace("/", ".").removesuffix(".rs"),
            "symbols": [],
            "imports": [],
        }
    hints = dict(_DOC_SELF_HINTS)
    # Three code-path hints that exactly fill the shared docs_expand_limit=3.
    hints["path_scores"] = [
        {"value": "crates/core/src/lib.rs", "score": 1.0},
        {"value": "crates/core/src/crate_naming.rs", "score": 0.9},
        {"value": "crates/core/src/named.rs", "score": 0.8},
    ]

    ranked, summary = apply_candidate_priors(
        candidates=[{"path": "crates/cli/src/profile.rs", "score": 2.0, "module": "crates.cli.src.profile"}],
        files_map=files_map,
        docs_payload={"enabled": True, "section_count": 1, "hints": hints},
        worktree_prior={"enabled": False, "changed_count": 0, "changed_paths": [], "seed_paths": []},
        policy=_doc_self_policy(),
        top_k_files=8,
        query="core crate naming",
        query_terms=["core", "crate", "naming"],
    )

    paths = [row["path"] for row in ranked]
    assert "docs/directory-conventions.md" in paths
    assert summary["docs_self_injected_candidate_count"] == 1
    # All three code hints still made it, i.e. the doc did not take one of their
    # slots and they did not take the doc's.
    for code_hint in hints["path_scores"]:
        assert code_hint["value"] in paths


def test_docs_self_absent_hints_leave_behaviour_unchanged() -> None:
    """No doc_path_scores key -> byte-for-byte the old behaviour."""

    hints = {key: value for key, value in _DOC_SELF_HINTS.items() if key != "doc_path_scores"}
    ranked, summary = apply_candidate_priors(
        candidates=[{"path": "crates/core/src/session/mod.rs", "score": 19.75, "module": "crates.core.src.session.mod"}],
        files_map=dict(_DOC_SELF_FILES),
        docs_payload={"enabled": True, "section_count": 1, "hints": hints},
        worktree_prior={"enabled": False, "changed_count": 0, "changed_paths": [], "seed_paths": []},
        policy=_doc_self_policy(),
        top_k_files=8,
    )
    assert len(ranked) == 1
    assert summary["docs_self_injected_candidate_count"] == 0
    assert summary["docs_self_promoted_candidate_count"] == 0


def test_docs_self_limit_zero_disables_the_branch() -> None:
    policy = _doc_self_policy()
    policy["docs_self_expand_limit"] = 0
    ranked, summary = apply_candidate_priors(
        candidates=[{"path": "docs/directory-conventions.md", "score": 4.15, "module": "docs.directory-conventions"}],
        files_map=dict(_DOC_SELF_FILES),
        docs_payload={"enabled": True, "section_count": 1, "hints": dict(_DOC_SELF_HINTS)},
        worktree_prior={"enabled": False, "changed_count": 0, "changed_paths": [], "seed_paths": []},
        policy=policy,
        top_k_files=8,
    )
    assert len(ranked) == 1
    assert float(ranked[0]["score"]) == 4.15
    assert summary["docs_self_promoted_candidate_count"] == 0


def test_docs_self_fourth_ranked_document_injected_when_limit_is_four() -> None:
    """The EVIDENCE_LOST case: target was evidence #4 but quota was 3.

    A document at doc-self rank 4 must be injected/promoted when the explicit
    docs_self_expand_limit is 4. This pins that the production doc_intent value
    is consumed, not merely defaulted to docs_expand_limit.
    """
    files_map = {
        **_DOC_SELF_FILES,
        "docs/a.md": {"language": "markdown", "module": "docs.a", "symbols": [], "imports": []},
        "docs/b.md": {"language": "markdown", "module": "docs.b", "symbols": [], "imports": []},
        "docs/c.md": {"language": "markdown", "module": "docs.c", "symbols": [], "imports": []},
        "docs/target.md": {"language": "markdown", "module": "docs.target", "symbols": [], "imports": []},
    }
    hints = {
        **_DOC_SELF_HINTS,
        "doc_path_scores": [
            {"value": "docs/a.md", "score": 1.0},
            {"value": "docs/b.md", "score": 0.8},
            {"value": "docs/c.md", "score": 0.6},
            {"value": "docs/target.md", "score": 0.4},
        ],
    }
    policy = _doc_self_policy()
    policy["docs_self_expand_limit"] = 4
    ranked, summary = apply_candidate_priors(
        candidates=[
            {"path": "crates/core/src/session/mod.rs", "score": 19.75, "module": "crates.core.src.session.mod"}
        ],
        files_map=files_map,
        docs_payload={"enabled": True, "section_count": 4, "hints": hints},
        worktree_prior={"enabled": False, "changed_count": 0, "changed_paths": [], "seed_paths": []},
        policy=policy,
        top_k_files=8,
        query="why can the core crate not be named core",
        query_terms=["core", "crate", "named"],
    )
    paths = [row["path"] for row in ranked]
    assert "docs/target.md" in paths
    assert summary["docs_self_injected_candidate_count"] == 4


def test_empty_candidate_pool_still_injects_docs_self_document() -> None:
    """A lexical miss can leave zero code candidates while docs evidence exists.

    The previous early return discarded doc_path_scores before injection, so a
    document already identified by the docs channel never reached candidates.
    """
    ranked, summary = apply_candidate_priors(
        candidates=[],
        files_map=dict(_DOC_SELF_FILES),
        docs_payload={"enabled": True, "section_count": 1, "hints": dict(_DOC_SELF_HINTS)},
        worktree_prior={"enabled": False, "changed_count": 0, "changed_paths": [], "seed_paths": []},
        policy=_doc_self_policy(),
        top_k_files=8,
        query="why can the core crate not be named core",
        query_terms=["core", "crate", "named"],
    )
    assert [row["path"] for row in ranked] == ["docs/directory-conventions.md"]
    assert summary["docs_self_injected_candidate_count"] == 1
    assert summary["docs_expand_candidates"] is True

