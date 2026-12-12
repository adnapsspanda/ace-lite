from __future__ import annotations

from ace_lite.text_tokens import cjk_bigrams, code_tokens, expand_cjk_for_fts


def test_code_tokens_splits_camel_case_and_keeps_original() -> None:
    tokens = code_tokens("getUserById", min_len=2, max_tokens=32)
    assert tokens[0] == "getuserbyid"
    assert "get" in tokens
    assert "user" in tokens
    assert "by" in tokens
    assert "id" in tokens


def test_code_tokens_splits_snake_case_and_keeps_original() -> None:
    tokens = code_tokens("get_user_by_id", min_len=2, max_tokens=32)
    assert tokens[0] == "get_user_by_id"
    assert "get" in tokens
    assert "user" in tokens
    assert "by" in tokens
    assert "id" in tokens


def test_code_tokens_splits_paths() -> None:
    tokens = code_tokens("internal/app/api/shutdown", min_len=2, max_tokens=32)
    assert "internal" in tokens
    assert "app" in tokens
    assert "api" in tokens
    assert "shutdown" in tokens


def test_cjk_bigrams_cover_continuous_runs() -> None:
    assert cjk_bigrams("文档通道如何加载章节") == [
        "文档",
        "档通",
        "通道",
        "道如",
        "如何",
        "何加",
        "加载",
        "载章",
        "章节",
    ]
    assert cjk_bigrams("no chinese english") == []
    assert cjk_bigrams("门") == ["门"]


def test_expand_cjk_for_fts_preserves_original_and_appends_bigrams() -> None:
    expanded = expand_cjk_for_fts("本文档通道如何加载章节")
    assert expanded.startswith("本文档通道如何加载章节 ")
    for bigram in ("文档", "通道", "加载", "章节"):
        assert bigram in expanded.split()
    assert expand_cjk_for_fts("plain english text") == "plain english text"

