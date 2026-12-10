"""Doc-intent queries must be able to return a document as the answer.

Two independent failures stacked up here, both measured on the reference case
"why can the core crate not be named core and what package name is used instead":

1. ``docs_channel_hints`` built ``path_scores`` only from paths mentioned *inside*
   documents. A document that IS the answer mentions no path to itself, so it never
   entered any hint table -- even with docs_weight at 1.35 the channel could only
   ever surface code referenced by docs, never a doc.

2. ``plan_quick`` truncated candidates by score alone. The answer doc ranked 89th of
   596 globally, so it was cut before ranking was even consulted. Scoring the doc
   subset separately puts the same doc 2nd of 284 -- it was never irrelevant, it was
   drowned by source files sharing the query's generic words.

Both are covered below, because fixing either alone changes nothing observable.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ace_lite.index_stage.docs_channel_hints import extract_code_hints
from ace_lite.plan_quick import (
    _best_doc_path_from_doc_pool,
    _is_doc_row,
    score_plan_quick_rows,
)


def _hints(evidence: list[dict]) -> dict:
    return extract_code_hints(
        evidence=evidence,
        query_tokens=["core", "crate"],
        path_hint_re=__import__("re").compile(r"(?:^|\s)([\w./-]+\.(?:py|md|rs))"),
        module_hint_re=__import__("re").compile(r"`([a-z_][a-z0-9_.]*)`"),
        symbol_hint_re=__import__("re").compile(r"\b([A-Za-z_][A-Za-z0-9_]{2,})\b"),
        normalize_path=lambda value: str(value or "").strip(),
        normalize_module=lambda value: str(value or "").strip(),
        normalize_symbol=lambda value: str(value or "").strip(),
        normalize_score_table=lambda table: [
            {"value": key, "score": score}
            for key, score in sorted(table.items(), key=lambda kv: (-kv[1], kv[0]))
        ],
        extract_code_fence_values=lambda blob: [],
    )


def test_document_itself_is_a_path_signal() -> None:
    """The doc that answers the query must appear in its own hint table."""

    hints = _hints(
        [
            {
                "path": "docs/directory-conventions.md",
                "heading": "1.1 core 不能作为 crate 名",
                "heading_path": "规范 > 1.1",
                "snippet": "core cannot be used as a crate name",
                "score": 28.0,
                "body": "See docs/other-header.md for background.",
            }
        ]
    )

    doc_paths = [row["value"] for row in hints["doc_path_scores"]]
    assert "docs/directory-conventions.md" in doc_paths

    # And it stays distinguishable from files merely *mentioned* by the doc.
    mentioned = [row["value"] for row in hints["path_scores"]]
    assert "docs/other-header.md" in mentioned


def test_first_ranked_document_wins_its_own_subset() -> None:
    """Ranking docs against docs recovers a doc that pooling buries."""

    files_map = {
        "docs/directory-conventions.md": {
            "language": "markdown",
            "module": "docs.directory-conventions",
            "symbols": [{"name": "core crate naming"}],
            "imports": [],
        },
        "docs/unrelated-roadmap.md": {
            "language": "markdown",
            "module": "docs.unrelated-roadmap",
            "symbols": [{"name": "roadmap"}],
            "imports": [],
        },
        "crates/cli/src/entry.rs": {
            "language": "rust",
            "module": "crates.cli.src.entry",
            "symbols": [],
            "imports": [],
        },
    }

    paths = _best_doc_path_from_doc_pool(
        files_map=files_map,
        terms=["core", "crate", "naming"],
        excluded=set(),
    )

    assert paths, "doc pool produced no candidates"
    assert paths[0] == "docs/directory-conventions.md"
    # Only markdown may be returned; code must never leak into the doc channel.
    assert all(path.endswith(".md") for path in paths)


def test_markdown_rows_are_recognised_as_docs() -> None:
    rows = score_plan_quick_rows(
        query="core crate naming",
        rows=[
            {
                "path": "docs/directory-conventions.md",
                "module": "docs.directory-conventions",
                "language": "markdown",
                "score": 1.0,
            }
        ],
        lexical_boost_per_hit=0.0,
    )
    assert len(rows) == 1
    assert _is_doc_row(rows[0]) is True


def test_code_row_is_not_a_doc_row() -> None:
    rows = score_plan_quick_rows(
        query="core crate naming",
        rows=[
            {
                "path": "crates/cli/src/entry.rs",
                "module": "crates.cli.src.entry",
                "language": "rust",
                "score": 1.0,
            }
        ],
        lexical_boost_per_hit=0.0,
    )
    assert _is_doc_row(rows[0]) is False