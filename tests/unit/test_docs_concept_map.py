"""Guards for the docs concept map and CJK tokenisation (plan D4 + M3).

Two things are being protected here.

1. The concept map must stay a map of *concepts*. If someone later pastes a
   frozen question or a test section title into it, the benchmark would start
   measuring whether the map was written from the answer key rather than
   whether retrieval works. The scan below fails in that case.

2. Chinese text has to produce tokens. Before this change the section tokenizer
   was `[a-z0-9_]+`, which yielded nothing for Chinese, so 1033 of 1768 CJK
   sections could not be matched by any query at all.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ace_lite.index_stage.docs_channel_loading import cjk_tokens, token_counts
from ace_lite.index_stage.docs_concept_map import (
    CONCEPT_MAP,
    MAPPING_VERSION,
    expand_query_terms,
    expansion_terms,
)


# --- CJK tokenisation ------------------------------------------------------

def test_chinese_text_produces_tokens() -> None:
    """The regression that started M3: this used to return an empty Counter."""
    counts = token_counts("7. 阶段门：目录何时允许存在")
    assert counts, "Chinese text must yield tokens"
    assert counts["阶段"] >= 1
    assert counts["目录"] >= 1


def test_ascii_tokens_are_unchanged() -> None:
    counts = token_counts("Dependency direction between crates")
    assert counts["dependency"] == 1
    assert counts["crates"] == 1


def test_mixed_text_keeps_both_sides() -> None:
    counts = token_counts("依赖方向 dependency direction")
    assert counts["dependency"] == 1
    assert counts["依赖"] >= 1


def test_short_chinese_run_is_kept_whole() -> None:
    counts = token_counts("阶段")
    assert counts["阶段"] >= 1


def test_single_character_run_is_kept() -> None:
    assert cjk_tokens("门") == ["门"]


def test_cjk_tokens_are_bigrams_plus_whole_run() -> None:
    tokens = cjk_tokens("依赖方向")
    assert "依赖" in tokens
    assert "赖方" in tokens
    assert "方向" in tokens
    assert "依赖方向" in tokens


def test_empty_input_is_safe() -> None:
    assert token_counts("").total() == 0
    assert cjk_tokens("") == []


def test_chinese_query_terms_include_content_words() -> None:
    """Query-side CJK: the ASCII tokenizer alone yields nothing for Chinese.

    Locks the narrow trigger (only when the ASCII pass found no tokens). The
    counter-case matters as much as the positive: a query that already has
    ASCII terms must not gain CJK bigrams, because appending them diluted a
    working Chinese query on the frozen set (zh 3/5 -> 2/5).
    """
    from ace_lite.index_stage.terms import extract_terms

    terms = [str(t) for t in extract_terms(query="文档通道如何加载章节", memory_stage={})]
    for expected in ("文档", "通道", "加载", "章节"):
        assert expected in terms, f"{expected!r} missing from {terms}"
    assert "workflow" in terms  # scaffold expansion still present

    mixed = [str(t) for t in extract_terms(query="工作区里有什么 crate", memory_stage={})]
    assert "工作" not in mixed
    assert "crate" in mixed


# --- concept map shape -----------------------------------------------------

def test_mapping_version_is_declared() -> None:
    """The version participates in the cache key, so it must exist."""
    assert MAPPING_VERSION and isinstance(MAPPING_VERSION, str)


def test_every_entry_records_provenance() -> None:
    allowed = {"generic", "repo"}
    for source, targets, provenance in CONCEPT_MAP:
        assert provenance in allowed, f"{source}: bad provenance {provenance!r}"
        assert source, "empty source concept"
        assert targets, f"{source}: no target concepts"


def test_source_concepts_are_single_words() -> None:
    """A multi-word source would be a phrase, i.e. an answer smuggled in."""
    for source, _targets, _provenance in CONCEPT_MAP:
        assert " " not in source, f"multi-word source concept: {source!r}"


def test_no_duplicate_source_concepts() -> None:
    sources = [source for source, _t, _p in CONCEPT_MAP]
    duplicates = {s for s in sources if sources.count(s) > 1}
    assert not duplicates, f"duplicate sources: {sorted(duplicates)}"


# --- the D4 guard: no frozen question text in the map ----------------------

# Words that only appear when someone copies a benchmark question or a test
# section title into the map. The map may contain "rules" or "directory" as a
# *concept*; it must not contain these longer fragments.
FORBIDDEN_FRAGMENTS: tuple[str, ...] = (
    # frozen question fragments
    "why can the core crate not be named core",
    "what package name is used instead",
    "which directory is allowed to exist at each stage",
    "what crates exist in the workspace",
    "which dependency directions between crates are allowed",
    "what are the rules for lib.rs",
    "how does the jsonl event store decide",
    "which function builds the digest",
    "how is the mcp child process killed",
    "what counts as grade b reuse",
    "how is the web api authenticated",
    # test section titles copied verbatim
    "7. 阶段门：目录何时允许存在",
    "2.2 B 档（语义样本）的判定标准",
    "2. 认证方式（决策 D1）",
    "1.1 `core` 不能作为 crate 名",
    # case identifiers
    "doc-stage-gate",
    "doc-dependency-direction",
    "doc-crate-inventory",
    "core-crate-naming",
    "v2-reuse-grade-b",
)


def test_concept_map_contains_no_frozen_question_text() -> None:
    """D4: the map must be concepts, not answers.

    Reads the file as text rather than the imported tuple, so a violation is
    caught even if it is added after import (and so the guard cannot be
    defeated by a stale module-level snapshot).
    """
    source_path = (
        Path(__file__).resolve().parents[2]
        / "src"
        / "ace_lite"
        / "index_stage"
        / "docs_concept_map.py"
    )
    blob = source_path.read_text(encoding="utf-8").lower()
    hits = [fragment for fragment in FORBIDDEN_FRAGMENTS if fragment.lower() in blob]
    assert not hits, (
        "concept map contains frozen benchmark text, which would make the "
        f"evaluation measure the answer key: {hits}"
    )


def test_concept_map_source_is_not_written_from_a_case_id() -> None:
    for source, _targets, _provenance in CONCEPT_MAP:
        assert not source.startswith("v2-"), source
        assert "-" not in source, f"case-id-like source: {source!r}"


# --- expansion behaviour ---------------------------------------------------

def test_expansion_appends_mapped_concepts() -> None:
    expanded, applied = expand_query_terms(["stage", "directory"])
    assert applied["stage"] == ("阶段",)
    assert "阶段" in expanded
    assert "目录" in expanded
    # Originals are preserved.
    assert "stage" in expanded and "directory" in expanded


def test_expansion_is_empty_for_code_questions() -> None:
    """The guard rail the ablation measured: code questions do not expand."""
    code_terms = ["function", "builds", "digest", "subagent", "delegation"]
    expanded, applied = expand_query_terms(code_terms)
    assert applied == {}
    assert expanded == code_terms


def test_unknown_term_expands_to_nothing() -> None:
    assert expansion_terms("zzzznotaconcept") == ()


def test_expansion_respects_the_per_term_cap() -> None:
    # "allowed" maps to several targets; the cap must be honoured.
    _expanded, applied = expand_query_terms(["allowed"], extra_per_term=1)
    assert len(applied["allowed"]) == 1


def test_expansion_does_not_duplicate_existing_terms() -> None:
    expanded, _applied = expand_query_terms(["stage", "阶段"])
    assert expanded.count("阶段") == 1
