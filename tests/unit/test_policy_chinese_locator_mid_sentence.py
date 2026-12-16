"""Chinese locator words must work mid-sentence, not only at the start.

The measured defect (dsh-rust verification, 2026-12):

    会话状态机在哪里实现   -> doc_intent   (wrong: top-8 were all skill .md files)
    where is turn state machine implemented -> general (ok)

Three signals combined to divert the Chinese query:

  * `doc_sync` hits the secondary marker "state"/"状态" inside "状态机";
  * `where_lookup` only recognised Chinese locators via `startswith("在哪")`,
    but 在哪里 sat in the middle of the sentence;
  * `is_definition_lookup` needs a code entity word (类/函数/方法/...) and
    "状态机" is not one, so that guard did not fire either.

The fix recognises Chinese locator words anywhere in the query. These tests pin
the exact symptom and the guards that must keep winning (docs how/why questions,
definition lookups, bugfix questions).
"""

from __future__ import annotations

import pytest

from ace_lite.index_stage.policy import resolve_retrieval_policy


def _route(query: str) -> str:
    return str(
        resolve_retrieval_policy(
            query=query,
            retrieval_policy="auto",
            policy_version="v1",
            cochange_enabled=False,
            embedding_enabled=True,
        )["name"]
    )


@pytest.mark.parametrize(
    "query",
    (
        "会话状态机在哪里实现",
        "状态机在哪里实现",
        "会话存储在哪里定义",
        "审批逻辑在哪儿实现",
        "SseStream 在哪里定义",
    ),
)
def test_chinese_locator_mid_sentence_stays_on_code_route(query: str) -> None:
    assert _route(query) == "general", query


@pytest.mark.parametrize(
    "query",
    (
        "会话状态机是如何工作的",
        "文档通道在哪里加载章节",
        "检索机制怎么工作",
        "为什么核心 crate 这样命名",
    ),
)
def test_docs_questions_are_not_diverted_by_locator_fix(query: str) -> None:
    # None of these contains a source-code locator; they must keep routing to
    # docs. "文档通道在哪里加载章节" is the deliberate edge: the locator refers
    # to a documentation section, and the primary doc marker 文档 keeps it on
    # the docs route even though 在哪里 was added as a locator word.
    assert _route(query) == "doc_intent", query
