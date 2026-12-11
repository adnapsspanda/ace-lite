"""Tests for the row-separated retrieval gate.

These pin the specific mis-scorings the review found: a wrong section of the
right document, a wide parent range, a path-only hit, and a snippet that is
missing one of the two facts the question asks for.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gate import (  # noqa: E402
    CaseTruth,
    SectionSpec,
    SymbolSpec,
    evaluate,
    evaluate_refs_readback,
    summarise,
)

TARGET = "docs/directory-conventions.md"

CORRECT = SectionSpec(path=TARGET, heading_anchor="1.1 `core`", line_start=26, line_end=49)
SIBLING = SectionSpec(path=TARGET, heading_anchor="2.2", line_start=75, line_end=81)

REQUIREMENTS = {
    "shadow_reason": ("sysroot",),
    "package_name": ("dsh-core",),
}


def _truth(**kwargs: object) -> CaseTruth:
    base = {
        "case_id": "core-crate-naming",
        "files": (TARGET,),
        "sections": (CORRECT,),
        "requirements": REQUIREMENTS,
    }
    base.update(kwargs)
    return CaseTruth(**base)  # type: ignore[arg-type]


def _chunk(**kwargs: object) -> dict[str, object]:
    row: dict[str, object] = {
        "path": TARGET,
        "qualified_name": f"{TARGET}#Head/1.1 `core` cannot be named core",
        "lineno": 26,
        "end_lineno": 49,
        "disclosure": "snippet",
        "snippet": "it shadows sysroot core; the package name is dsh-core",
    }
    row.update(kwargs)
    return row


def _files(*paths: str) -> list[dict[str, object]]:
    return [{"path": path} for path in paths]


def test_correct_section_with_both_facts_passes() -> None:
    result = evaluate(
        truth=_truth(),
        candidate_files=_files(TARGET),
        candidate_chunks=[_chunk()],
    )
    assert result.section_hit is True
    assert result.section_rank == 1
    assert result.answer_visible is True
    assert result.missing_facts == ()
    assert result.pass_ is True


def test_wrong_sibling_section_no_longer_counts_as_a_hit() -> None:
    """The old probe returned True here because it only compared paths."""
    sibling = _chunk(
        qualified_name=f"{TARGET}#Head/2.2 package naming rules",
        lineno=75,
        end_lineno=81,
        snippet="naming rules only",
    )
    result = evaluate(
        truth=_truth(),
        candidate_files=_files(TARGET),
        candidate_chunks=[sibling],
    )
    assert result.file_hit is True, "file really is in the window"
    assert result.section_hit is False, "but the section is the wrong one"
    assert result.answer_visible is False
    assert result.pass_ is False


def test_path_only_hit_scores_file_but_not_section() -> None:
    result = evaluate(
        truth=_truth(),
        candidate_files=_files(TARGET),
        candidate_chunks=[],
    )
    assert result.file_hit is True
    assert result.section_hit is False
    assert result.answer_visible is False
    assert result.pass_ is False


def test_cross_section_parent_range_is_not_the_section() -> None:
    """A chunk spanning the whole document must not satisfy a section spec."""
    wide = _chunk(
        qualified_name=f"{TARGET}#Head",
        lineno=1,
        end_lineno=432,
        snippet="sysroot and dsh-core appear somewhere in here",
    )
    result = evaluate(
        truth=_truth(),
        candidate_files=_files(TARGET),
        candidate_chunks=[wide],
    )
    # The heading anchor does not match the whole-document chunk.
    assert result.section_hit is False
    assert result.pass_ is False


def test_same_heading_at_another_path_does_not_count() -> None:
    other = _chunk(path="docs/other.md", qualified_name="docs/other.md#H/1.1 `core`")
    result = evaluate(
        truth=_truth(),
        candidate_files=_files("docs/other.md"),
        candidate_chunks=[other],
    )
    assert result.file_hit is False
    assert result.section_hit is False


def test_snippet_missing_one_fact_fails_answer_visible() -> None:
    """The reproduced regression: right section, snippet lacks the package name."""
    partial = _chunk(snippet="it shadows the sysroot `core`, so compilation fails")
    result = evaluate(
        truth=_truth(),
        candidate_files=_files(TARGET),
        candidate_chunks=[partial],
    )
    assert result.section_hit is True, "section is correctly located"
    assert result.answer_visible is False, "but the answer is not complete"
    assert result.missing_facts == ("package_name",)
    assert result.pass_ is False


def test_title_only_snippet_fails_answer_visible() -> None:
    title_only = _chunk(snippet="### 1.1 `core` cannot be named core (MUST)")
    result = evaluate(
        truth=_truth(),
        candidate_files=_files(TARGET),
        candidate_chunks=[title_only],
    )
    assert result.section_hit is True
    assert result.answer_visible is False
    assert result.pass_ is False


def test_refs_mode_reports_no_visible_text_and_says_why() -> None:
    refs_chunk = _chunk(disclosure="refs", snippet=None)
    result = evaluate(
        truth=_truth(),
        candidate_files=_files(TARGET),
        candidate_chunks=[refs_chunk],
    )
    assert result.section_hit is True
    assert result.answer_visible is False
    assert "no_visible_text_in_mode_refs" in result.notes


def test_refs_readback_delivers_both_facts_from_the_advertised_range() -> None:
    lines = [f"line {n}" for n in range(1, 60)]
    lines[27] = "it shadows sysroot core"  # line 28
    lines[43] = "| package [package] name | dsh-core |"  # line 44
    result = evaluate_refs_readback(
        truth=_truth(), chunk=_chunk(disclosure="refs", lineno=26, end_lineno=49),
        file_lines=lines,
    )
    assert result.answer_visible is True
    assert "refs_range_read" in result.notes


def test_refs_readback_fails_when_range_does_not_cover_the_answer() -> None:
    lines = ["nothing useful"] * 60
    result = evaluate_refs_readback(
        truth=_truth(), chunk=_chunk(disclosure="refs", lineno=1, end_lineno=10),
        file_lines=lines,
    )
    assert result.answer_visible is False
    assert set(result.missing_facts) == {"shadow_reason", "package_name"}


def test_symbol_hit_is_scored_independently_of_files() -> None:
    truth = _truth(
        files=("crates/tools/src/mcp.rs",),
        sections=(),
        requirements={},
        symbols=(SymbolSpec(path="crates/tools/src/mcp.rs", symbol="reap_child"),),
    )
    rows = [
        {"path": "crates/tools/src/mcp.rs", "qualified_name": "crates/tools/src/mcp.rs::reap_child"},
    ]
    result = evaluate(
        truth=truth,
        candidate_files=_files("crates/tools/src/mcp.rs"),
        candidate_chunks=rows,
    )
    assert result.symbol_hit is True
    assert result.symbol_rank == 1
    assert result.pass_ is True


def test_symbol_hit_fails_when_the_named_symbol_is_absent() -> None:
    truth = _truth(
        files=("crates/tools/src/mcp.rs",),
        sections=(),
        requirements={},
        symbols=(SymbolSpec(path="crates/tools/src/mcp.rs", symbol="reap_child"),),
    )
    rows = [
        {"path": "crates/tools/src/mcp.rs", "qualified_name": "crates/tools/src/mcp.rs::spawn_child"},
    ]
    result = evaluate(
        truth=truth,
        candidate_files=_files("crates/tools/src/mcp.rs"),
        candidate_chunks=rows,
    )
    assert result.symbol_hit is False
    assert result.pass_ is False


def test_file_rank_outside_window_is_a_miss_not_a_partial_hit() -> None:
    padding = [f"crates/filler{i}/src/lib.rs" for i in range(8)]
    result = evaluate(
        truth=_truth(),
        candidate_files=_files(*padding, TARGET),
        candidate_chunks=[],
    )
    assert result.file_hit is False
    assert result.file_rank == 0


def test_summary_counts_misses_as_zero_reciprocal_rank() -> None:
    hit = evaluate(
        truth=_truth(),
        candidate_files=_files("x.rs", "y.rs", TARGET),
        candidate_chunks=[_chunk()],
    )
    miss = evaluate(
        truth=_truth(case_id="missing"),
        candidate_files=_files("x.rs"),
        candidate_chunks=[],
    )
    summary = summarise([hit, miss])
    assert summary["n_cases"] == 2
    assert summary["file_hits"] == 1
    assert summary["mrr"] == pytest.approx(round((1 / 3 + 0.0) / 2, 6))
    assert summary["passed"] == 1


def test_declared_but_empty_section_list_does_not_fake_a_pass() -> None:
    """A code case with no section requirement must not be credited one."""
    truth = _truth(sections=(), requirements={})
    result = evaluate(
        truth=truth,
        candidate_files=_files(TARGET),
        candidate_chunks=[],
    )
    assert result.section_hit is False
