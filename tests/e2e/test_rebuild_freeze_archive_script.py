from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "scripts" / "rebuild_freeze_4e80ac2.sh"
FROZEN_COMMIT = "4e80ac27e5e435bbcdba5659fa03876613a1a4c4"
EXPECTED_SHA256 = "957ab32d24b10dc9f07fa280459123e554b8abcb42779850f50505ff12c4073d"
SKIPPED_LINE = "SKIPPED: pinned commit 4e80ac2 not present (fetch unavailable)"

pytestmark = pytest.mark.skipif(
    shutil.which("bash") is None or shutil.which("git") is None,
    reason="rebuild check needs bash and git",
)


def _frozen_commit_present() -> bool:
    """Shallow/filtered clones (e.g. a default CI checkout) lack the pinned commit."""
    if shutil.which("git") is None:
        return False
    probe = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "cat-file", "-e", f"{FROZEN_COMMIT}^{{commit}}"],
        capture_output=True,
        text=True,
        check=False,
    )
    return probe.returncode == 0


def _run(*args: str, script: Path = SCRIPT) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["bash", str(script), *args],
        capture_output=True,
        text=True,
        check=False,
    )


def _repo_without_frozen_commit(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    subprocess.run(["git", "init", "-q", str(repo)], check=True)
    return repo


def _script_with_altered_pin(tmp_path: Path) -> Path:
    """The level-2 path only triggers on a byte difference, so force one deliberately."""
    patched = tmp_path / "rebuild_freeze_4e80ac2_forced_level2.sh"
    text = SCRIPT.read_text(encoding="utf-8")
    marker = f'EXPECTED_SHA256="{EXPECTED_SHA256}"'
    assert marker in text
    patched.write_text(
        text.replace(marker, 'EXPECTED_SHA256="0000000000000000000000000000000000000000000000000000000000000000"'),
        encoding="utf-8",
    )
    return patched


requires_frozen_commit = pytest.mark.skipif(
    not _frozen_commit_present(),
    reason="pinned commit 4e80ac2 is not fetched in this clone; --check is covered by the CI/release gate",
)


@requires_frozen_commit
def test_rebuild_freeze_archive_check_verifies_expected_sha256(tmp_path: Path) -> None:
    """Level 1 when the local zlib reproduces git's bytes, level 2 when it does not.

    The verdict is toolchain-dependent (CI's zlib != this one), so the assertion is
    on the successful outcome, not on which level achieved it; the level-1 wording
    and the level-2 degradation are each covered explicitly below and in
    test_rebuild_freeze_archive_check_degrades_to_content_equivalence.
    """
    result = _run("--check", "--root", str(REPO_ROOT), "--out-dir", str(tmp_path / "out"))

    assert result.returncode == 0, result.stdout + result.stderr
    assert EXPECTED_SHA256 in result.stdout
    assert "VERDICT:" in result.stdout
    assert "SKIPPED" not in result.stdout
    if "VERDICT: byte-identical rebuild (level 1: exact bytes)" in result.stdout:
        assert "degrading to content equivalence" not in result.stdout
    else:
        assert "VERDICT: byte difference, degrading to content equivalence" in result.stdout
        assert "VERDICT: content-equivalent, byte difference is compressor/toolchain only (level 2)" in result.stdout


@requires_frozen_commit
def test_rebuild_freeze_archive_check_degrades_to_content_equivalence(tmp_path: Path) -> None:
    script = _script_with_altered_pin(tmp_path)

    result = _run(
        "--check",
        "--root",
        str(REPO_ROOT),
        "--out-dir",
        str(tmp_path / "out"),
        script=script,
    )

    assert result.returncode == 0, result.stdout + result.stderr
    assert "VERDICT: byte difference, degrading to content equivalence" in result.stdout
    assert "per-entry: all 880 files identical to the git tree at 4e80ac2" in result.stdout
    assert "VERDICT: content-equivalent, byte difference is compressor/toolchain only (level 2)" in result.stdout


def test_rebuild_freeze_archive_check_fails_without_frozen_commit(tmp_path: Path) -> None:
    repo = _repo_without_frozen_commit(tmp_path)

    result = _run("--check", "--root", str(repo), "--out-dir", str(tmp_path / "out"))

    assert result.returncode == 1, result.stdout + result.stderr
    assert "is not present" in result.stderr
    assert "freeze/p1-recall-4e80ac2" in result.stderr
    assert "--allow-skip-missing-commit" in result.stderr
    assert "SKIPPED" not in result.stdout


def test_rebuild_freeze_archive_check_skips_only_with_explicit_flag(tmp_path: Path) -> None:
    repo = _repo_without_frozen_commit(tmp_path)

    result = _run(
        "--check",
        "--root",
        str(repo),
        "--out-dir",
        str(tmp_path / "out"),
        "--allow-skip-missing-commit",
    )

    assert result.returncode == 3, result.stdout + result.stderr
    assert SKIPPED_LINE in result.stdout.splitlines()
    assert "FATAL" not in result.stderr


def test_rebuild_freeze_archive_check_rejects_non_repository(tmp_path: Path) -> None:
    result = _run("--check", "--root", str(tmp_path), "--out-dir", str(tmp_path / "out"))

    assert result.returncode == 1
    assert "is not a git repository" in result.stderr
