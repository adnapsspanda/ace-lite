"""Tests for section-precise docs evidence bonuses."""

from __future__ import annotations

import pytest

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


def test_index_preserves_fused_evidence_order_over_display_scores() -> None:
    """Fusion writes reciprocal-rank weights into ``score``.

    Re-sorting by that field would undo the fused order whenever the kept
    backend row happens to carry the lower display score. The evidence list's
    own order is the ranking signal.
    """
    payload = {
        "evidence": [
            {
                "path": "docs/directory-conventions.md",
                "heading": "1.1 fused first",
                "line_start": 26,
                "line_end": 49,
                "score": 0.032018,
            },
            {
                "path": "docs/directory-conventions.md",
                "heading": "2.2 display score higher",
                "line_start": 75,
                "line_end": 81,
                "score": 0.032002,
            },
        ]
    }
    rows = build_section_evidence_index(payload)["docs/directory-conventions.md"]
    assert [row["heading"] for row in rows] == [
        "1.1 fused first",
        "2.2 display score higher",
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


def test_strictly_covered_chunk_earns_the_full_bonus() -> None:
    index = build_section_evidence_index(_docs_payload())
    result = resolve_section_evidence_bonus(
        path="docs/directory-conventions.md",
        lineno=26,
        end_lineno=49,
        section_evidence=index,
        weight=_WEIGHT,
    )
    assert result["section_evidence_reason"] == "covered"
    assert result["section_evidence_strict"] == 1.0
    assert result["section_evidence_coverage"] == 1.0
    assert result["section_evidence_bonus"] == _WEIGHT


def test_one_line_overlap_is_scaled_not_full() -> None:
    """The counterexample: a one-line touch used to earn the whole bonus.

    A 22-line chunk that shares exactly one line with the section must be scaled
    by 1/22, and must be labelled differently from a strictly covered chunk.
    """
    index = build_section_evidence_index(_docs_payload())
    result = resolve_section_evidence_bonus(
        path="docs/directory-conventions.md",
        lineno=49,
        end_lineno=70,
        section_evidence=index,
        weight=_WEIGHT,
    )
    assert result["section_evidence_reason"] == "partial_overlap"
    assert result["section_evidence_strict"] == 0.0
    assert result["section_evidence_coverage"] == pytest.approx(1 / 22, abs=1e-6)
    assert 0.0 < result["section_evidence_bonus"] < _WEIGHT * 0.1


def test_whole_document_chunk_is_scaled_down() -> None:
    """A chunk spanning the parent range must not out-earn the real section."""
    index = build_section_evidence_index(_docs_payload())
    result = resolve_section_evidence_bonus(
        path="docs/directory-conventions.md",
        lineno=1,
        end_lineno=432,
        section_evidence=index,
        weight=_WEIGHT,
    )
    assert result["section_evidence_reason"] == "partial_overlap"
    assert result["section_evidence_bonus"] < _WEIGHT * 0.1
    assert result["section_evidence_bonus"] > 0.0


def test_strict_always_beats_any_overlap_for_the_same_section() -> None:
    index = build_section_evidence_index(_docs_payload())
    strict = resolve_section_evidence_bonus(
        path="docs/directory-conventions.md",
        lineno=26,
        end_lineno=49,
        section_evidence=index,
        weight=_WEIGHT,
    )
    for lo, hi in ((49, 70), (1, 432), (40, 70)):
        partial = resolve_section_evidence_bonus(
            path="docs/directory-conventions.md",
            lineno=lo,
            end_lineno=hi,
            section_evidence=index,
            weight=_WEIGHT,
        )
        assert strict["section_evidence_bonus"] > partial["section_evidence_bonus"]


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


def test_parent_chunk_is_credited_to_best_ranked_contained_row() -> None:
    """A parent chunk containing several evidence rows uses the best-ranked one.

    The stage-gate parent (317-354) contains both 7.1 and 7.3. Choosing the
    tightest overlap credits it to the later, weaker 7.3 row and scales the
    bonus by 4/38 lines; the parent must instead follow 7.1.
    """
    index = build_section_evidence_index(
        {
            "evidence": [
                {
                    "path": "docs/directory-conventions.md",
                    "heading": "7.1 stage zero",
                    "line_start": 319,
                    "line_end": 332,
                    "score": 19.0,
                },
                {
                    "path": "docs/directory-conventions.md",
                    "heading": "7.3 stage two",
                    "line_start": 337,
                    "line_end": 340,
                    "score": 14.0,
                },
            ]
        }
    )
    result = resolve_section_evidence_bonus(
        path="docs/directory-conventions.md",
        lineno=317,
        end_lineno=354,
        section_evidence=index,
        weight=_WEIGHT,
    )
    assert result["section_evidence_heading"] == "7.1 stage zero"
    assert result["section_evidence_rank_in_path"] == 0
    assert result["section_evidence_coverage"] == pytest.approx(14 / 38, abs=1e-6)
    assert result["section_evidence_bonus"] > 0.5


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
