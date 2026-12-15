from __future__ import annotations

from ace_lite.benchmark.case_evaluation_matching import (
    collect_candidate_match_details,
    collect_chunk_match_details,
    tokenize,
)


def test_collect_candidate_match_details_reports_relevant_and_noise_paths() -> None:
    details = collect_candidate_match_details(
        top_candidates=[
            {"path": "src/validation.py", "module": "ace.validation.result"},
            {"path": "src/schema.py", "module": "ace.schema"},
        ],
        expected=["validation result"],
        top_k=4,
    )

    assert details["expected_hits"] == ["validation result"]
    assert details["recall_hit"] == 1.0
    assert details["relevant_candidate_paths"] == ["src/validation.py"]
    assert details["noise_candidate_paths"] == ["src/schema.py"]
    assert details["hit_at_1"] == 1.0
    assert details["reciprocal_rank"] == 1.0


def test_collect_chunk_match_details_detects_expected_chunk_hit() -> None:
    details = collect_chunk_match_details(
        top_chunks=[
            {
                "path": "src/validation.py",
                "qualified_name": "build_validation_result",
                "signature": "def build_validation_result() -> dict",
            }
        ],
        expected=["validation result"],
    )

    assert details == {
        "chunk_hits": ["validation result"],
        "chunk_hit_at_k": 1.0,
    }


def test_tokenize_splits_path_and_module_boundaries() -> None:
    assert tokenize("src/ace.validation.py") == {"src", "ace", "validation", "py"}


def test_tokenize_splits_underscore_and_hyphen_compounds() -> None:
    """Underscore/hyphen are path word boundaries just like '/' and '.'.

    Concept cases declare expectations as word roots ("cache", "index",
    "embeddings"); a candidate file named ``docs_channel_cache.py`` must be
    able to satisfy the "cache" expectation. The raw compound token is kept
    as well so compound expectations ("docs_channel") still match exactly.
    """
    tokens = tokenize("src/ace_lite/index_stage/docs_channel_cache.py")
    assert "cache" in tokens
    assert "docs_channel_cache" in tokens
    assert "index" in tokens
    assert tokenize("my-file_name.py") == {"my-file_name", "my", "file", "name", "py"}


def test_candidate_matches_word_root_inside_compound_filename() -> None:
    details = collect_candidate_match_details(
        top_candidates=[
            {"path": "src/ace_lite/index_stage/docs_channel_cache.py"},
            {"path": "src/ace_lite/index_stage/priors.py"},
        ],
        expected=["cache"],
        top_k=2,
    )
    assert details["relevant_candidate_paths"] == [
        "src/ace_lite/index_stage/docs_channel_cache.py"
    ]
    assert details["noise_candidate_paths"] == ["src/ace_lite/index_stage/priors.py"]
    assert details["precision"] == 0.5


# --- AE@k: the margin recall_hit never had -----------------------------------
#
# recall_hit is 1.0 as soon as ANY expected key appears, so it saturates and
# cannot report a regression. AE@k requires every key in the same window.


def test_ae_at_k_is_one_only_when_every_expected_key_is_present() -> None:
    details = collect_candidate_match_details(
        top_candidates=[
            {"path": "src/validation.py", "module": "ace.validation.result"},
            {"path": "src/schema.py", "module": "ace.schema"},
        ],
        expected=["validation", "schema"],
        top_k=4,
    )
    assert details["ae_at_k"] == 1.0
    assert details["missing_expected_keys"] == []


def test_ae_at_k_separates_cases_recall_hit_cannot() -> None:
    """The whole point: recall_hit says 1.0, AE@k says 0.0, same window."""
    details = collect_candidate_match_details(
        top_candidates=[{"path": "src/validation.py", "module": "ace.validation.result"}],
        expected=["validation", "nonexistent_key"],
        top_k=4,
    )
    assert details["recall_hit"] == 1.0  # saturated: any one key is enough
    assert details["ae_at_k"] == 0.0  # but not all evidence was delivered
    assert details["missing_expected_keys"] == ["nonexistent_key"]


def test_ae_at_k_is_zero_without_expected_keys() -> None:
    details = collect_candidate_match_details(
        top_candidates=[{"path": "src/a.py", "module": "ace.a"}],
        expected=[],
        top_k=4,
    )
    assert details["ae_at_k"] == 0.0


def test_missing_keys_are_reported_in_declaration_order() -> None:
    details = collect_candidate_match_details(
        top_candidates=[{"path": "src/alpha.py", "module": "ace.alpha"}],
        expected=["alpha", "beta", "gamma"],
        top_k=4,
    )
    assert details["missing_expected_keys"] == ["beta", "gamma"]
    assert details["expected_hits"] == ["alpha"]
