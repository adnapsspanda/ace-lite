"""PR-5: the comment channel can inject a candidate when the window is weak.

The BM25 comment tokens (PR-4) already bring most comment hits into the
candidate list. This channel is the safety net: when a comment hit exists but
the window has a free seat, or the last row is weak, it may take a seat. It
never reorders rows already present and never displaces a doc row.
"""

from __future__ import annotations

# ruff: noqa: RUF001 (full-width punctuation in Chinese test strings)
from ace_lite.plan_quick import PlanQuickScoredRow, _inject_comment_channel_hits


def _row(path: str, score: float, *, doc: bool = False) -> PlanQuickScoredRow:
    return PlanQuickScoredRow(
        path=path,
        module="",
        language="markdown" if doc else "rust",
        score=score,
        lexical_hits=1,
        lexical_boost=0.0,
        intent_boost=0.0,
        recency_boost=0.0,
        semantic_domain="docs" if doc else "code",
        fused_score=score,
    )


def _files() -> dict:
    return {
        "a.rs": {"comments": [{"text": "状态机：这里的注释说了状态机", "scope": "module"}]},
        "b.rs": {"comments": []},
    }


def test_comment_hit_fills_free_seat_without_reordering() -> None:
    rows = [_row("b.rs", 5.0)]
    out = _inject_comment_channel_hits(
        query="会话状态机在哪里实现", files_map=_files(), terms=[], limited_rows=rows, top_k=8
    )
    assert out[0].path == "b.rs", "existing rows must not be reordered"
    assert any(r.path == "a.rs" and "comment_channel" in r.labels for r in out)


def test_comment_hit_never_displaces_top_or_doc_rows() -> None:
    rows = [_row("b.rs", 5.0, doc=True)]
    out = _inject_comment_channel_hits(
        query="会话状态机在哪里实现", files_map=_files(), terms=[], limited_rows=rows, top_k=1
    )
    assert [r.path for r in out] == ["b.rs"]


def test_comment_hit_replaces_weak_last_row_when_clearly_better() -> None:
    rows = [_row("b.rs", 0.5)]
    out = _inject_comment_channel_hits(
        query="会话状态机在哪里实现", files_map=_files(), terms=[], limited_rows=rows, top_k=1
    )
    assert [r.path for r in out] == ["a.rs"]


def test_no_comment_hit_leaves_window_untouched() -> None:
    rows = [_row("b.rs", 1.0)]
    out = _inject_comment_channel_hits(
        query="完全无关的问题", files_map=_files(), terms=[], limited_rows=rows, top_k=8
    )
    assert [r.path for r in out] == ["b.rs"]
