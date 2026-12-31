from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

# ruff: noqa: RUF001 (full-width punctuation in the fixed conclusion lines)

WORKFLOW_FULL = """\
name: ci
on:
  push:
    branches:
      - main
      - release/**
  pull_request:
    types:
      - opened
  workflow_dispatch:
jobs: {}
"""


def _load_script_module():  # type: ignore[no-untyped-def]
    script_path = (
        Path(__file__).resolve().parents[2] / "scripts" / "check_ci_trigger_health.py"
    )
    spec = importlib.util.spec_from_file_location("check_ci_trigger_health", script_path)
    if spec is None or spec.loader is None:
        raise AssertionError("failed to load check_ci_trigger_health.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _load_gate_module():  # type: ignore[no-untyped-def]
    script_path = Path(__file__).resolve().parents[2] / "scripts" / "run_quality_gate.py"
    spec = importlib.util.spec_from_file_location("run_quality_gate_ci_health", script_path)
    if spec is None or spec.loader is None:
        raise AssertionError("failed to load run_quality_gate.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write_workflow(root: Path, text: str) -> Path:
    path = root / ".github" / "workflows" / "ci.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


MAIN_SHA = "a" * 40
OLD_SHA = "b" * 40


def _fake_gh(  # type: ignore[no-untyped-def]
    monkeypatch: pytest.MonkeyPatch,
    module: Any,
    *,
    payload: dict[str, Any] | None = None,
    returncode: int = 0,
    stderr: str = "",
    raises: BaseException | None = None,
    base_sha: str | None = MAIN_SHA,
    base_sha_returncode: int = 0,
) -> list[list[str]]:
    """Fake every external process: run queries and the origin/main sha lookup."""

    calls: list[list[str]] = []

    def fake_run(command, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(list(command))
        if raises is not None:
            raise raises
        text = " ".join(str(part) for part in command)
        if "ls-remote" in text:
            output = f"{base_sha}\trefs/heads/main\n" if base_sha else ""
            return subprocess.CompletedProcess(command, base_sha_returncode, output, "")
        if "commits/main" in text:
            output = f"{base_sha}\n" if base_sha else ""
            return subprocess.CompletedProcess(command, base_sha_returncode, output, "")
        return subprocess.CompletedProcess(
            command,
            returncode,
            json.dumps(payload if payload is not None else {}),
            stderr,
        )

    monkeypatch.setattr(module.subprocess, "run", fake_run)
    return calls


def _run(
    *,
    event: str = "push",
    branch: str = "main",
    days_ago: float = 1.0,
    sha: str = MAIN_SHA,
) -> dict[str, Any]:
    created = datetime.now(timezone.utc) - timedelta(days=days_ago)
    return {
        "event": event,
        "head_branch": branch,
        "head_sha": sha,
        "created_at": created.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }


def _payload(runs: list[dict[str, Any]], total_count: int | None = None) -> dict[str, Any]:
    return {
        "total_count": len(runs) if total_count is None else total_count,
        "workflow_runs": runs,
    }


def _main(module: Any, root: Path, *extra: str) -> int:
    return int(
        module.main(["--root", str(root), "--repo", "owner/name", *extra])
    )


# --------------------------------------------------------------------------
# Static layer
# --------------------------------------------------------------------------


def test_static_layer_passes_on_repo_workflow() -> None:
    module = _load_script_module()
    repo_workflow = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "ci.yml"

    result = module.check_static(workflow_path=repo_workflow)

    assert result.ok is True
    assert result.missing == []
    # YAML 1.1 parses `on:` as boolean True; the check must still see triggers.
    assert "pull_request" in result.present
    assert "workflow_dispatch" in result.present
    assert any(item.startswith("push") and "main" in item for item in result.present)


def test_missing_push_trigger_fails_naming_the_item(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(
        tmp_path,
        """\
on:
  pull_request:
  workflow_dispatch:
jobs: {}
""",
    )
    calls = _fake_gh(monkeypatch, module, payload=_payload([]))

    assert _main(module, tmp_path) == 1
    out = capsys.readouterr().out
    assert "CI static: FAIL" in out
    assert "push" in out
    # Static failure returns before the liveness layer ever touches the API.
    assert calls == []


def test_push_branches_without_main_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(
        tmp_path,
        """\
on:
  push:
    branches:
      - release/**
      - develop
  pull_request:
  workflow_dispatch:
jobs: {}
""",
    )
    _fake_gh(monkeypatch, module, payload=_payload([]))

    assert _main(module, tmp_path) == 1
    out = capsys.readouterr().out
    assert "push.branches: main" in out


def test_missing_workflow_dispatch_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(
        tmp_path,
        """\
on:
  push:
    branches: [main]
  pull_request:
jobs: {}
""",
    )
    _fake_gh(monkeypatch, module, payload=_payload([]))

    assert _main(module, tmp_path) == 1
    assert "workflow_dispatch" in capsys.readouterr().out


# --------------------------------------------------------------------------
# Liveness layer
# --------------------------------------------------------------------------


def test_liveness_total_count_zero_is_dead(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    calls = _fake_gh(monkeypatch, module, payload=_payload([], total_count=0))

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert "CI liveness: DEAD — 最近 7 天 0 次 push run，远端未验证" in out
    assert len(calls) == 1
    assert calls[0][:2] == ["gh", "api"]
    assert "repos/owner/name/actions/runs" in calls[0][2]
    assert "event=push" in calls[0][2]
    assert "branch=main" in calls[0][2]


def test_stale_runs_outside_window_are_dead(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    stale = [_run(days_ago=30.0), _run(days_ago=45.0)]
    _fake_gh(monkeypatch, module, payload=_payload(stale, total_count=2))

    assert _main(module, tmp_path) == 3
    assert "CI liveness: DEAD" in capsys.readouterr().out


def test_release_and_dispatch_runs_do_not_count_as_liveness(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    runs = [
        _run(event="push", branch="release/v1"),
        _run(event="workflow_dispatch", branch="main"),
        _run(event="schedule", branch="main"),
    ]
    _fake_gh(monkeypatch, module, payload=_payload(runs, total_count=3))

    assert _main(module, tmp_path) == 3
    assert "CI liveness: DEAD" in capsys.readouterr().out


def test_gh_unavailable_is_unknown_not_a_pass(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(monkeypatch, module, raises=FileNotFoundError(2, "No such file", "gh"))

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert "CI liveness: UNKNOWN — 无法访问 GitHub API" in out
    # The static layer still reported its own (green) conclusion.
    assert "CI static: OK" in out


def test_gh_api_error_is_unknown_not_a_pass(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(
        monkeypatch,
        module,
        returncode=4,
        stderr="To get started with GitHub CLI, please run: gh auth login\n",
    )

    assert _main(module, tmp_path) == 3
    assert "CI liveness: UNKNOWN — 无法访问 GitHub API" in capsys.readouterr().out


def test_all_green_exits_zero_and_reports_count(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(monkeypatch, module, payload=_payload([_run(days_ago=2.0)], total_count=1))

    assert _main(module, tmp_path) == 0
    out = capsys.readouterr().out
    assert "CI liveness: OK — 最近 7 天 1 次 push run" in out
    assert "CI static: OK" in out


def test_json_payload_carries_both_layers_and_verdict(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(monkeypatch, module, payload=_payload([_run()], total_count=1))

    assert _main(module, tmp_path, "--json") == 0
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["static"]["layer"] == "static"
    assert payload["static"]["ok"] is True
    assert payload["liveness"]["layer"] == "liveness"
    assert payload["liveness"]["ok"] is True
    assert payload["liveness"]["push_runs_7d"] == 1
    assert payload["verdict"] == "ok"


def test_json_payload_marks_unknown_liveness(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(monkeypatch, module, raises=FileNotFoundError(2, "No such file", "gh"))

    assert _main(module, tmp_path, "--json") == 3
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["static"]["ok"] is True
    assert payload["liveness"]["ok"] is False
    assert payload["liveness"]["status"] == "unknown"
    assert payload["liveness"]["push_runs_7d"] is None
    assert payload["verdict"] == "unknown"


def test_invalid_days_is_usage_error(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)

    assert _main(module, tmp_path, "--days", "0") == 2
    assert "--days must be positive" in capsys.readouterr().err


# --------------------------------------------------------------------------
# Quality gate wiring
# --------------------------------------------------------------------------


def test_quality_gate_runs_ci_trigger_health_by_default() -> None:
    gate = _load_gate_module()
    commands = gate._quality_commands(
        python_exe="python", coverage_json_path=Path("coverage.json")
    )
    names = [name for name, _command in commands]
    assert "ci_trigger_health" in names

    command = dict(commands)["ci_trigger_health"]
    assert command[1].endswith("check_ci_trigger_health.py")
    assert "--json" in command
    # No opt-out flag: the step is never silently disabled.
    assert not any(part.startswith("--no-ci-trigger") for part in command)


def _gate_result(gate: Any, *, stdout: str, returncode: int) -> Any:
    return gate.CommandResult(
        name="ci_trigger_health",
        command=["python", "scripts/check_ci_trigger_health.py", "--json"],
        returncode=returncode,
        stdout=stdout,
        stderr="",
        elapsed_ms=1.0,
    )


def test_quality_gate_row_dead_fails() -> None:
    gate = _load_gate_module()
    stdout = json.dumps(
        {
            "verdict": "dead",
            "static": {"layer": "static", "ok": True, "missing": []},
            "liveness": {
                "layer": "liveness",
                "ok": False,
                "status": "dead",
                "push_runs_7d": 0,
            },
        }
    )

    record = gate._ci_trigger_health_record(
        result=_gate_result(gate, stdout=stdout, returncode=3)
    )

    assert record["status"] == "failed"
    assert record["passed"] is False
    assert record["ci_trigger_health"]["push_runs_7d"] == 0


def test_quality_gate_row_unknown_is_unverified() -> None:
    gate = _load_gate_module()
    stdout = json.dumps(
        {
            "verdict": "unknown",
            "static": {"layer": "static", "ok": True, "missing": []},
            "liveness": {
                "layer": "liveness",
                "ok": False,
                "status": "unknown",
                "push_runs_7d": None,
                "conclusion": "CI liveness: UNKNOWN — 无法访问 GitHub API",
            },
        }
    )

    record = gate._ci_trigger_health_record(
        result=_gate_result(gate, stdout=stdout, returncode=3)
    )

    assert record["status"] == "unverified"
    assert record["passed"] is False
    assert "UNKNOWN" in record["not_verified_reason"]


def test_quality_gate_row_ok_passes() -> None:
    gate = _load_gate_module()
    stdout = json.dumps(
        {
            "verdict": "ok",
            "static": {"layer": "static", "ok": True, "missing": []},
            "liveness": {
                "layer": "liveness",
                "ok": True,
                "status": "ok",
                "push_runs_7d": 4,
            },
        }
    )

    record = gate._ci_trigger_health_record(
        result=_gate_result(gate, stdout=stdout, returncode=0)
    )

    assert record["status"] == "passed"
    assert record["passed"] is True


def test_quality_gate_row_without_json_cannot_pass() -> None:
    gate = _load_gate_module()

    record = gate._ci_trigger_health_record(
        result=_gate_result(gate, stdout="", returncode=0)
    )

    assert record["status"] == "failed"
    assert record["passed"] is False


def test_quality_gate_report_separates_not_verified_section() -> None:
    gate = _load_gate_module()
    summary = {
        "generated_at": "2026-12-31T00:00:00+00:00",
        "passed": True,
        "commands": [
            {
                "name": "ci_trigger_health",
                "returncode": 3,
                "elapsed_ms": 12.0,
                "status": "unverified",
                "passed": False,
            }
        ],
        "not_verified_checks": [
            {
                "name": "ci_trigger_health",
                "reason": "CI liveness: UNKNOWN — 无法访问 GitHub API",
            }
        ],
    }

    markdown = gate._build_markdown(summary)

    assert "Not verified checks: 1" in markdown
    assert "### Not Verified Checks" in markdown
    assert "UNVERIFIED" in markdown
    assert "CI liveness: UNKNOWN" in markdown


# --------------------------------------------------------------------------
# Origin/main SHA consistency (STALE) and carrier UNVERIFIABLE
# --------------------------------------------------------------------------


def test_run_sha_mismatch_with_origin_main_is_stale(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(
        monkeypatch,
        module,
        payload=_payload([_run(days_ago=2.0, sha=OLD_SHA)], total_count=1),
        base_sha=MAIN_SHA,
    )

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert f"CI liveness: STALE — 最近 push run 为 {OLD_SHA[:7]}，origin/main 为 {MAIN_SHA[:7]}，" in out
    assert "main 最新提交未被 CI 验证" in out
    assert "CI liveness: OK" not in out


def test_sha_match_is_ok_even_with_older_runs_in_window(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    runs = [
        _run(days_ago=1.0, sha=MAIN_SHA),
        _run(days_ago=5.0, sha=OLD_SHA),
    ]
    _fake_gh(monkeypatch, module, payload=_payload(runs, total_count=2), base_sha=MAIN_SHA)

    assert _main(module, tmp_path) == 0
    out = capsys.readouterr().out
    assert "CI liveness: OK — 最近 7 天 2 次 push run" in out


def test_oldest_run_sha_does_not_define_liveness(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A newer push run for another commit must not be outvoted by an older match."""

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    runs = [
        _run(days_ago=1.0, sha=OLD_SHA),
        _run(days_ago=6.0, sha=MAIN_SHA),
    ]
    _fake_gh(monkeypatch, module, payload=_payload(runs, total_count=2), base_sha=MAIN_SHA)

    assert _main(module, tmp_path) == 3
    assert "CI liveness: STALE" in capsys.readouterr().out


def test_expect_sha_override_avoids_any_sha_lookup(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    calls = _fake_gh(monkeypatch, module, payload=_payload([_run()], total_count=1))

    assert _main(module, tmp_path, "--expect-sha", MAIN_SHA) == 0
    assert "CI liveness: OK" in capsys.readouterr().out
    assert not any("ls-remote" in " ".join(call) for call in calls)
    assert not any("commits/main" in " ".join(call) for call in calls)


def test_unresolvable_origin_main_sha_is_unknown_not_ok(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(monkeypatch, module, payload=_payload([_run()], total_count=1), base_sha=None)

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert "CI liveness: UNKNOWN" in out
    assert "CI liveness: OK" not in out


def test_provider_none_is_unverifiable_exit_4(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    calls = _fake_gh(monkeypatch, module, payload=_payload([_run()], total_count=1))

    assert _main(module, tmp_path, "--provider", "none") == 4
    out = capsys.readouterr().out
    assert "CI liveness: UNVERIFIABLE" in out
    assert "CI liveness: OK" not in out
    assert calls == []


def test_unverifiable_json_separates_carrier_from_conclusion(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(monkeypatch, module)

    assert _main(module, tmp_path, "--provider", "none", "--json") == 4
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["verdict"] == "unverifiable"
    assert payload["static"]["ok"] is True
    assert payload["liveness"]["status"] == "unverifiable"
    assert payload["liveness"]["carrier"] == "none"
    assert payload["liveness"]["provider"] == "none"
    assert "UNVERIFIABLE" in payload["liveness"]["conclusion"]


def test_json_payload_carries_shas_and_carrier(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(monkeypatch, module, payload=_payload([_run()], total_count=1))

    assert _main(module, tmp_path, "--json") == 0
    payload = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
    assert payload["liveness"]["base_sha"] == MAIN_SHA
    assert payload["liveness"]["run_sha"] == MAIN_SHA
    assert payload["liveness"]["carrier"] == "github-actions"
    assert payload["liveness"]["provider"] == "gh"


def test_quality_gate_row_stale_fails() -> None:
    gate = _load_gate_module()
    stdout = json.dumps(
        {
            "verdict": "stale",
            "static": {"layer": "static", "ok": True, "missing": []},
            "liveness": {
                "layer": "liveness",
                "ok": False,
                "status": "stale",
                "push_runs_7d": 2,
                "base_sha": MAIN_SHA,
                "run_sha": OLD_SHA,
                "conclusion": "CI liveness: STALE — 最近 push run 为 bbbbbbb，origin/main 为 aaaaaaa",
            },
        }
    )

    record = gate._ci_trigger_health_record(
        result=_gate_result(gate, stdout=stdout, returncode=3)
    )

    assert record["status"] == "failed"
    assert record["passed"] is False
    assert record["ci_trigger_health"]["liveness_status"] == "stale"
    assert record["ci_trigger_health"]["run_sha"] == OLD_SHA
    assert record["ci_trigger_health"]["base_sha"] == MAIN_SHA


def test_quality_gate_row_unverifiable_is_unverified_exit_4() -> None:
    gate = _load_gate_module()
    stdout = json.dumps(
        {
            "verdict": "unverifiable",
            "static": {"layer": "static", "ok": True, "missing": []},
            "liveness": {
                "layer": "liveness",
                "ok": False,
                "status": "unverifiable",
                "push_runs_7d": None,
                "conclusion": "CI liveness: UNVERIFIABLE — 所选载体没有可观测的远端 CI",
            },
        }
    )

    record = gate._ci_trigger_health_record(
        result=_gate_result(gate, stdout=stdout, returncode=4)
    )

    assert record["status"] == "unverified"
    assert record["passed"] is False
    assert "UNVERIFIABLE" in record["not_verified_reason"]
