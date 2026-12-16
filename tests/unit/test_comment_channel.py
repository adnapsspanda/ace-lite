"""PR-4: comment retrieval channel + BM25 comment tokens.

A comment hit must be able to enter the candidate shortlist. BM25 builds its
document tokens from path/module/symbols/imports; comments joined that list so
a Chinese comment can recall a file whose symbols are ASCII only.
"""

from __future__ import annotations

# ruff: noqa: RUF001 (full-width punctuation in Chinese test strings)
from ace_lite.index_stage.comment_channel import extract_cjk_fragments, score_comments
from ace_lite.index_stage.terms import extract_terms
from ace_lite.rankers.bm25 import rank_candidates_bm25


def test_extract_cjk_fragments_keeps_runs_and_bigrams() -> None:
    fragments = extract_cjk_fragments("会话状态机在哪里实现")
    assert "会话状态机在哪里实现" in fragments
    assert "状态" in fragments
    assert "会话" in fragments
    assert all(fragment for fragment in fragments)


def test_score_comments_matches_chinese_comment() -> None:
    files = {
        "crates/domain/src/turn.rs": {
            "comments": [
                {"text": "Turn 状态机：把架构方案的状态图变成可执行", "scope": "module",
                 "lineno": 1, "owner_symbol": None}
            ]
        },
        "crates/core/src/other.rs": {"comments": []},
    }
    rows = score_comments(query="会话状态机在哪里实现", files_map=files)
    assert rows, "a matching Chinese comment must score"
    assert rows[0]["path"] == "crates/domain/src/turn.rs"
    assert rows[0]["comment_scope"] == "module"
    assert "状态机" in rows[0]["comment_text"]


def test_score_comments_ignores_non_matching_comments() -> None:
    files = {
        "a.rs": {"comments": [{"text": "nothing relevant", "scope": "inline", "lineno": 1}]}
    }
    rows = score_comments(query="会话状态机在哪里实现", files_map=files)
    assert rows == []


def test_bm25_document_includes_comment_cjk_tokens() -> None:
    files = {
        "py/scheduler/retry.py": {
            "module": "retry",
            "language": "python",
            "symbols": [{"name": "schedule_retry"}],
            "imports": [],
            "comments": [
                {"text": "退避策略：任务失败后按退避策略重试。", "scope": "module", "lineno": 1}
            ],
        }
    }
    terms = extract_terms(query="退避策略在哪里实现", memory_stage={})
    hits = rank_candidates_bm25(files, terms, min_score=1)
    assert hits, "the comment's CJK tokens must be searchable"
    assert hits[0]["path"] == "py/scheduler/retry.py"
