"""Phase B: content vocabulary channel (string literals + low-df code terms).

The channel exists so a query term that lives only inside a string literal can
still move a file before the 96 -> 24 pool truncation. These tests pin the
single weighted position (the bonus is added to the candidate score once), the
bounded contribution for repeated hits, and the strict off switch.
"""

from __future__ import annotations

from ace_lite.plan_quick_content_boost import (
    ContentBoostSettings,
    apply_content_boost,
    build_repo_content_vocabulary,
    extract_content_terms,
    score_file_content,
    settings_from_env,
)


def _files_map() -> dict[str, dict]:
    return {
        "src/benchmark/summaries.py": {
            "module": "ace_lite.benchmark.summaries",
            "symbols": [
                {"name": "aggregate_metrics", "qualified_name": "summaries.aggregate_metrics"}
            ],
            "imports": [],
            "comments": [],
            "literals": ["precision_at_k", "noise_rate", "precision_at_k"],
        },
        "src/benchmark/report.py": {
            "module": "ace_lite.benchmark.report",
            "symbols": [{"name": "render", "qualified_name": "report.render"}],
            "imports": [],
            "comments": [],
            "literals": ["benchmark total"],
        },
        "tests/unit/test_summaries.py": {
            "module": "tests.unit.test_summaries",
            "symbols": [],
            "imports": [],
            "comments": [],
            "literals": ["precision_at_k"],
        },
    }


def _terms(query: str, files_map: dict[str, dict], settings: ContentBoostSettings):
    vocabulary = build_repo_content_vocabulary(files_map, min_term_len=settings.min_term_len)
    terms = extract_content_terms(
        query,
        symbol_vocab=vocabulary.symbol_vocab,
        document_frequency=vocabulary.document_frequency,
        file_count=vocabulary.file_count,
        settings=settings,
    )
    return vocabulary, terms


def test_string_literal_anchor_scores_file() -> None:
    settings = ContentBoostSettings(enabled=True)
    vocabulary, terms = _terms("how is precision_at_k computed", _files_map(), settings)
    score, matched = score_file_content(
        path="src/benchmark/summaries.py",
        terms=terms,
        vocabulary=vocabulary,
        settings=settings,
    )
    assert "precision_at_k" in matched
    assert score == settings.per_literal


def test_two_literal_anchors_add_pair_bonus_inside_cap() -> None:
    settings = ContentBoostSettings(enabled=True)
    vocabulary, terms = _terms(
        "how is precision_at_k and noise_rate computed", _files_map(), settings
    )
    score, matched = score_file_content(
        path="src/benchmark/summaries.py",
        terms=terms,
        vocabulary=vocabulary,
        settings=settings,
    )
    assert set(matched) == {"precision_at_k", "noise_rate"}
    expected = min(settings.cap, 2 * settings.per_literal + settings.literal_pair_bonus)
    assert score == expected


def test_repeated_literal_is_counted_once() -> None:
    settings = ContentBoostSettings(enabled=True)
    vocabulary, terms = _terms(
        "precision_at_k precision_at_k precision_at_k", _files_map(), settings
    )
    score, matched = score_file_content(
        path="src/benchmark/summaries.py",
        terms=terms,
        vocabulary=vocabulary,
        settings=settings,
    )
    assert matched.count("precision_at_k") == 1
    assert score == settings.per_literal


def test_generic_words_are_not_extracted() -> None:
    settings = ContentBoostSettings(enabled=True)
    _, terms = _terms("what is the total implementation of this report", _files_map(), settings)
    assert terms == []


def test_no_match_scores_zero() -> None:
    settings = ContentBoostSettings(enabled=True)
    vocabulary, terms = _terms("quantum entanglement", _files_map(), settings)
    assert score_file_content(
        path="src/benchmark/report.py",
        terms=terms,
        vocabulary=vocabulary,
        settings=settings,
    ) == (0.0, ())


def test_test_paths_are_not_boosted() -> None:
    settings = ContentBoostSettings(enabled=True)
    vocabulary, terms = _terms("precision_at_k", _files_map(), settings)
    assert score_file_content(
        path="tests/unit/test_summaries.py",
        terms=terms,
        vocabulary=vocabulary,
        settings=settings,
    ) == (0.0, ())


def test_switch_off_returns_candidates_untouched() -> None:
    files_map = _files_map()
    candidates = [
        {"path": "src/benchmark/report.py", "score": 5.0},
        {"path": "src/benchmark/summaries.py", "score": 1.0},
    ]
    settings = ContentBoostSettings(enabled=False)
    vocabulary, terms = _terms("precision_at_k", files_map, settings)
    result = apply_content_boost(
        candidates=list(candidates),
        files_map=files_map,
        terms=terms,
        vocabulary=vocabulary,
        settings=settings,
    )
    assert result == candidates


def test_switch_off_ignores_environment(monkeypatch) -> None:
    monkeypatch.setenv("ACE_LITE_PLAN_QUICK_CONTENT_BOOST", "1")
    assert settings_from_env(False).enabled is False
    assert settings_from_env(True).enabled is True
