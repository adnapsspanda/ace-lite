"""Naming a file in the query must strongly favour that file.

The reference case: query "check-layout Stage crate allowed directory", target
``scripts/check-layout.ps1``, which ranked 7th behind six .rs files that merely
shared the words "crate"/"stage".

Two traps this pins down, both of which silently produced a no-op first version:

* whitespace tokenisation splits "check-layout" into "check" and "layout", so the
  filename never exists as a token and cannot be matched exactly;
* the default plan_quick path passes ``lexical_boost_per_hit=0.0``, so any boost
  scaled by that knob evaluates to zero exactly where it is needed.
"""

from __future__ import annotations

import re

import pytest

from ace_lite.plan_quick import _exact_filename_boost, score_plan_quick_rows

_FILENAME_LIKE_RE = re.compile(r"[A-Za-z0-9]+(?:[-_.][A-Za-z0-9]+)+")


def _normalize_filename_token(token: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(token or "").lower())


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ("check-layout Stage crate", {"checklayout"}),
        ("fix entry.rs now", {"entryrs"}),
        ("update check_layout()", {"checklayout"}),
        ("no dotted names here", set()),
    ],
)
def test_filename_like_names_are_recovered_from_the_raw_query(
    query: str, expected: set[str]
) -> None:
    """Hyphenated names must survive tokenisation as whole names."""

    found = {_normalize_filename_token(m) for m in _FILENAME_LIKE_RE.findall(query)}
    assert found == expected


@pytest.mark.parametrize(
    "path", ["scripts/check-layout.ps1", "tools/check_layout.py", "./check-layout"]
)
def test_variants_of_the_same_name_all_match(path: str) -> None:
    boost = _exact_filename_boost(path=path, stem_tokens={"checklayout"})
    assert boost > 0.0


def test_unrelated_file_gets_no_filename_boost() -> None:
    assert _exact_filename_boost(path="crates/cli/src/entry.rs", stem_tokens={"checklayout"}) == 0.0


def test_exact_filename_beats_conceptual_overlap_with_zero_lexical_boost() -> None:
    """The regression that made the first fix a no-op: boost must not scale to zero."""

    rows = score_plan_quick_rows(
        query="check-layout Stage crate allowed directory",
        rows=[
            {
                "path": "crates/tools/src/controlled_exec.rs",
                "module": "crates.tools.src.controlled_exec",
                "language": "rust",
                "score": 9.4,
            },
            {
                "path": "scripts/check-layout.ps1",
                "module": "scripts.check-layout",
                "language": "powershell",
                "score": 8.7,
            },
        ],
        lexical_boost_per_hit=0.0,
    )

    assert rows[0].path == "scripts/check-layout.ps1", (
        "the named file must outrank a better-scored file when the query names it"
    )
    assert rows[0].lexical_boost > 0.0


def test_filename_boost_does_not_fire_on_partial_name_matches() -> None:
    """Only an exact stem counts; "check" alone must not promote check-layout."""

    rows = score_plan_quick_rows(
        query="check the crate layout",
        rows=[
            {
                "path": "crates/tools/src/controlled_exec.rs",
                "module": "crates.tools.src.controlled_exec",
                "language": "rust",
                "score": 9.4,
            },
            {
                "path": "scripts/check-layout.ps1",
                "module": "scripts.check-layout",
                "language": "powershell",
                "score": 8.7,
            },
        ],
        lexical_boost_per_hit=0.0,
    )

    assert rows[0].path == "crates/tools/src/controlled_exec.rs"