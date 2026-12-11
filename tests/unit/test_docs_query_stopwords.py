"""Stopwords must not enter the docs query token stream.

The defect this pins down was invisible for six rounds because every previous
experiment adjusted ranking *after* the query was tokenised. The query carried
its own noise in: BM25 gives a rare function word a large IDF, so a section
matching only "in" and "the" scored 21.593 while the section matching the
question's two content words scored 4.956 and ranked 41st.

Filtering function words moved every tracked question:

    doc-crate-inventory        41 -> 15
    doc-dependency-direction    2 ->  1
    doc-stage-gate             15 ->  3
    core-crate-naming           7 ->  1

and the frozen-set gate improved from file 15/section 2/answer 2/mrr 0.352976 to
file 16/section 4/answer 3/mrr 0.400476 with no case losing a hit.
"""

from __future__ import annotations

from ace_lite.index_stage.docs_channel_ranking import (
    ENGLISH_STOPWORDS,
    _drop_stopwords,
    build_query_tokens,
)

import re

_TOKEN_RE = re.compile(r"[a-z0-9_]+")


def _tokens(query: str, terms: list[str] | None = None) -> list[str]:
    return build_query_tokens(
        query=query, terms=list(terms or []), token_re=_TOKEN_RE
    )


def test_common_function_words_are_removed() -> None:
    tokens = _tokens("what crates exist in the workspace")
    assert "the" not in tokens
    assert "in" not in tokens
    assert "what" not in tokens
    # The content words survive.
    assert "crates" in tokens
    assert "workspace" in tokens


def test_question_words_do_not_survive() -> None:
    tokens = _tokens(
        "why can the core crate not be named core and what package name is used instead"
    )
    for word in ("why", "can", "the", "not", "be", "and", "what", "is"):
        assert word not in tokens, f"{word} leaked into the token stream"
    assert "core" in tokens
    assert "package" in tokens


def test_a_query_of_only_function_words_keeps_its_tokens() -> None:
    """Never return an empty list: that silently disables the channel."""
    tokens = _tokens("the of and")
    assert tokens, "an all-stopword query must not yield zero tokens"
    assert set(tokens) <= ENGLISH_STOPWORDS


def test_empty_query_is_safe() -> None:
    assert _tokens("") == []


def test_drop_stopwords_is_pure_and_order_preserving() -> None:
    source = ["the", "alpha", "of", "beta"]
    result = _drop_stopwords(source)
    assert result == ["alpha", "beta"]
    assert source == ["the", "alpha", "of", "beta"], "input must not be mutated"


def test_technical_terms_are_not_treated_as_stopwords() -> None:
    """Guard against a stopword list that is too aggressive."""
    tokens = _tokens("how does the parser handle the crate layout")
    for word in ("parser", "crate", "layout"):
        assert word in tokens, f"{word} was wrongly dropped"


def test_terms_argument_is_filtered_too() -> None:
    """Terms arrive from a separate extractor and can also be function words."""
    tokens = _tokens(",", terms=["the", "session", "and", "storage"])
    assert "the" not in tokens
    assert "and" not in tokens
    assert "session" in tokens
    assert "storage" in tokens
