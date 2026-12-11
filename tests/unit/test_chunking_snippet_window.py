"""Regression tests for query-aware snippet window selection.

The tracked failure: section 1.1 of the DSH directory-conventions doc is 24
lines, the default snippet budget is 18 lines, and the old rule took the leading
18. That cut the section at line 43 -- one line before the decision-table row
carrying ``dsh-core`` -- so a caller asking "what package name is used" got an
explanation with no answer in it.
"""

from __future__ import annotations

from ace_lite.chunking.builder import _extract_snippet, _select_snippet_window

# Mirrors the real section shape: prose first, then a decision table whose rows
# carry the answer, all past the default 18-line budget.
SECTION = [
    "### 1.1 `core` cannot be named core (MUST)",  # 1
    "",
    "arch docs say crates/core, but a local crate named core shadows sysroot core",  # 3
    "",
    "```",
    "error[E0433]: cannot find `mem` in `core`",
    "```",
    "",
    "cargo build of an isolated core crate passes, so build alone is not proof",  # 9
    "",
    "**Decision:**",
    "",
    "| item | value |",
    "| --- | --- |",
    "| directory | crates/core/ (unchanged) |",  # 15
    "| lib | default |",  # 16
    "| reference | filler row |",  # 17
    "| note | filler row |",  # 18
    "| 包名 `[package] name` | `dsh-core` |",  # 19  <-- the answer
    "",
    "Rationale: keeping the directory preserves doc consistency.",  # 21
    "",
    "",  # 23
    "",  # 24
]

TERMS = ["core", "crate", "name", "package"]


def _joined(lines: list[str]) -> str:
    return "\n".join(lines)


def test_leading_window_would_miss_the_package_name() -> None:
    """Pins the old behaviour as insufficient, so the fix cannot silently revert."""
    leading = _joined(SECTION[:18])
    assert "sysroot" in leading
    assert "dsh-core" not in leading


def test_selected_window_keeps_both_facts_within_budget() -> None:
    snippet = _extract_snippet(
        lines=SECTION,
        lineno=1,
        end_lineno=len(SECTION),
        max_lines=18,
        max_chars=1200,
        terms=TERMS,
    )
    assert len(snippet.splitlines()) <= 18
    assert "sysroot" in snippet, "the reason must survive"
    assert "dsh-core" in snippet, "the answer must survive"


def test_selection_is_a_no_op_when_the_section_fits() -> None:
    """A section inside the budget must keep its natural head."""
    assert _select_snippet_window(body=SECTION[:5], budget=18, terms=TERMS) == 0
    snippet = _extract_snippet(
        lines=SECTION,
        lineno=1,
        end_lineno=5,
        max_lines=18,
        max_chars=1200,
        terms=TERMS,
    )
    assert snippet.startswith(SECTION[0])


def test_selection_without_terms_is_a_no_op() -> None:
    """No query terms means no basis to move the window, so keep old behaviour."""
    assert _select_snippet_window(body=SECTION, budget=10, terms=[]) == 0
    with_terms = _extract_snippet(
        lines=SECTION,
        lineno=1,
        end_lineno=len(SECTION),
        max_lines=18,
        max_chars=1200,
        terms=TERMS,
    )
    without = _extract_snippet(
        lines=SECTION,
        lineno=1,
        end_lineno=len(SECTION),
        max_lines=18,
        max_chars=1200,
        terms=None,
    )
    assert without == _joined(SECTION[:18])
    assert with_terms != without


def test_line_budget_is_never_exceeded() -> None:
    for budget in (1, 2, 5, 10, 18):
        snippet = _extract_snippet(
            lines=SECTION,
            lineno=1,
            end_lineno=len(SECTION),
            max_lines=budget,
            max_chars=5000,
            terms=TERMS,
        )
        assert len(snippet.splitlines()) <= budget, f"budget {budget} exceeded"


def test_char_cap_still_applies_after_window_moves() -> None:
    snippet = _extract_snippet(
        lines=SECTION,
        lineno=1,
        end_lineno=len(SECTION),
        max_lines=18,
        max_chars=60,
        terms=TERMS,
    )
    assert len(snippet) <= 60


def test_ties_break_on_the_earliest_window() -> None:
    """Determinism: equal coverage must not wander between runs."""
    body = ["alpha"] + ["filler"] * 20 + ["beta"] + ["filler"] * 5
    first = _select_snippet_window(body=body, budget=6, terms=["alpha", "beta"])
    second = _select_snippet_window(body=body, budget=6, terms=["alpha", "beta"])
    assert first == second
    assert first == 0, "the earliest window already covers one hit and ties win by position"


def test_short_terms_are_ignored_to_avoid_noise() -> None:
    """Two-letter fragments would match almost any line."""
    assert _select_snippet_window(body=SECTION, budget=8, terms=["co", "a"]) == 0


def test_every_interpretation_of_the_old_and_new_behaviour_is_consistent() -> None:
    """The window must sit inside the section and stay contiguous."""
    snippet = _extract_snippet(
        lines=SECTION,
        lineno=1,
        end_lineno=len(SECTION),
        max_lines=6,
        max_chars=5000,
        terms=TERMS,
    )
    produced = snippet.splitlines()
    # Contiguity: the produced lines must appear as a run in the source.
    joined_source = "\n".join(SECTION)
    assert "\n".join(produced) in joined_source
