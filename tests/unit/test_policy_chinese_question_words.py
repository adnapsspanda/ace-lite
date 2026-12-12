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

  * `code_intent` outranks question words by design. `文件` is a code word, so
    "哪个文件定义了阶段门" correctly stays `general`. Note `目录` is deliberately
    *not* in the code markers: as a bare substring it vetoed every Chinese docs
    question that named a directory ("每个阶段哪些目录被允许存在" fell to `general`
    despite the strong markers 哪些/阶段). That is the same probe/measure lesson
    as the English `lib.rs` case, except there the marker was a filename.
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
        "哪个文件定义了阶段门",
    ),
)
def test_chinese_code_words_outrank_the_question_word(query: str) -> None:
    """`文件` is a code-intent word and must keep winning.

    This is designed behaviour, not a miss: the same question with a neutral
    synonym routes to docs, which proves the guard -- not a missing marker --
    is what decides. `目录` was removed from the code markers (see module
    docstring); a question about what a directory is *for* is a docs question.
    """
    assert QueryFlags.from_query(query).code_intent is True
    assert _route(query) == "general"


def test_chinese_directory_question_routes_to_docs() -> None:
    """Named in the measured double-block case.

    "每个阶段哪些目录被允许存在" carries both a strong marker (哪些) and a
    doc-sync marker (阶段), yet fell to general because the substring 目录
    tripped code_intent. With 目录 out of the code markers it routes to docs,
    while a genuine locator question about a file stays general.
    """
    assert _route("每个阶段哪些目录被允许存在") == "doc_intent"
    assert _route("哪个文件定义了阶段门") == "general"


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
