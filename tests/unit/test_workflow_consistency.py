from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"


def _load_script(name: str) -> Any:
    module_name = f"script_{name.replace('.', '_')}"
    spec = importlib.util.spec_from_file_location(module_name, SCRIPTS_DIR / name)
    if spec is None or spec.loader is None:
        raise AssertionError(f"failed to load {name}")
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _seed(*, root: Path, files: dict[str, str]) -> Path:
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return root


CI_YAML = "name: ci\non:\n  push:\n    branches: [main]\njobs: {}\n"
NIGHTLY_YAML = "name: nightly\non:\n  schedule:\n    - cron: '0 0 * * *'\njobs: {}\n"


def _main(module: Any, *args: str) -> int:
    return int(module.main(list(args)))


# --------------------------------------------------------------------------
# Local mirrors
# --------------------------------------------------------------------------


def test_identical_mirror_is_ok_and_declares_the_source_of_truth(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script("check_workflow_consistency.py")
    source = _seed(
        root=tmp_path / "source",
        files={".github/workflows/ci.yml": CI_YAML, ".github/workflows/nightly.yml": NIGHTLY_YAML},
    )
    mirror = _seed(
        root=tmp_path / "mirror",
        files={".github/workflows/ci.yml": CI_YAML, ".github/workflows/nightly.yml": NIGHTLY_YAML},
    )

    assert _main(module, "--source", str(source), "--mirror", str(mirror)) == 0
    out = capsys.readouterr().out
    lines = [line for line in out.splitlines() if line.strip()]
    assert lines[0].startswith(f"source of truth: {source.resolve()} @ ")
    assert "source of truth" in lines[0]
    assert "(2 workflows)" in lines[0]
    assert "Workflow consistency: OK — 2 files match" in out


def test_missing_workflow_in_mirror_is_a_mismatch(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script("check_workflow_consistency.py")
    source = _seed(
        root=tmp_path / "source",
        files={".github/workflows/ci.yml": CI_YAML, ".github/workflows/nightly.yml": NIGHTLY_YAML},
    )
    mirror = _seed(root=tmp_path / "mirror", files={".github/workflows/ci.yml": CI_YAML})

    assert _main(module, "--source", str(source), "--mirror", str(mirror)) == 1
    out = capsys.readouterr().out
    assert "Workflow consistency: MISMATCH — 1 difference(s)" in out
    assert "missing" in out
    assert ".github/workflows/nightly.yml" in out


def test_extra_workflow_in_mirror_is_a_mismatch(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script("check_workflow_consistency.py")
    source = _seed(root=tmp_path / "source", files={".github/workflows/ci.yml": CI_YAML})
    mirror = _seed(
        root=tmp_path / "mirror",
        files={".github/workflows/ci.yml": CI_YAML, ".github/workflows/probe.yml": NIGHTLY_YAML},
    )

    assert _main(module, "--source", str(source), "--mirror", str(mirror)) == 1
    out = capsys.readouterr().out
    assert "extra" in out
    assert ".github/workflows/probe.yml" in out


def test_same_name_different_bytes_is_a_mismatch(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script("check_workflow_consistency.py")
    source = _seed(root=tmp_path / "source", files={".github/workflows/ci.yml": CI_YAML})
    mirror = _seed(
        root=tmp_path / "mirror",
        files={".github/workflows/ci.yml": CI_YAML.replace("branches: [main]", "branches: [dev]")},
    )

    assert _main(module, "--source", str(source), "--mirror", str(mirror)) == 1
    out = capsys.readouterr().out
    assert "different" in out
    assert "source=" in out and "mirror=" in out


def test_empty_mirror_workflow_dir_lists_every_source_file_as_missing(
    tmp_path: Path,
) -> None:
    module = _load_script("check_workflow_consistency.py")
    source = _seed(
        root=tmp_path / "source",
        files={".github/workflows/ci.yml": CI_YAML, ".github/workflows/nightly.yml": NIGHTLY_YAML},
    )
    mirror = tmp_path / "mirror"
    mirror.mkdir()

    report = module.check_consistency(source_root=source, mirror=str(mirror))

    assert report.status == "mismatch"
    assert [item.kind for item in report.differences] == ["missing", "missing"]


# --------------------------------------------------------------------------
# SKIPPED / error paths
# --------------------------------------------------------------------------


def test_no_configured_mirror_is_skipped_never_a_silent_pass(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script("check_workflow_consistency.py")
    source = _seed(root=tmp_path / "source", files={".github/workflows/ci.yml": CI_YAML})

    assert _main(module, "--source", str(source)) == 3
    out = capsys.readouterr().out
    assert "SKIPPED: no mirror repository configured (--mirror)" in out
    assert "Workflow consistency: SKIPPED" in out
    assert "OK" not in out.replace("SKIPPED", "")


def test_skipped_json_payload_reports_status_and_no_mirror(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script("check_workflow_consistency.py")
    source = _seed(root=tmp_path / "source", files={".github/workflows/ci.yml": CI_YAML})

    assert _main(module, "--source", str(source), "--json") == 3
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["layer"] == "consistency"
    assert payload["status"] == "skipped"
    assert payload["ok"] is False
    assert payload["mirror"] is None
    assert payload["source_of_truth"] == str(source.resolve())


def test_mirror_that_is_neither_path_nor_owner_repo_errors(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script("check_workflow_consistency.py")
    source = _seed(root=tmp_path / "source", files={".github/workflows/ci.yml": CI_YAML})

    assert _main(module, "--source", str(source), "--mirror", "./not/a/repo") == 2
    out = capsys.readouterr().out
    assert "Workflow consistency: ERROR" in out


def test_source_path_must_exist(tmp_path: Path) -> None:
    module = _load_script("check_workflow_consistency.py")

    report = module.check_consistency(source_root=tmp_path / "nope", mirror=str(tmp_path))

    assert report.status == "error"
    assert report.exit_code == 2


# --------------------------------------------------------------------------
# Remote mirrors (gh faked, no network)
# --------------------------------------------------------------------------


def _fake_gh(  # type: ignore[no-untyped-def]
    monkeypatch: pytest.MonkeyPatch,
    module: Any,
    *,
    listing: list[dict[str, Any]] | None = None,
    contents: dict[str, str] | None = None,
    default_branch: str = "main",
    listing_returncode: int = 0,
    listing_stderr: str = "",
) -> list[list[str]]:
    calls: list[list[str]] = []
    raw_contents = contents or {}

    def fake_run(command, **kwargs):  # type: ignore[no-untyped-def]
        calls.append([str(part) for part in command])
        text = " ".join(str(part) for part in command)
        if "repos/o/m" in text and "?ref=" not in text and "/contents/" not in text:
            return subprocess.CompletedProcess(command, 0, f"{default_branch}\n", "")
        if "application/vnd.github.raw" in text:
            for name, body in raw_contents.items():
                if name in text:
                    return subprocess.CompletedProcess(command, 0, body, "")
            return subprocess.CompletedProcess(command, 1, "", "Not Found")
        if "contents/.github/workflows" in text:
            return subprocess.CompletedProcess(
                command, listing_returncode, json.dumps(listing or []), listing_stderr
            )
        return subprocess.CompletedProcess(command, 1, "", "unexpected command")

    monkeypatch.setattr(module.subprocess, "run", fake_run)
    return calls


def test_remote_mirror_is_compared_file_by_file(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script("check_workflow_consistency.py")
    source = _seed(root=tmp_path / "source", files={".github/workflows/ci.yml": CI_YAML})
    _fake_gh(
        monkeypatch,
        module,
        listing=[{"name": "ci.yml", "type": "file"}],
        contents={".github/workflows/ci.yml": CI_YAML},
    )

    assert _main(module, "--source", str(source), "--mirror", "o/m") == 0
    out = capsys.readouterr().out
    assert "mirror:          o/m@main" in out
    assert "Workflow consistency: OK — 1 files match" in out


def test_remote_mirror_different_workflow_content_is_a_mismatch(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script("check_workflow_consistency.py")
    source = _seed(root=tmp_path / "source", files={".github/workflows/ci.yml": CI_YAML})
    _fake_gh(
        monkeypatch,
        module,
        listing=[{"name": "ci.yml", "type": "file"}],
        contents={".github/workflows/ci.yml": CI_YAML + "# drifted\n"},
    )

    assert _main(module, "--source", str(source), "--mirror", "o/m") == 1
    assert "different" in capsys.readouterr().out


def test_remote_mirror_listing_failure_is_an_error_not_a_pass(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script("check_workflow_consistency.py")
    source = _seed(root=tmp_path / "source", files={".github/workflows/ci.yml": CI_YAML})
    _fake_gh(
        monkeypatch,
        module,
        listing_returncode=1,
        listing_stderr="gh: Bad credentials (401)",
    )

    assert _main(module, "--source", str(source), "--mirror", "o/m") == 2
    out = capsys.readouterr().out
    assert "Workflow consistency: ERROR" in out
    assert "Bad credentials" in out


# --------------------------------------------------------------------------
# Quality gate wiring
# --------------------------------------------------------------------------


def test_quality_gate_runs_consistency_step_and_passes_mirror(
    tmp_path: Path,
) -> None:
    gate = _load_script("run_quality_gate.py")
    without_mirror = dict(
        gate._quality_commands(
            python_exe=sys.executable,
            coverage_json_path=tmp_path / "coverage.json",
        )
    )
    with_mirror = dict(
        gate._quality_commands(
            python_exe=sys.executable,
            coverage_json_path=tmp_path / "coverage.json",
            mirror_repo="o/m",
        )
    )

    assert "workflow_consistency" in without_mirror
    assert "--mirror" not in without_mirror["workflow_consistency"]
    assert "--mirror" in with_mirror["workflow_consistency"]
    assert "o/m" in with_mirror["workflow_consistency"]
    names = [
        name
        for name, _command in gate._quality_commands(
            python_exe=sys.executable, coverage_json_path=tmp_path / "coverage.json"
        )
    ]
    assert names.index("ci_main_tree_verified") == names.index("ci_trigger_health") + 1
    assert names.index("workflow_consistency") == names.index("ci_main_tree_verified") + 1


def test_quality_gate_records_consistency_skip_but_does_not_fail(
    tmp_path: Path,
) -> None:
    gate = _load_script("run_quality_gate.py")
    result = gate.CommandResult(
        name="workflow_consistency",
        command=["workflow_consistency"],
        returncode=gate.SKIP_EXIT_CODE,
        stdout="SKIPPED: no mirror repository configured (--mirror)\n{}",
        stderr="",
        elapsed_ms=1.0,
    )

    assert result.skipped is True
    assert gate._skip_reason_from_stdout(result.stdout).startswith("SKIPPED:")
