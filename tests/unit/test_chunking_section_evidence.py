"""Tests for section-precise docs evidence bonuses."""

from __future__ import annotations

from ace_lite.chunking.section_evidence import (
    SECTION_EVIDENCE_NORMALISED_MAX,
    build_section_evidence_index,
    resolve_section_evidence_bonus,
)

_WEIGHT = 2.2


def _docs_payload() -> dict[str, object]:
    return {
        "evidence": [
            {
                "path": "docs/directory-conventions.md",
                "heading": "1.1 `core` cannot be named core (MUST)",
                "line_start": 26,
                "line_end": 49,
                "score": 28.6964733,
            },
            {
                "path": "docs/directory-conventions.md",
                "heading": "2.2 package naming rules",
                "line_start": 75,
                "line_end": 81,
                "score": 28.29756843,
            },
        ]
    }


def test_index_ranks_sections_best_first_per_document() -> None:
    index = build_section_evidence_index(_docs_payload())

    rows = index["docs/directory-conventions.md"]
    assert [row["heading"] for row in rows] == [
        "1.1 `core` cannot be named core (MUST)",
        "2.2 package naming rules",
    ]
    assert [row["rank_in_path"] for row in rows] == [0, 1]


def test_index_ignores_malformed_and_empty_input() -> None:
    assert build_section_evidence_index(None) == {}
    assert build_section_evidence_index({}) == {}
    assert build_section_evidence_index({"evidence": "not-a-list"}) == {}
    assert build_section_evidence_index(
        {
            "evidence": [
                {"path": "", "line_start": 1, "line_end": 2},
                {"path": "a.md", "line_start": 0, "line_end": 2},
                {"path": "a.md", "line_start": 9, "line_end": 3},
                "junk",
            ]
        }
    ) == {}


def test_target_section_outranks_its_sibling_in_the_same_document() -> None:
    """The whole point: same file, same file_prior, different sections."""
    index = build_section_evidence_index(_docs_payload())

    right = resolve_section_evidence_bonus(
        path="docs/directory-conventions.md",
        lineno=28,
        end_lineno=28,
        section_evidence=index,
        weight=_WEIGHT,
    )
    wrong = resolve_section_evidence_bonus(
        path="docs/directory-conventions.md",
        lineno=78,
        end_lineno=78,
        section_evidence=index,
        weight=_WEIGHT,
    )

    assert right["section_evidence_reason"] == "covered"
    assert wrong["section_evidence_reason"] == "covered"
    assert right["section_evidence_bonus"] > wrong["section_evidence_bonus"]
    # Documented range and denominator travel with the number.
    assert right["section_evidence_normalized_min"] == 0.0
    assert right["section_evidence_normalized_max"] == SECTION_EVIDENCE_NORMALISED_MAX
    assert right["section_evidence_denominator"] == 2
    assert right["section_evidence_heading"].startswith("1.1")
    assert right["section_evidence_line_start"] == 26
    assert right["section_evidence_line_end"] == 49


def test_weight_of_zero_is_off_and_reports_why() -> None:
    index = build_section_evidence_index(_docs_payload())
    result = resolve_section_evidence_bonus(
        path="docs/directory-conventions.md",
        lineno=28,
        end_lineno=28,
        section_evidence=index,
        weight=0.0,
    )
    assert result["section_evidence_bonus"] == 0.0
    assert result["section_evidence_applied"] == 0.0
    assert result["section_evidence_reason"] == "disabled"


def test_unrelated_path_and_uncovered_lines_pay_nothing() -> None:
    index = build_section_evidence_index(_docs_payload())

    other_path = resolve_section_evidence_bonus(
        path="crates/core/src/lib.rs",
        lineno=28,
        end_lineno=28,
        section_evidence=index,
        weight=_WEIGHT,
    )
    assert other_path["section_evidence_reason"] == "no_evidence_for_path"
    assert other_path["section_evidence_bonus"] == 0.0

    between_sections = resolve_section_evidence_bonus(
        path="docs/directory-conventions.md",
        lineno=60,
        end_lineno=70,
        section_evidence=index,
        weight=_WEIGHT,
    )
    assert between_sections["section_evidence_reason"] == "no_covering_section"
    assert between_sections["section_evidence_bonus"] == 0.0


def test_specific_section_wins_when_sections_nest() -> None:
    """A nested subsection must beat its parent, not be credited to it."""
    index = build_section_evidence_index(
        {
            "evidence": [
                {
                    "path": "a.md",
                    "heading": "2. Crate list",
                    "line_start": 56,
                    "line_end": 90,
                    "score": 8.0,
                },
                {
                    "path": "a.md",
                    "heading": "2.2 Package naming",
                    "line_start": 75,
                    "line_end": 81,
                    "score": 7.0,
                },
            ]
        }
    )
    result = resolve_section_evidence_bonus(
        path="a.md",
        lineno=78,
        end_lineno=78,
        section_evidence=index,
        weight=_WEIGHT,
    )
    assert result["section_evidence_heading"] == "2.2 Package naming"


def test_bonus_is_deterministic_for_identical_scores() -> None:
    payload = {
        "evidence": [
            {"path": "a.md", "heading": "b", "line_start": 10, "line_end": 20, "score": 5.0},
            {"path": "a.md", "heading": "a", "line_start": 10, "line_end": 20, "score": 5.0},
        ]
    }
    first = build_section_evidence_index(payload)
    second = build_section_evidence_index(payload)
    assert [row["heading"] for row in first["a.md"]] == [
        row["heading"] for row in second["a.md"]
    ]
