"""The indexer must honour `.gitignore`, not just `.aceignore`.

Why this matters: before this change the only way to keep generated output out of
the index was to duplicate every path from `.gitignore` into `.aceignore`. In the
reporting repository that meant hand-writing `/data/ /target/ /dist/ /.scratch/
/context-map/` while git already knew all of them, and until someone did, six of
eight candidates for a query were one-off scratch scripts.

Two behaviours are pinned here: the patterns actually exclude files, and editing
either ignore file invalidates the index cache (an ignored invalidator would serve
a stale index that still contains the excluded paths).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ace_lite import index_cache
from ace_lite.indexer import (
    IGNORE_FILENAMES,
    _load_ignore_patterns,
    _load_aceignore_patterns,
    build_index,
)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_ignore_filenames_order_puts_aceignore_last() -> None:
    """`.aceignore` must be applied last so it can re-include gitignored paths."""

    assert IGNORE_FILENAMES[-1] == ".aceignore"
    assert ".gitignore" in IGNORE_FILENAMES


def test_gitignore_patterns_are_loaded(tmp_path: Path) -> None:
    _write(tmp_path / ".gitignore", "target/\n# a comment\n\nscratch/*.py\n")

    patterns = _load_ignore_patterns(root_path=tmp_path)

    assert "target/" in patterns
    assert "scratch/*.py" in patterns
    assert "# a comment" not in patterns


def test_aceignore_still_works_and_wins(tmp_path: Path) -> None:
    _write(tmp_path / ".gitignore", "target/\n")
    _write(tmp_path / ".aceignore", "!target/keep.py\n")

    patterns = _load_ignore_patterns(root_path=tmp_path)

    # `.aceignore` is applied after `.gitignore`, so its negation wins.
    assert patterns[-1] == "!target/keep.py"
    assert _load_aceignore_patterns(root_path=tmp_path) == patterns


def test_build_index_excludes_gitignored_paths(tmp_path: Path) -> None:
    _write(tmp_path / ".gitignore", "scratch/\n")
    _write(tmp_path / "pkg" / "mod.py", "class Kept:\n    pass\n")
    _write(tmp_path / "scratch" / "throwaway.py", "class Dropped:\n    pass\n")

    index = build_index(tmp_path, languages=["python"])

    files = index["files"]
    assert "pkg/mod.py" in files
    assert "scratch/throwaway.py" not in files


def test_gitignore_change_invalidates_the_index_cache(tmp_path: Path) -> None:
    cache_path = tmp_path / "context-map" / "index.json"
    _write(tmp_path / "pkg" / "mod.py", "class Kept:\n    pass\n")
    _write(tmp_path / ".gitignore", "scratch/\n")

    first_payload, first_info = index_cache.build_or_refresh_index(
        root_dir=tmp_path,
        cache_path=cache_path,
        languages=["python"],
        incremental=True,
    )
    assert first_info["mode"] == "full_build"

    # Nothing changed: the cached index must be reused.
    _, second_info = index_cache.build_or_refresh_index(
        root_dir=tmp_path,
        cache_path=cache_path,
        languages=["python"],
        incremental=True,
    )
    assert second_info["mode"] == "cache_only"

    # Editing .gitignore changes what should be indexed, so the cache must rebuild.
    _write(tmp_path / ".gitignore", "scratch/\npkg/\n")

    changed = index_cache._aceignore_state_changed(cache=first_payload, root_dir=tmp_path)
    assert changed is True, ".gitignore edit did not invalidate the ignore fingerprint"


def test_aceignore_change_still_invalidates_the_index_cache(tmp_path: Path) -> None:
    _write(tmp_path / "pkg" / "mod.py", "class Kept:\n    pass\n")
    _write(tmp_path / ".aceignore", "scratch/\n")

    payload, _ = index_cache.build_or_refresh_index(
        root_dir=tmp_path,
        cache_path=tmp_path / "context-map" / "index.json",
        languages=["python"],
        incremental=True,
    )
    assert index_cache._aceignore_state_changed(cache=payload, root_dir=tmp_path) is False

    _write(tmp_path / ".aceignore", "scratch/\npkg/\n")
    assert index_cache._aceignore_state_changed(cache=payload, root_dir=tmp_path) is True


def test_unchanged_ignore_files_do_not_invalidate(tmp_path: Path) -> None:
    _write(tmp_path / "pkg" / "mod.py", "class Kept:\n    pass\n")
    _write(tmp_path / ".gitignore", "scratch/\n")

    payload, _ = index_cache.build_or_refresh_index(
        root_dir=tmp_path,
        cache_path=tmp_path / "context-map" / "index.json",
        languages=["python"],
        incremental=True,
    )

    assert index_cache._aceignore_state_changed(cache=payload, root_dir=tmp_path) is False