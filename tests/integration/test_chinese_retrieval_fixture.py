"""Real-repository verification fixture for Chinese retrieval behaviour.

This file freezes the dsh-rust verification (2026-12-16) as a small fixture
repository, so later retrieval changes are measured against the same
scenarios without depending on the real target repo:

  1. A Chinese locator question about a code concept must stay on the code
     route (policy, not doc_intent).  Exact probe: "会话状态机在哪里实现".
  2. The same query must reach the source file that implements the concept
     even though its Chinese words exist only in a doc comment and the index
     stores ASCII symbol names.  The fixture mirrors that: turn.rs carries
     "// Turn 状态机" and defines TurnState / transition_to.
  3. A Chinese documentation question must keep routing to docs
     ("文档通道如何加载章节" -> doc_intent).
  4. A Chinese question naming an English symbol must hit that symbol's file.

The fixture intentionally mirrors the *shape* of the real repo (Rust crate
layout, Chinese comments, a .agents/skills noise file) without copying any
real identifiers from a target repository into ACE-Lite production code.
"""

from __future__ import annotations

from pathlib import Path

from ace_lite.plan_quick import build_plan_quick


def _write_file(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


_TURN_RS = """\
//! Turn 状态机。
use std::fmt;

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TurnState {
    Accepted,
    Running,
    AwaitingApproval,
    Completed,
    Failed,
    Cancelled,
}

impl TurnState {
    pub fn transition_to(&self, next: TurnState) -> Result<TurnState, String> {
        if self.can_transition_to(next) {
            Ok(next)
        } else {
            Err(format!("illegal transition: {:?} -> {:?}", self, next))
        }
    }

    pub fn can_transition_to(&self, next: TurnState) -> bool {
        matches!(
            (self, next),
            (TurnState::Accepted, TurnState::Running)
                | (TurnState::Running, TurnState::Completed)
                | (TurnState::Running, TurnState::Failed)
        )
    }
}
"""

_SSE_STREAM_RS = """\
//! SSE transport layer.
use std::fmt;

pub struct SseStream {
    line: Vec<u8>,
    pending: Vec<String>,
    done: bool,
    finished: bool,
}

impl fmt::Debug for SseStream {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        f.debug_struct("SseStream").finish_non_exhaustive()
    }
}
"""

_SKILL_MD = """\
# Skill

## Workflow

实现新功能时先确认需求范围, 再拆分任务并验证。

## Rules

改动应保持范围最小, 提交前运行相关测试。
"""

_DOCS_MD = """\
# 文档通道设计

## 章节加载

文档通道如何加载章节: 先扫描 Markdown, 再按标题切分章节。
"""


def _seed_fixture(root: Path) -> Path:
    _write_file(root / "crates/domain/src/turn.rs", _TURN_RS)
    _write_file(root / "crates/model-provider/src/sse/stream.rs", _SSE_STREAM_RS)
    _write_file(root / ".agents/skills/implement/SKILL.md", _SKILL_MD)
    _write_file(root / "docs/design.md", _DOCS_MD)
    return root


def _plan_quick(root: Path, query: str) -> dict:
    result = build_plan_quick(
        query=query,
        root=root,
        languages="rust,markdown",
        top_k_files=8,
        repomap_top_k=24,
    )
    assert isinstance(result, dict)
    return result


def _candidate_paths(result: dict) -> list[str]:
    rows = result.get("candidate_files") or []
    paths: list[str] = []
    for row in rows:
        if isinstance(row, dict):
            paths.append(str(row.get("path") or ""))
        else:
            paths.append(str(row))
    return paths


def test_chinese_locator_query_stays_on_code_route(tmp_path: Path) -> None:
    root = _seed_fixture(tmp_path)
    result = _plan_quick(root, "会话状态机在哪里实现")

    assert result.get("retrieval_policy_profile") == "general"
    # The locator guard lives in QueryFlags.from_query, so both policy routing
    # and plan-quick scoring agree the weak "状态" marker is not a doc-sync task.
    observability = result.get("retrieval_policy_observability") or {}
    assert observability.get("selected") == "general"
    query_profile = result.get("query_profile") or {}
    assert query_profile.get("doc_sync") is False


def test_chinese_concept_query_reaches_source_file(tmp_path: Path) -> None:
    root = _seed_fixture(tmp_path)
    result = _plan_quick(root, "会话状态机在哪里实现")

    paths = _candidate_paths(result)
    assert "crates/domain/src/turn.rs" in paths, paths
    # The skill noise file must not dominate a code-locator question.
    skill_rank = next(
        (i for i, p in enumerate(paths) if ".agents/skills/" in p), None
    )
    turn_rank = paths.index("crates/domain/src/turn.rs")
    assert skill_rank is None or turn_rank < skill_rank
    assert result.get("retrieval_policy_profile") == "general"


def test_chinese_documentation_question_stays_on_docs_route(tmp_path: Path) -> None:
    root = _seed_fixture(tmp_path)
    result = _plan_quick(root, "文档通道如何加载章节")

    assert result.get("retrieval_policy_profile") == "doc_intent"
    paths = _candidate_paths(result)
    assert any(p.endswith(".md") for p in paths)


def test_chinese_question_with_english_symbol_hits_symbol_file(tmp_path: Path) -> None:
    root = _seed_fixture(tmp_path)
    result = _plan_quick(root, "SseStream 在哪里定义")

    assert result.get("retrieval_policy_profile") == "general"
    paths = _candidate_paths(result)
    assert "crates/model-provider/src/sse/stream.rs" in paths, paths


def test_english_locator_query_still_finds_turn_file(tmp_path: Path) -> None:
    root = _seed_fixture(tmp_path)
    result = _plan_quick(root, "where is turn state machine implemented")

    assert result.get("retrieval_policy_profile") == "general"
    paths = _candidate_paths(result)
    assert "crates/domain/src/turn.rs" in paths, paths
