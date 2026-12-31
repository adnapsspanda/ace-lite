from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "rebuild_freeze_4e80ac2.sh"
EXPECTED_SHA256 = "957ab32d24b10dc9f07fa280459123e554b8abcb42779850f50505ff12c4073d"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("git") is None,
    reason="rebuild check needs bash and git",
)


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(SCRIPT), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def test_rebuild_freeze_archive_check_verifies_expected_sha256(tmp_path: Path) -> None:
    result = _run("--check", "--root", str(REPO_ROOT), "--out-dir", str(tmp_path / "out"))

    assert result.returncode == 0, result.stdout + result.stderr
    assert EXPECTED_SHA256 in result.stdout
    assert "VERDICT:" in result.stdout


def test_rebuild_freeze_archive_check_fails_without_frozen_commit(tmp_path: Path) -> None:
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)

    result = _run("--check", "--root", str(tmp_path), "--out-dir", str(tmp_path / "out"))

    assert result.returncode == 1
    assert "is not present" in result.stderr
    assert "freeze/p1-recall-4e80ac2" in result.stderr


def test_rebuild_freeze_archive_check_rejects_non_repository(tmp_path: Path) -> None:
    result = _run("--check", "--root", str(tmp_path), "--out-dir", str(tmp_path / "out"))

    assert result.returncode == 1
    assert "is not a git repository" in result.stderr
