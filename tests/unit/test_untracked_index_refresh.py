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


def test_degraded_detection_is_reported_for_non_git_directory(tmp_path: Path) -> None:
    """No git worktree: say the index may be missing untracked files."""

    _write(tmp_path / "core_mod.py", "def core_helper():\n    return 1\n")
    _payload, info = _refresh(tmp_path)
    assert info["mode"] == "full_build"  # no cache yet

    _write(tmp_path / "late_untracked.py", "def late_canary():\n    return 8\n")
    _payload, info = _refresh(tmp_path)

    assert info["mode"] == "cache_only"
    assert info["untracked_visibility"] == "unknown"
    assert info["untracked_issue"] == index_cache.NOT_A_GIT_REPOSITORY
    assert "may not include untracked files" in info["untracked_warning"]


def test_degraded_detection_is_reported_when_git_binary_is_missing(
    tmp_path: Path, monkeypatch
) -> None:
    _init_repo(tmp_path)
    _refresh(tmp_path)

    class _NoGit:
        @staticmethod
        def which(_name: str) -> None:
            return None

    monkeypatch.setattr(index_cache, "shutil", _NoGit)

    _write(tmp_path / "late_untracked.py", "def late_canary():\n    return 9\n")
    _payload, info = _refresh(tmp_path)

    assert info["untracked_visibility"] == "unknown"
    assert info["untracked_issue"] == index_cache.GIT_UNAVAILABLE
    assert "git is not available" in info["untracked_warning"]


def test_degraded_detection_is_reported_when_git_status_fails(
    tmp_path: Path, monkeypatch
) -> None:
    _init_repo(tmp_path)
    _refresh(tmp_path)

    real_run = index_cache.run_capture_output

    def failing_run(args, **kwargs):  # type: ignore[no-untyped-def]
        if list(args)[:2] == ["git", "status"]:
            return 128, "", "fatal: unable to read tree", False
        return real_run(args, **kwargs)

    monkeypatch.setattr(index_cache, "run_capture_output", failing_run)

    _payload, info = _refresh(tmp_path)

    assert info["untracked_visibility"] == "unknown"
    assert info["untracked_issue"] == index_cache.GIT_STATUS_FAILED
    assert "git status failed" in info["untracked_warning"]


def test_cli_prints_added_and_pruned_counts(tmp_path: Path) -> None:
    from click.testing import CliRunner

    from ace_lite.cli import cli

    _init_repo(tmp_path)
    runner = CliRunner()
    first = runner.invoke(cli, ["index", "--root", str(tmp_path)])
    assert first.exit_code == 0, first.output

    _write(tmp_path / "fresh_dir" / "mod_1.py", "def cli_canary_one():\n    return 10\n")
    _write(tmp_path / "fresh_dir" / "mod_2.py", "def cli_canary_two():\n    return 11\n")
    second = runner.invoke(cli, ["index", "--root", str(tmp_path)])
    assert second.exit_code == 0, second.output

    # Human-readable line, not only the JSON envelope.
    assert "Index refresh: incremental_update" in second.output
    assert "added=2" in second.output
    assert "pruned=0" in second.output

    (tmp_path / "fresh_dir" / "mod_1.py").unlink()
    third = runner.invoke(cli, ["index", "--root", str(tmp_path)])
    assert third.exit_code == 0, third.output
    assert "pruned=1" in third.output


def test_cli_warns_when_untracked_coverage_is_unknown(tmp_path: Path) -> None:
    from click.testing import CliRunner

    from ace_lite.cli import cli

    _write(tmp_path / "core_mod.py", "def core_helper():\n    return 1\n")
    runner = CliRunner()
    assert runner.invoke(cli, ["index", "--root", str(tmp_path)]).exit_code == 0
    second = runner.invoke(cli, ["index", "--root", str(tmp_path)])

    assert second.exit_code == 0
    assert "WARNING: index may not include untracked files" in second.output
    assert "not a git worktree" in second.output


def test_tracked_rename_reports_one_add_and_one_prune(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _write(tmp_path / "pkg" / "before_name.py", "def rename_canary():\n    return 12\n")
    _git(tmp_path, "add", "pkg/before_name.py")
    _git(tmp_path, "commit", "-qm", "add")
    _refresh(tmp_path)

    _git(tmp_path, "mv", "pkg/before_name.py", "pkg/after_name.py")

    payload, info = _refresh(tmp_path)

    indexed = _indexed_files(payload)
    assert "pkg/after_name.py" in indexed
    assert "pkg/before_name.py" not in indexed
    # git reports the rename as one row carrying both paths; it must not be
    # counted twice on either side.
    assert info["added_files"] == 1
    assert info.get("pruned_files") == 1


def test_same_path_delete_and_recreate_counts_once(tmp_path: Path) -> None:
    _init_repo(tmp_path)
    _write(tmp_path / "pkg" / "reused.py", "def first_version():\n    return 13\n")
    payload, _info = _refresh(tmp_path)
    first_sha = payload["files"]["pkg/reused.py"]["sha256"]

    (tmp_path / "pkg" / "reused.py").unlink()
    _write(tmp_path / "pkg" / "reused.py", "def second_version():\n    return 14\n")

    payload, info = _refresh(tmp_path)

    entry = payload["files"]["pkg/reused.py"]
    assert entry["sha256"] != first_sha
    assert "second_version" in {item["name"] for item in entry["functions"]}
    # Same path deleted and recreated: neither added nor pruned, exactly one
    # changed file, and the content is the new one.
    assert info.get("added_files", 0) == 0
    assert info.get("pruned_files", 0) == 0
    assert info["changed_files"] == 1
    assert payload["file_count"] == len(payload["files"])


def test_oversized_file_ceiling_defaults_to_five_megabytes(monkeypatch) -> None:
    from ace_lite import indexer

    monkeypatch.delenv("ACE_LITE_INDEX_MAX_FILE_BYTES", raising=False)
    assert indexer.index_max_file_bytes() == 5 * 1024 * 1024
    monkeypatch.setenv("ACE_LITE_INDEX_MAX_FILE_BYTES", "0")
    assert indexer.index_max_file_bytes() == 0
    monkeypatch.setenv("ACE_LITE_INDEX_MAX_FILE_BYTES", "not-a-number")
    assert indexer.index_max_file_bytes() == 5 * 1024 * 1024


def test_oversized_untracked_file_is_skipped_on_refresh(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("ACE_LITE_INDEX_MAX_FILE_BYTES", "200")
    _init_repo(tmp_path)
    _refresh(tmp_path)

    body = "def big():\n" + "# pad\n" * 200
    _write(tmp_path / "huge_generated.py", body)

    payload, info = _refresh(tmp_path)

    assert "huge_generated.py" not in _indexed_files(payload)
    summary = payload["skipped_oversized"]
    assert summary["count"] == 1
    assert summary["bytes"] == len(body.encode("utf-8"))
    assert summary["paths"] == ["huge_generated.py"]
    assert summary["paths_truncated"] is False
    assert payload["max_file_bytes"] == 200
    # A file the ceiling refuses is not "added" -- it never reached the index.
    assert info.get("added_files") is None
    assert info["skipped_oversized"]["count"] == 1


def test_oversized_skip_is_bounded_and_counted_in_full(tmp_path: Path, monkeypatch) -> None:
    from ace_lite import indexer

    monkeypatch.setenv("ACE_LITE_INDEX_MAX_FILE_BYTES", "200")
    _write(tmp_path / "small.py", "def small():\n    return 1\n")
    for idx in range(12):
        _write(tmp_path / f"huge_{idx:02d}.py", "def big():\n" + "# pad\n" * 200)

    payload = indexer.build_index(tmp_path, languages=["python"])

    summary = payload["skipped_oversized"]
    assert summary["count"] == 12
    assert summary["bytes"] == 12 * len(("def big():\n" + "# pad\n" * 200).encode("utf-8"))
    assert len(summary["paths"]) == indexer.SKIPPED_OVERSIZED_SAMPLE_LIMIT == 10
    assert summary["paths_truncated"] is True


def test_oversized_file_is_skipped_on_full_build(tmp_path: Path, monkeypatch) -> None:
    from ace_lite import indexer

    monkeypatch.setenv("ACE_LITE_INDEX_MAX_FILE_BYTES", "200")
    _write(tmp_path / "small.py", "def small():\n    return 1\n")
    _write(tmp_path / "huge_generated.py", "def big():\n" + "# pad\n" * 200)

    payload = indexer.build_index(tmp_path, languages=["python"])

    assert _indexed_files(payload) == {"small.py"}
    assert payload["skipped_oversized"]["count"] == 1


def test_zero_ceiling_indexes_oversized_file_again(tmp_path: Path, monkeypatch) -> None:
    from ace_lite import indexer

    monkeypatch.setenv("ACE_LITE_INDEX_MAX_FILE_BYTES", "0")
    _write(tmp_path / "huge_generated.py", "def big():\n" + "# pad\n" * 200)

    payload = indexer.build_index(tmp_path, languages=["python"])

    assert _indexed_files(payload) == {"huge_generated.py"}
    assert payload["skipped_oversized"] == {
        "count": 0,
        "bytes": 0,
        "paths": [],
        "paths_truncated": False,
    }


def test_cli_summary_reports_skipped_oversized(tmp_path: Path, monkeypatch) -> None:
    from click.testing import CliRunner

    from ace_lite.cli import cli

    monkeypatch.setenv("ACE_LITE_INDEX_MAX_FILE_BYTES", "200")
    _write(tmp_path / "small.py", "def small():\n    return 1\n")
    body = "def big():\n" + "# pad\n" * 200
    _write(tmp_path / "huge_generated.py", body)
    kib = len(body.encode("utf-8")) / 1024

    result = CliRunner().invoke(cli, ["index", "--root", str(tmp_path)])

    assert result.exit_code == 0, result.output
    summary_line = [line for line in result.stderr.splitlines() if line.startswith("Index refresh:")]
    assert summary_line, result.stderr
    assert f"skipped_oversized=1 ({kib:.1f} KB)" in summary_line[0]
    assert f"WARNING: skipped 1 file(s) / {kib:.1f} KB above the 200 B size ceiling" in result.stderr
    assert "refused: huge_generated.py" in result.stderr
    # stdout stays a single clean JSON document.
    import json

    json.loads(result.stdout)


def test_lowered_size_ceiling_evicts_already_indexed_file(
    tmp_path: Path, monkeypatch
) -> None:
    monkeypatch.setenv("ACE_LITE_INDEX_MAX_FILE_BYTES", "0")
    _init_repo(tmp_path)
    body = "def big():\n" + "# pad\n" * 200
    _write(tmp_path / "huge_generated.py", body)
    payload, _info = _refresh(tmp_path)
    assert "huge_generated.py" in _indexed_files(payload)

    monkeypatch.setenv("ACE_LITE_INDEX_MAX_FILE_BYTES", "200")
    payload, info = _refresh(tmp_path)

    assert "huge_generated.py" not in _indexed_files(payload)
    assert info["reason"] == "oversized_files_evicted"
    assert info["pruned_files"] == 1
    assert info["skipped_oversized"]["count"] == 1
    assert info["skipped_oversized"]["paths"] == ["huge_generated.py"]
