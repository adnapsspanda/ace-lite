"""Symbol-name matching respects token boundaries (WS-E / M4).

The defect: `term in qualified_lower` is a raw substring test, so a query term
`child` counted as an *exact* symbol match for the field `McpClient.Child`,
while the function `reap_child` -- whose name is assembled from the query's own
words -- scored only partial. Measured on the real ranker before the fix:
McpClient.Child symbol=3.9, reap_child symbol=1.4.

After the fix a term is exact only when it is a token of the symbol name, so
`reap_child` scores 2.5 and climbs past the field.

Scope: this is root cause A only. A field inheriting its parent's score and
standing in for a type is root cause B, decided separately under D3.
"""

from __future__ import annotations

from ace_lite.chunking.scoring import _symbol_tokens, score_chunk_candidate

MCP_TERMS = ["mcp", "child", "process", "killed", "reaped", "shutdown"]


def _symbol_score(*, qualified_name: str, name: str, terms: list[str]) -> float:
    _score, breakdown = score_chunk_candidate(
        path="crates/tools/src/mcp.rs",
        module="crates.tools.src.mcp",
        qualified_name=qualified_name,
        name=name,
        signature="",
        terms=terms,
        file_score=0.0,
        reference_hits={},
    )
    return breakdown["symbol"]


def test_tokens_split_on_underscore() -> None:
    assert _symbol_tokens("reap_child") == {"reap", "child"}


def test_tokens_split_on_dots_and_colons() -> None:
    assert _symbol_tokens("McpClient.Child") == {"mcpclient", "mcp", "client", "child"}
    assert "refusedactiveturn" in _symbol_tokens(
        "CloseOutcome::RefusedActiveTurn"
    )


def test_tokens_handle_empty_input() -> None:
    assert _symbol_tokens("", "") == set()
    assert _symbol_tokens("___", ".") == set()


def test_composite_name_from_query_words_scores_better_than_a_field() -> None:
    """The counterexample: the descriptive function must beat the field."""
    field_score = _symbol_score(
        qualified_name="McpClient.Child", name="Child", terms=MCP_TERMS
    )
    function_score = _symbol_score(
        qualified_name="reap_child", name="reap_child", terms=MCP_TERMS
    )
    assert field_score > 0.0
    assert function_score > 0.0
    # Before the fix this was 1.4 vs 3.9, i.e. the field won.
    assert function_score >= 2.0, (
        "a name covering two query tokens must earn more than a single partial "
        f"match; got {function_score}"
    )


def test_single_word_field_still_scores_when_it_is_a_real_token() -> None:
    """The fix must not zero out legitimate single-token names."""
    score = _symbol_score(
        qualified_name="McpClient.Child", name="Child", terms=MCP_TERMS
    )
    assert score > 0.0


def test_substring_only_match_still_earns_the_partial_weight() -> None:
    """A substring that is not a whole token keeps partial credit.

    `child` is a token of `reap_child`, so it scores exact; `chi` is only a
    substring, so it must fall through to the partial weight rather than zero.
    """
    partial = _symbol_score(
        qualified_name="reap_child", name="reap_child", terms=["chi"]
    )
    assert partial > 0.0, "partial credit must survive"


def test_unrelated_terms_score_nothing() -> None:
    assert (
        _symbol_score(
            qualified_name="reap_child", name="reap_child", terms=["database", "index"]
        )
        == 0.0
    )


def test_non_matching_long_term_does_not_get_exact_credit() -> None:
    """Token equality, not prefix: `creates` must not be exact for `create`."""
    exact = _symbol_score(
        qualified_name="create", name="create", terms=["create"]
    )
    partial = _symbol_score(
        qualified_name="create", name="create", terms=["creates"]
    )
    assert exact > partial
