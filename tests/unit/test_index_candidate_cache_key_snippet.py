"""The candidate cache key must react to everything that changes chunk text.

Snippet limits were missing from the key even though ``chunk_disclosure`` was
already there. Changing either limit therefore returned the previously cached
snippet, which made a snippet fix look like it had no effect at all.
"""

from __future__ import annotations

from ace_lite.index_stage.cache import build_index_candidate_cache_key

_BASE: dict[str, object] = {
    "query": "how does the jsonl event store decide what to do with a truncated last line",
    "terms": ["jsonl", "truncated"],
    "memory_paths": [],
    "index_hash": "deadbeef",
    "policy": {"name": "doc_intent", "version": "v1"},
    "requested_ranker": "rrf_hybrid",
    "top_k_files": 8,
    "min_candidate_score": 2,
    "candidate_relative_threshold": 0.0,
    "chunk_top_k": 24,
    "chunk_per_file_limit": 3,
    "chunk_token_budget": 1200,
    "chunk_disclosure": "snippet",
    "exact_search_enabled": False,
    "deterministic_refine_enabled": True,
    "embedding_enabled": True,
    "embedding_provider": "hash",
    "embedding_model": "hash-v1",
    "embedding_dimension": 256,
    "feedback_enabled": False,
    "multi_channel_rrf_enabled": False,
    "chunk_guard_mode": "off",
    "topological_shield_mode": "off",
}


def _key(**overrides: object) -> str:
    payload = dict(_BASE)
    payload.update(overrides)
    return build_index_candidate_cache_key(**payload)  # type: ignore[arg-type]


def test_snippet_line_limit_changes_the_key() -> None:
    assert _key(chunk_snippet_max_lines=18, chunk_snippet_max_chars=1200) != _key(
        chunk_snippet_max_lines=40, chunk_snippet_max_chars=1200
    )


def test_snippet_char_limit_changes_the_key() -> None:
    assert _key(chunk_snippet_max_lines=18, chunk_snippet_max_chars=1200) != _key(
        chunk_snippet_max_lines=18, chunk_snippet_max_chars=600
    )


def test_identical_settings_produce_an_identical_key() -> None:
    assert _key(chunk_snippet_max_lines=18, chunk_snippet_max_chars=1200) == _key(
        chunk_snippet_max_lines=18, chunk_snippet_max_chars=1200
    )


def test_omitted_snippet_limits_still_produce_a_key() -> None:
    """Callers that never pass the new arguments must keep working."""
    assert _key() == _key(chunk_snippet_max_lines=0, chunk_snippet_max_chars=0)


def test_disclosure_still_changes_the_key() -> None:
    assert _key(chunk_disclosure="refs") != _key(chunk_disclosure="snippet")
