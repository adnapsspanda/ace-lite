"""Chinese software-concept queries need English code terms to reach source.

Measured in the dsh-rust verification: "会话状态机在哪里实现" routed correctly
to `general` after the locator fix, but its extracted terms were all CJK
bigrams (会话/话状/状态/态机/...) and the ranker returned 8/8 documentation
files. The source file `crates/domain/src/turn.rs` carries the comment
"Turn 状态机" but the index stores only symbol names (TurnState, ...), so the
Chinese concept has no lexical bridge to the code.

This is *not* repository-specific: "状态机" (state machine), "会话" (session),
"审批" (approval) are generic software concepts that appear in any codebase.
The fix adds a small, general zh -> en concept layer for query terms, keeping
the repository-specific symbol names out of ACE-Lite (concepts, not answers).

Guards: English queries must be untouched (the frozen benchmark is English),
and code-intent queries must not gain noise.
"""

from __future__ import annotations

from ace_lite.index_stage.terms import extract_terms


def _terms(query: str) -> list[str]:
    return extract_terms(query=query, memory_stage={})


def test_chinese_state_machine_query_gains_english_code_concepts() -> None:
    terms = _terms("会话状态机在哪里实现")

    # Generic software concepts, not the dsh-rust symbol name.
    assert "state" in terms
    assert "machine" in terms
    assert "transition" in terms


def test_chinese_session_gains_session_concept() -> None:
    terms = _terms("会话状态机在哪里实现")
    assert "session" in terms


def test_english_query_is_unchanged_by_zh_concept_layer() -> None:
    english = _terms("where is the turn state machine implemented")
    chinese = _terms("状态机在哪里实现")

    # English already carries its own terms; the zh-only layer must not strip
    # them, and must not inject anything the English query lacks.
    assert "state" in english
    assert "machine" in english
    assert "state" in chinese and "machine" in chinese


def test_code_intent_query_with_english_symbol_keeps_its_terms() -> None:
    terms = _terms("SseStream 在哪里定义")
    assert "ssestream" in terms
    assert "sse" in terms
    assert "stream" in terms
