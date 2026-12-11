"""Chinese what/which question words are documentation markers too.

The English table gained `what ` / `which ` and the frozen set went 16/20 -> 18/20.
The Chinese half of the same table had `如何` / `怎么` / `怎样` (how) and `为什么` /
`为何` / `为啥` (why) but nothing for what/which, so the identical defect existed on
the other language:

    文档通道如何加载章节      -> doc_intent   (how: marker present)
    工作区里有什么 crate      -> general      (what: marker missing)
    哪些限制在每个阶段被允许  -> general      (which: marker missing)

Every metric missed it because **the frozen case set contains no Chinese query** --
Chinese appears only inside section anchors such as "3. 依赖方向". These tests are
therefore the only thing pinning the behaviour.

Two guards must keep winning, and both are asserted below:

  * `code_intent` outranks question words by design. `目录` and `文件` are code
    words, so "哪些目录...被允许存在" correctly stays `general`. That is the same
    designed behaviour as `lib.rs` pulling an English question to `general`.
  * bugfix and definition-lookup questions keep their routes.

`什么` is a substring of `为什么`, so the why-family is asserted explicitly: if the
new markers were matched carelessly, why-questions would be affected too.
"""

from __future__ import annotations

import pytest

from ace_lite.index_stage.policy import resolve_retrieval_policy
from ace_lite.plan_quick_strategies_shared import QueryFlags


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
        # These carry no other marker from the table, so they route to docs
        # only because of the new words. Without the markers every one of them
        # falls to `general` (verified by reverting policy.py).
        "工作区里有什么 crate",
        "哪些东西被允许",
        "什么在启动时被加载",
        "哪些参数控制缓存",
        "什么决定重试次数",
        "哪些约束是强制的",
    ),
)
def test_chinese_what_and_which_route_to_docs(query: str) -> None:
    assert _route(query) == "doc_intent", query


@pytest.mark.parametrize(
    "query",
    (
        # These already routed to docs through an unrelated marker (流程 /
        # 阶段), so they are guards against an over-eager change, not evidence
        # that the new markers work.
        "检索流程是什么",
        "哪一个阶段负责校验布局",
    ),
)
def test_chinese_queries_with_other_markers_still_route_to_docs(query: str) -> None:
    assert _route(query) == "doc_intent", query


@pytest.mark.parametrize(
    "query",
    (
        "文档通道如何加载章节",
        "检索机制怎么工作",
        "为什么核心 crate 这样命名",
    ),
)
def test_chinese_how_and_why_still_route_to_docs(query: str) -> None:
    """`什么` is a substring of `为什么`; the why-family must not change."""
    assert _route(query) == "doc_intent", query


@pytest.mark.parametrize(
    "query",
    (
        "哪些目录在每个阶段被允许存在",
        "哪个文件定义了阶段门",
    ),
)
def test_chinese_code_words_outrank_the_question_word(query: str) -> None:
    """`目录` / `文件` are code-intent words and must keep winning.

    This is designed behaviour, not a miss: the same question with a neutral
    synonym routes to docs, which proves the guard -- not a missing marker --
    is what decides.
    """
    assert QueryFlags.from_query(query).code_intent is True
    assert _route(query) == "general"


def test_chinese_guard_contrast_pair() -> None:
    """Swapping the code word for a neutral one flips the route."""
    assert _route("哪些目录在每个阶段被允许存在") == "general"
    assert _route("哪些限制在每个阶段被允许存在") == "doc_intent"


@pytest.mark.parametrize(
    "query",
    (
        "哪个类在哪里定义了会话存储",
        "哪些函数在哪儿实现了审批校验",
    ),
)
def test_chinese_locator_questions_are_not_diverted(query: str) -> None:
    assert _route(query) != "doc_intent", query


@pytest.mark.parametrize(
    "query",
    (
        "哪个环节报错了导致请求失败",
        "哪些地方会崩溃需要修复",
    ),
)
def test_chinese_bugfix_questions_are_not_diverted(query: str) -> None:
    assert _route(query) == "bugfix_test", query
