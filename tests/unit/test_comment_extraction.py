"""PR-3: comment extraction (CommentEntry) across Rust / Python / Go / TS.

The Chinese concept gap is not a tokenizer problem: `turn.rs` says
"//! Turn 状态机。" and the question says "会话状态机在哪里实现". If the index
carries no comments, no later stage can connect them. These tests pin the
extraction: the text, the scope (module / symbol / inline) and the owner
(the declaration the doc comment documents).
"""

from __future__ import annotations

from pathlib import Path

from ace_lite.parsers.treesitter_engine import TreeSitterEngine

FIXTURE = Path(__file__).resolve().parents[2] / "benchmark" / "chinese_v1" / "fixture_repo"


def _parse(rel: str, language: str) -> dict:
    engine = TreeSitterEngine([language])
    entry = engine.parse_file(FIXTURE / rel, FIXTURE)
    assert entry is not None, rel
    return entry


def test_rust_module_doc_comment_is_extracted() -> None:
    entry = _parse("crates/domain/src/turn.rs", "rust")
    comments = entry["comments"]
    module = [c for c in comments if c["scope"] == "module"]
    assert module, "//! module docs must be extracted"
    assert any("状态机" in c["text"] for c in module)
    assert all(c["owner_symbol"] is None for c in module)


def test_rust_symbol_doc_comment_binds_to_declaration() -> None:
    entry = _parse("crates/domain/src/turn.rs", "rust")
    by_owner = {c["owner_symbol"]: c for c in entry["comments"] if c["scope"] == "symbol"}
    assert "TurnState" in by_owner
    assert "生命周期" in by_owner["TurnState"]["text"]
    assert "can_transition_to" in by_owner


def test_python_module_docstring_and_function_docstring() -> None:
    entry = _parse("py/scheduler/retry.py", "python")
    comments = entry["comments"]
    module = [c for c in comments if c["scope"] == "module"]
    assert module and "退避" in module[0]["text"]
    owners = {c["owner_symbol"] for c in comments if c["scope"] == "symbol"}
    assert "schedule_retry" in owners
    assert "should_give_up" in owners


def test_go_comment_is_extracted_with_owner() -> None:
    entry = _parse("go/gateway/router.go", "go")
    comments = entry["comments"]
    assert comments, "go comments must be extracted"
    assert any("网关" in c["text"] for c in comments)
    assert any(c["owner_symbol"] == "Route" for c in comments)


def test_ts_block_doc_comment_strips_decoration() -> None:
    entry = _parse("ts/router/index.ts", "typescript")
    comments = entry["comments"]
    assert comments
    text = comments[0]["text"]
    assert "路由器" in text
    assert not text.startswith("*")
    assert not text.endswith("*/")


def test_comments_are_capped_and_truncated() -> None:
    entry = _parse("crates/domain/src/turn.rs", "rust")
    for comment in entry["comments"]:
        assert len(comment["text"]) <= 1000
