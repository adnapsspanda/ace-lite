"""Untracked files must not fall through the index silently.

Round-two measurement on a dev corpus: 200 freshly created untracked files
scored 0/200 in the index, while 50 deleted tracked files were removed cleanly.
The asymmetry came from the incremental refresh path:

* ``git status --porcelain -z`` without ``--untracked-files=all`` collapses a
  brand-new untracked directory into a single ``dir/`` row;
* that row has no indexable suffix, so ``_filter_index_changed_files`` dropped
  it, and ``build_or_refresh_index`` reported ``cache_only`` /
  ``worktree_dirty_no_effective_changes`` -- no error, no warning, no files;
* removing or renaming an *untracked* file produced no ``git status`` row at
  all, so its stale entry kept matching queries after the file was gone.

These tests pin the visible behaviour (index membership plus the refresh
metadata that reports what happened), not the implementation.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

from ace_lite import index_cache

pytestmark = pytest.mark.skipif(
    shutil.which("git") is None, reason="git binary required for worktree refresh tests"
)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", *args],
        cwd=root,
        check=True,
        capture_output=True,
        env={
            "GIT_AUTHOR_NAME": "ace-lite",
            "GIT_AUTHOR_EMAIL": "ace-lite@example.invalid",
            "GIT_COMMITTER_NAME": "ace-lite",
            "GIT_COMMITTER_EMAIL": "ace-lite@example.invalid",
            "PATH": "/usr/bin:/bin:/usr/local/bin",
            "HOME": str(root),
        },
    )


def _init_repo(root: Path) -> None:
    _git(root, "init", "-q")
    _write(root / "core_mod.py", "def core_helper():\n    return 1\n")
    _git(root, "add", "core_mod.py")
    _git(root, "commit", "-qm", "init")


def _refresh(root: Path) -> tuple[dict, dict]:
    cache_path = root / "context-map" / "index.json"
    return index_cache.build_or_refresh_index(
        root_dir=root,
        cache_path=cache_path,
        languages=["python"],
        incremental=True,
    )


def _indexed_files(payload: dict) -> set[str]:
    return set(payload["files"].keys())


def test_new_untracked_directory_is_indexed_on_refresh(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    payload, _info = _refresh(tmp_path)
    assert _indexed_files(payload) == {"core_mod.py"}

    # A fresh untracked directory: git collapses it to a single ``fresh_dir/``
    # row unless the status call asks for every untracked file.
    _write(tmp_path / "fresh_dir" / "mod_1.py", "def canary_one():\n    return 1\n")
    _write(tmp_path / "fresh_dir" / "mod_2.py", "def canary_two():\n    return 2\n")

    payload, info = _refresh(tmp_path)

    assert {
        "core_mod.py",
        "fresh_dir/mod_1.py",
        "fresh_dir/mod_2.py",
    } <= _indexed_files(payload)
    assert info["mode"] == "incremental_update"
    assert info["added_files"] == 2


def test_new_scattered_untracked_files_are_indexed_on_refresh(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _refresh(tmp_path)

    _write(tmp_path / "loose_untracked.py", "def loose_canary():\n    return 3\n")

    payload, info = _refresh(tmp_path)

    assert "loose_untracked.py" in _indexed_files(payload)
    assert info["added_files"] == 1


def test_removed_untracked_file_is_pruned_on_refresh(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _write(tmp_path / "fresh_dir" / "gone_mod.py", "def gone_canary():\n    return 4\n")
    payload, _info = _refresh(tmp_path)
    assert "fresh_dir/gone_mod.py" in _indexed_files(payload)

    (tmp_path / "fresh_dir" / "gone_mod.py").unlink()

    payload, info = _refresh(tmp_path)

    assert "fresh_dir/gone_mod.py" not in _indexed_files(payload)
    assert info.get("pruned_files") == 1
    assert payload["file_count"] == len(payload["files"])


def test_renamed_untracked_file_moves_its_index_entry(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _write(tmp_path / "fresh_dir" / "old_name.py", "def renamed_canary():\n    return 5\n")
    payload, _info = _refresh(tmp_path)
    assert "fresh_dir/old_name.py" in _indexed_files(payload)

    (tmp_path / "fresh_dir" / "old_name.py").rename(tmp_path / "fresh_dir" / "new_name.py")

    payload, info = _refresh(tmp_path)

    indexed = _indexed_files(payload)
    assert "fresh_dir/new_name.py" in indexed
    assert "fresh_dir/old_name.py" not in indexed
    assert info["added_files"] == 1
    assert info.get("pruned_files") == 1


def test_gitignored_untracked_files_stay_out_of_the_index(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _write(tmp_path / ".gitignore", "build/\n")
    _refresh(tmp_path)

    # Build output created after the first build: untracked *and* ignored. It
    # must stay out, which is what keeps widening untracked coverage safe.
    _write(tmp_path / "build" / "gen_mod.py", "def generated_marker():\n    return 6\n")
    _write(tmp_path / "fresh_dir" / "kept_mod.py", "def kept_marker():\n    return 7\n")

    payload, _info = _refresh(tmp_path)

    indexed = _indexed_files(payload)
    assert "fresh_dir/kept_mod.py" in indexed
    assert "build/gen_mod.py" not in indexed
