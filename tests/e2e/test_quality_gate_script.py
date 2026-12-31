from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

SCRIPTS_DIR = Path(__file__).resolve().parents[2] / "scripts"


def _load_script(name: str):
    module_name = f"script_{name.replace('.', '_')}"
    module_path = SCRIPTS_DIR / name
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _pip_payload(*, vuln_id: str) -> str:
    payload = {
        "dependencies": [
            {
                "name": "pip",
                "version": "25.3",
                "vulns": [{"id": vuln_id, "fix_versions": ["26.0"]}],
            }
        ]
    }
    return "Found 1 known vulnerabilities in 1 packages\n" + json.dumps(payload)


def test_extract_json_payload_with_prefix_noise() -> None:
    module = _load_script("run_quality_gate.py")
    payload = module._extract_json_payload(_pip_payload(vuln_id="CVE-2026-1703"))

    assert isinstance(payload, dict)
    deps = payload.get("dependencies")
    assert isinstance(deps, list)
    assert deps and deps[0]["name"] == "pip"


def _ci_health_ok_stdout(*, push_runs: int = 3) -> str:
    """Canned green payload for check_ci_trigger_health.py; never touches the network."""

    return json.dumps(
        {
            "verdict": "ok",
            "static": {"layer": "static", "ok": True, "missing": []},
            "liveness": {
                "layer": "liveness",
                "ok": True,
                "status": "ok",
                "push_runs_7d": push_runs,
            },
        }
    )


def _main_tree_ok_stdout() -> str:
    """Canned green payload for check_main_tree_verified.py; never touches the network."""

    return json.dumps(
        {
            "layer": "main-tree",
            "ok": True,
            "status": "ok",
            "main_sha": "a" * 40,
            "main_tree": "b" * 40,
            "verified_sha": "a" * 40,
            "verified_tree": "b" * 40,
            "verified_run_id": 1,
            "verified_pr": 2,
            "ancestor_note": "",
            "detail": "main tip is exactly the verified PR head",
            "conclusion": "CI gate: OK — main tip aaaaaaa 与已验证 aaaaaaa 同树/同提交",
        }
    )


def _consistency_skipped_stdout() -> str:
    """Canned SKIPPED payload for check_workflow_consistency.py (no mirror configured)."""

    return "SKIPPED: no mirror repository configured (--mirror)\n" + json.dumps(
        {
            "layer": "consistency",
            "ok": False,
            "status": "skipped",
            "source_of_truth": ".",
            "source": {"target": ".", "commit": "deadbeef", "file_count": 1, "files": {}},
            "mirror": None,
            "differences": [],
            "detail": "no mirror repository configured (--mirror)",
        }
    )


def test_run_quality_gate_passes_when_no_new_vulns(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script("run_quality_gate.py")
    baseline_path = tmp_path / "baseline.json"
    baseline_path.write_text(
        json.dumps(
            {
                "findings": [
                    {
                        "package": "pip",
                        "id": "CVE-2026-1703",
                        "fix_versions": ["26.0"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    output_dir = tmp_path / "out"

    def fake_run_command(*, name: str, command: list[str], cwd: Path):
        _ = (command, cwd)
        if name == "workflow_consistency":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=3,
                stdout=_consistency_skipped_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "ci_trigger_health":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=0,
                stdout=_ci_health_ok_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "ci_main_tree_verified":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=0,
                stdout=_main_tree_ok_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "pip_audit":
            return module.CommandResult(
                name=name,
                command=["pip-audit"],
                returncode=1,
                stdout=_pip_payload(vuln_id="CVE-2026-1703"),
                stderr="",
                elapsed_ms=12.0,
            )
        return module.CommandResult(
            name=name,
            command=[name],
            returncode=0,
            stdout="ok",
            stderr="",
            elapsed_ms=8.0,
        )

    monkeypatch.setattr(module, "_run_command", fake_run_command)

    summary = module.run_quality_gate(
        root=tmp_path,
        output_dir=output_dir,
        baseline_path=baseline_path,
        fail_on_new_vulns=True,
        python_exe=sys.executable,
    )

    assert summary["passed"] is True
    assert summary["pip_audit"]["new_count"] == 0
    assert (output_dir / "logs" / "ruff.stdout.txt").exists()
    assert (output_dir / "logs" / "skills_lint.stdout.txt").exists()
    assert (output_dir / "logs" / "pip_audit.stdout.txt").exists()


def test_main_fails_on_new_vulnerability(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script("run_quality_gate.py")
    baseline_path = tmp_path / "baseline.json"
    baseline_path.write_text(json.dumps({"findings": []}), encoding="utf-8")
    output_dir = tmp_path / "out"

    def fake_run_command(*, name: str, command: list[str], cwd: Path):
        _ = (command, cwd)
        if name == "workflow_consistency":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=3,
                stdout=_consistency_skipped_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "ci_trigger_health":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=0,
                stdout=_ci_health_ok_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "ci_main_tree_verified":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=0,
                stdout=_main_tree_ok_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "pip_audit":
            return module.CommandResult(
                name=name,
                command=["pip-audit"],
                returncode=1,
                stdout=_pip_payload(vuln_id="CVE-2099-0001"),
                stderr="",
                elapsed_ms=11.0,
            )
        return module.CommandResult(
            name=name,
            command=[name],
            returncode=0,
            stdout="ok",
            stderr="",
            elapsed_ms=5.0,
        )

    monkeypatch.setattr(module, "_run_command", fake_run_command)
    monkeypatch.setattr(
        module.sys,
        "argv",
        [
            "run_quality_gate.py",
            "--root",
            str(tmp_path),
            "--output-dir",
            str(output_dir),
            "--pip-audit-baseline",
            str(baseline_path),
            "--fail-on-new-vulns",
        ],
    )

    exit_code = module.main()

    assert exit_code == 1
    summary = json.loads((output_dir / "summary.json").read_text(encoding="utf-8"))
    assert summary["passed"] is False
    assert summary["pip_audit"]["new_count"] == 1
    friction_path = tmp_path / "artifacts" / "friction" / "events.jsonl"
    assert summary["friction"]["log_path"] == str(friction_path)
    friction_rows = [
        json.loads(line)
        for line in friction_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert any(
        item.get("id") == "CVE-2099-0001"
        for row in friction_rows
        for item in row.get("context", {}).get("new_findings", [])
    )


def test_run_quality_gate_captures_friction_on_failure(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script("run_quality_gate.py")
    baseline_path = tmp_path / "baseline.json"
    baseline_path.write_text(json.dumps({"findings": []}), encoding="utf-8")
    output_dir = tmp_path / "out"
    friction_path = tmp_path / "friction.jsonl"

    def fake_run_command(*, name: str, command: list[str], cwd: Path):
        _ = (command, cwd)
        if name == "workflow_consistency":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=3,
                stdout=_consistency_skipped_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "ci_trigger_health":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=0,
                stdout=_ci_health_ok_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "ci_main_tree_verified":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=0,
                stdout=_main_tree_ok_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "ruff":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=1,
                stdout="",
                stderr="lint failed",
                elapsed_ms=50.0,
            )
        if name == "pip_audit":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=1,
                stdout=_pip_payload(vuln_id="CVE-2099-0002"),
                stderr="",
                elapsed_ms=20.0,
            )
        return module.CommandResult(
            name=name,
            command=[name],
            returncode=0,
            stdout="ok",
            stderr="",
            elapsed_ms=5.0,
        )

    monkeypatch.setattr(module, "_run_command", fake_run_command)

    summary = module.run_quality_gate(
        root=tmp_path,
        output_dir=output_dir,
        baseline_path=baseline_path,
        fail_on_new_vulns=True,
        python_exe=sys.executable,
        friction_log_path=friction_path,
        capture_friction=True,
    )

    assert summary["passed"] is False
    assert summary["friction"]["events_logged"] >= 2
    rows = [
        json.loads(line)
        for line in friction_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    assert rows
    assert any(item["root_cause"] == "quality_gate_command_failure" for item in rows)
    assert any(item["root_cause"] == "dependency_vulnerability_regression" for item in rows)


def test_run_quality_gate_emits_report_only_hotspot_summary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script("run_quality_gate.py")
    baseline_path = tmp_path / "baseline.json"
    baseline_path.write_text(json.dumps({"findings": []}), encoding="utf-8")
    hotspot_baseline_path = tmp_path / "hotspot-baseline.json"
    hotspot_baseline_path.write_text(
        json.dumps(
            {
                "mode": "report_only",
                "hotspots": [
                    {
                        "path": "src/ace_lite/orchestrator.py",
                        "coverage_percent": 80.0,
                        "complexity_score": 4,
                        "complexity_ceiling": 6,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )
    output_dir = tmp_path / "out"
    coverage_path = output_dir / "coverage.json"
    coverage_path.parent.mkdir(parents=True, exist_ok=True)
    coverage_path.write_text(
        json.dumps(
            {
                "files": {
                    "src/ace_lite/orchestrator.py": {
                        "summary": {
                            "covered_lines": 10,
                            "missing_lines": 2,
                            "num_statements": 12,
                            "percent_covered": 83.33,
                        }
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    hotspot_path = tmp_path / "src" / "ace_lite" / "orchestrator.py"
    hotspot_path.parent.mkdir(parents=True, exist_ok=True)
    hotspot_path.write_text(
        ("def plan(flag: bool) -> int:\n    if flag:\n        return 1\n    return 0\n"),
        encoding="utf-8",
    )

    def fake_run_command(*, name: str, command: list[str], cwd: Path):
        _ = (command, cwd)
        if name == "workflow_consistency":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=3,
                stdout=_consistency_skipped_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "ci_trigger_health":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=0,
                stdout=_ci_health_ok_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "ci_main_tree_verified":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=0,
                stdout=_main_tree_ok_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "pip_audit":
            return module.CommandResult(
                name=name,
                command=["pip-audit"],
                returncode=0,
                stdout=json.dumps({"dependencies": []}),
                stderr="",
                elapsed_ms=7.0,
            )
        return module.CommandResult(
            name=name,
            command=[name],
            returncode=0,
            stdout="ok",
            stderr="",
            elapsed_ms=5.0,
        )

    monkeypatch.setattr(module, "_run_command", fake_run_command)

    summary = module.run_quality_gate(
        root=tmp_path,
        output_dir=output_dir,
        baseline_path=baseline_path,
        hotspot_baseline_path=hotspot_baseline_path,
        fail_on_new_vulns=True,
        python_exe=sys.executable,
    )

    hotspot_summary = summary["hotspot_summary"]
    assert hotspot_summary["report_only"] is True
    assert hotspot_summary["baseline_path"] == str(hotspot_baseline_path)
    hotspot_rows = hotspot_summary["hotspots"]
    orchestrator_row = next(
        item for item in hotspot_rows if item["path"] == "src/ace_lite/orchestrator.py"
    )
    assert orchestrator_row["coverage"]["percent"] == pytest.approx(83.33)
    assert orchestrator_row["coverage"]["baseline_percent"] == pytest.approx(80.0)
    assert orchestrator_row["complexity"]["metric"] == "ast_decision_score"
    assert orchestrator_row["complexity"]["score"] >= 2


def test_hotspot_baseline_matches_current_targets() -> None:
    module = _load_script("run_quality_gate.py")
    baseline_path = SCRIPTS_DIR.parent / "benchmark" / "quality" / "hotspot_baseline.json"
    payload = json.loads(baseline_path.read_text(encoding="utf-8"))

    hotspots = payload.get("hotspots")
    assert isinstance(hotspots, list)
    assert [
        item.get("path") for item in hotspots if isinstance(item, dict)
    ] == module.HOTSPOT_TARGETS
    keyed = {
        item["path"]: item
        for item in hotspots
        if isinstance(item, dict) and isinstance(item.get("path"), str)
    }
    for target in (
        "src/ace_lite/orchestrator.py",
        "src/ace_lite/plan_quick.py",
        "src/ace_lite/benchmark/report.py",
        "src/ace_lite/context_report.py",
    ):
        row = keyed[target]
        assert isinstance(row.get("coverage_percent"), (int, float))
        assert isinstance(row.get("complexity_score"), int)
        assert isinstance(row.get("complexity_ceiling"), int)
        assert int(row["complexity_ceiling"]) >= int(row["complexity_score"])


def test_run_quality_gate_can_refresh_hotspot_baseline(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script("run_quality_gate.py")
    baseline_path = tmp_path / "baseline.json"
    baseline_path.write_text(json.dumps({"findings": []}), encoding="utf-8")
    hotspot_baseline_path = tmp_path / "hotspot-baseline.json"
    output_dir = tmp_path / "out"
    coverage_path = output_dir / "coverage.json"
    coverage_path.parent.mkdir(parents=True, exist_ok=True)
    coverage_path.write_text(
        json.dumps(
            {
                "files": {
                    "src/ace_lite/orchestrator.py": {
                        "summary": {
                            "covered_lines": 10,
                            "missing_lines": 2,
                            "num_statements": 12,
                            "percent_covered": 83.33,
                        }
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    hotspot_path = tmp_path / "src" / "ace_lite" / "orchestrator.py"
    hotspot_path.parent.mkdir(parents=True, exist_ok=True)
    hotspot_path.write_text(
        ("def plan(flag: bool) -> int:\n    if flag:\n        return 1\n    return 0\n"),
        encoding="utf-8",
    )

    def fake_run_command(*, name: str, command: list[str], cwd: Path):
        _ = (command, cwd)
        if name == "workflow_consistency":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=3,
                stdout=_consistency_skipped_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "ci_trigger_health":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=0,
                stdout=_ci_health_ok_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "ci_main_tree_verified":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=0,
                stdout=_main_tree_ok_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "pip_audit":
            return module.CommandResult(
                name=name,
                command=["pip-audit"],
                returncode=0,
                stdout=json.dumps({"dependencies": []}),
                stderr="",
                elapsed_ms=7.0,
            )
        return module.CommandResult(
            name=name,
            command=[name],
            returncode=0,
            stdout="ok",
            stderr="",
            elapsed_ms=5.0,
        )

    monkeypatch.setattr(module, "_run_command", fake_run_command)

    summary = module.run_quality_gate(
        root=tmp_path,
        output_dir=output_dir,
        baseline_path=baseline_path,
        hotspot_baseline_path=hotspot_baseline_path,
        fail_on_new_vulns=True,
        python_exe=sys.executable,
        hotspot_paths=["src/ace_lite/orchestrator.py"],
        refresh_hotspot_baseline=True,
    )

    assert summary["passed"] is True
    payload = json.loads(hotspot_baseline_path.read_text(encoding="utf-8"))
    assert payload["mode"] == "report_only"
    assert payload["hotspots"] == [
        {
            "path": "src/ace_lite/orchestrator.py",
            "coverage_percent": pytest.approx(83.33),
            "complexity_score": 2,
            "complexity_ceiling": 4,
        }
    ]


def test_run_quality_gate_reports_hotspot_checks_without_failing_gate(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script("run_quality_gate.py")
    baseline_path = tmp_path / "baseline.json"
    baseline_path.write_text(json.dumps({"findings": []}), encoding="utf-8")
    output_dir = tmp_path / "out"

    def fake_run_command(*, name: str, command: list[str], cwd: Path):
        _ = (command, cwd)
        if name == "workflow_consistency":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=3,
                stdout=_consistency_skipped_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "ci_trigger_health":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=0,
                stdout=_ci_health_ok_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "ci_main_tree_verified":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=0,
                stdout=_main_tree_ok_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "pip_audit":
            return module.CommandResult(
                name=name,
                command=["pip-audit"],
                returncode=0,
                stdout=json.dumps({"dependencies": []}),
                stderr="",
                elapsed_ms=7.0,
            )
        if name == "ruff_hotspots":
            return module.CommandResult(
                name=name,
                command=["ruff"],
                returncode=1,
                stdout="",
                stderr="hotspot lint failed",
                elapsed_ms=9.0,
            )
        return module.CommandResult(
            name=name,
            command=[name],
            returncode=0,
            stdout="ok",
            stderr="",
            elapsed_ms=5.0,
        )

    monkeypatch.setattr(module, "_run_command", fake_run_command)

    summary = module.run_quality_gate(
        root=tmp_path,
        output_dir=output_dir,
        baseline_path=baseline_path,
        fail_on_new_vulns=True,
        python_exe=sys.executable,
        hotspot_paths=["src/ace_lite/orchestrator.py"],
    )

    assert summary["passed"] is True
    hotspot_checks = summary["hotspot_checks"]
    assert isinstance(hotspot_checks, list)
    assert [item["name"] for item in hotspot_checks] == list(module.HOTSPOT_CHECK_NAMES)
    assert hotspot_checks[0]["report_only"] is True
    assert hotspot_checks[0]["passed"] is False
    assert hotspot_checks[1]["passed"] is True


def test_quality_commands_include_skills_lint_before_mypy(tmp_path: Path) -> None:
    module = _load_script("run_quality_gate.py")
    commands = module._quality_commands(
        python_exe=sys.executable,
        coverage_json_path=tmp_path / "coverage.json",
    )

    names = [name for name, _command in commands]
    assert "skills_lint" in names
    assert names.index("skills_lint") < names.index("mypy")


def test_hotspot_mypy_commands_use_module_targets() -> None:
    module = _load_script("run_quality_gate.py")

    commands = module._quality_hotspot_commands(
        python_exe=sys.executable,
        hotspot_paths=["src/ace_lite/orchestrator.py"],
    )

    assert commands[0][0] == "ruff_hotspots"
    assert commands[0][1][-1] == "src/ace_lite/orchestrator.py"
    assert commands[1][0] == "mypy_hotspots"
    assert commands[1][1][3:] == [
        "ace_lite.orchestrator",
        "ace_lite.orchestrator_runtime_support_types",
        "ace_lite.orchestrator_runtime_finalization",
        "ace_lite.orchestrator_runtime_support",
        "ace_lite.cli_app.orchestrator_factory_support",
        "ace_lite.cli_app.orchestrator_factory",
    ]


def test_main_accepts_hotspot_path_arguments(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script("run_quality_gate.py")
    baseline_path = tmp_path / "baseline.json"
    baseline_path.write_text(json.dumps({"findings": []}), encoding="utf-8")
    hotspot_baseline_path = tmp_path / "hotspot-baseline.json"
    hotspot_baseline_path.write_text(
        json.dumps(
            {
                "mode": "report_only",
                "hotspots": [
                    {"path": "src/ace_lite/orchestrator.py"},
                    {"path": "src/ace_lite/plan_quick.py"},
                ],
            }
        ),
        encoding="utf-8",
    )
    output_dir = tmp_path / "out"

    def fake_run_command(*, name: str, command: list[str], cwd: Path):
        _ = cwd
        if name == "ci_trigger_health":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=0,
                stdout=_ci_health_ok_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "ci_main_tree_verified":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=0,
                stdout=_main_tree_ok_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "pip_audit":
            return module.CommandResult(
                name=name,
                command=command,
                returncode=0,
                stdout=json.dumps({"dependencies": []}),
                stderr="",
                elapsed_ms=7.0,
            )
        return module.CommandResult(
            name=name,
            command=command,
            returncode=0,
            stdout="ok",
            stderr="",
            elapsed_ms=5.0,
        )

    monkeypatch.setattr(module, "_run_command", fake_run_command)
    monkeypatch.setattr(
        module.sys,
        "argv",
        [
            "run_quality_gate.py",
            "--root",
            str(tmp_path),
            "--output-dir",
            str(output_dir),
            "--pip-audit-baseline",
            str(baseline_path),
            "--hotspot-baseline",
            str(hotspot_baseline_path),
            "--hotspot-path",
            "src/ace_lite/orchestrator.py",
            "--hotspot-path",
            "src/ace_lite/plan_quick.py",
        ],
    )

    exit_code = module.main()

    assert exit_code == 0
    summary = json.loads((output_dir / "summary.json").read_text(encoding="utf-8"))
    hotspot_checks = summary["hotspot_checks"]
    assert hotspot_checks[0]["command"][-2:] == [
        "src/ace_lite/orchestrator.py",
        "src/ace_lite/plan_quick.py",
    ]
    assert hotspot_checks[1]["command"][3:] == [
        "ace_lite.orchestrator",
        "ace_lite.plan_quick",
        "ace_lite.orchestrator_runtime_support_types",
        "ace_lite.orchestrator_runtime_finalization",
        "ace_lite.orchestrator_runtime_support",
        "ace_lite.cli_app.orchestrator_factory_support",
        "ace_lite.cli_app.orchestrator_factory",
        "ace_lite.plan_quick_strategies",
        "ace_lite.plan_quick_ranking",
    ]
    hotspot_paths = [item["path"] for item in summary["hotspot_summary"]["hotspots"]]
    assert hotspot_paths[:2] == [
        "src/ace_lite/orchestrator.py",
        "src/ace_lite/plan_quick.py",
    ]


def test_hotspot_mypy_commands_expand_runtime_and_benchmark_companions() -> None:
    module = _load_script("run_quality_gate.py")

    commands = module._quality_hotspot_commands(
        python_exe=sys.executable,
        hotspot_paths=[
            "src/ace_lite/runtime_settings.py",
            "src/ace_lite/benchmark/report.py",
        ],
    )

    assert commands[1][0] == "mypy_hotspots"
    assert commands[1][1][3:] == [
        "ace_lite.runtime_settings",
        "ace_lite.benchmark.report",
        "ace_lite.runtime_settings_projection",
        "ace_lite.runtime_settings_store",
        "ace_lite.benchmark.report_summary",
        "ace_lite.benchmark.report_observability",
    ]


def test_quality_commands_only_pass_skip_flag_when_opted_in(tmp_path: Path) -> None:
    module = _load_script("run_quality_gate.py")

    strict = dict(
        module._quality_commands(
            python_exe=sys.executable,
            coverage_json_path=tmp_path / "coverage.json",
        )
    )
    lenient = dict(
        module._quality_commands(
            python_exe=sys.executable,
            coverage_json_path=tmp_path / "coverage.json",
            allow_skip_missing_freeze_commit=True,
        )
    )

    assert "--allow-skip-missing-commit" not in strict["freeze_rebuild"]
    assert lenient["freeze_rebuild"] == [
        *strict["freeze_rebuild"],
        "--allow-skip-missing-commit",
    ]


def test_run_quality_gate_records_skipped_step_without_counting_it_as_passed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    module = _load_script("run_quality_gate.py")
    baseline_path = tmp_path / "baseline.json"
    baseline_path.write_text(json.dumps({"findings": []}), encoding="utf-8")
    output_dir = tmp_path / "out"
    skip_line = "SKIPPED: pinned commit 4e80ac2 not present (fetch unavailable)"

    def fake_run_command(*, name: str, command: list[str], cwd: Path):
        _ = (command, cwd)
        if name == "workflow_consistency":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=3,
                stdout=_consistency_skipped_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "ci_trigger_health":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=0,
                stdout=_ci_health_ok_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "ci_main_tree_verified":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=0,
                stdout=_main_tree_ok_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "pip_audit":
            return module.CommandResult(
                name=name,
                command=["pip-audit"],
                returncode=0,
                stdout=json.dumps({"dependencies": []}),
                stderr="",
                elapsed_ms=5.0,
            )
        if name == "freeze_rebuild":
            return module.CommandResult(
                name=name,
                command=["bash", "scripts/rebuild_freeze_4e80ac2.sh"],
                returncode=module.SKIP_EXIT_CODE,
                stdout=f"repo: .\n{skip_line}\n",
                stderr="",
                elapsed_ms=7.0,
            )
        return module.CommandResult(
            name=name,
            command=[name],
            returncode=0,
            stdout="ok",
            stderr="",
            elapsed_ms=8.0,
        )

    monkeypatch.setattr(module, "_run_command", fake_run_command)

    summary = module.run_quality_gate(
        root=tmp_path,
        output_dir=output_dir,
        baseline_path=baseline_path,
        fail_on_new_vulns=True,
        python_exe=sys.executable,
        include_hotspot_checks=False,
    )

    freeze_row = next(row for row in summary["commands"] if row["name"] == "freeze_rebuild")
    assert freeze_row["status"] == "skipped"
    assert freeze_row["passed"] is False
    assert freeze_row["returncode"] == module.SKIP_EXIT_CODE
    assert freeze_row["skip_reason"] == skip_line
    assert summary["skipped_checks"] == ["workflow_consistency", "freeze_rebuild"]
    assert summary["passed"] is True
    assert f"SKIPPED: freeze_rebuild did not run ({skip_line})" in capsys.readouterr().out

    report = module._build_markdown(summary)
    assert "| freeze_rebuild | SKIP | 3 |" in report
    assert "### Skipped Checks (not verified)" in report
    assert f"- freeze_rebuild: {skip_line}" in report
    assert "- Skipped checks: 2" in report


def test_run_quality_gate_fails_when_freeze_commit_missing_without_opt_in(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load_script("run_quality_gate.py")
    baseline_path = tmp_path / "baseline.json"
    baseline_path.write_text(json.dumps({"findings": []}), encoding="utf-8")

    def fake_run_command(*, name: str, command: list[str], cwd: Path):
        _ = (command, cwd)
        if name == "workflow_consistency":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=3,
                stdout=_consistency_skipped_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "ci_trigger_health":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=0,
                stdout=_ci_health_ok_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "ci_main_tree_verified":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=0,
                stdout=_main_tree_ok_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "pip_audit":
            return module.CommandResult(
                name=name,
                command=["pip-audit"],
                returncode=0,
                stdout=json.dumps({"dependencies": []}),
                stderr="",
                elapsed_ms=5.0,
            )
        if name == "freeze_rebuild":
            return module.CommandResult(
                name=name,
                command=["bash", "scripts/rebuild_freeze_4e80ac2.sh"],
                returncode=1,
                stdout="repo: .\n",
                stderr="FATAL: commit 4e80ac2 is not present\n",
                elapsed_ms=7.0,
            )
        return module.CommandResult(
            name=name,
            command=[name],
            returncode=0,
            stdout="ok",
            stderr="",
            elapsed_ms=8.0,
        )

    monkeypatch.setattr(module, "_run_command", fake_run_command)

    summary = module.run_quality_gate(
        root=tmp_path,
        output_dir=tmp_path / "out",
        baseline_path=baseline_path,
        fail_on_new_vulns=True,
        python_exe=sys.executable,
        include_hotspot_checks=False,
    )

    freeze_row = next(row for row in summary["commands"] if row["name"] == "freeze_rebuild")
    assert freeze_row["status"] == "failed"
    assert summary["skipped_checks"] == ["workflow_consistency"]
    assert summary["passed"] is False


def _ci_health_bootstrap_stdout() -> str:
    """Canned bootstrap payload: blocking disabled, nothing proven."""

    return (
        "CI gate: NOT VERIFIED (bootstrap) — 单独记账, 不计入通过数, 也不按失败算\n"
        + json.dumps(
            {
                "verdict": "bootstrap",
                "static": {"layer": "static", "ok": True, "missing": []},
                "liveness": {
                    "layer": "liveness",
                    "ok": False,
                    "status": "bootstrap",
                    "push_runs_7d": 0,
                    "phase": "bootstrap",
                    "bootstrap": True,
                    "bootstrap_invalid": False,
                    "conclusion": "CI gate: BOOTSTRAP — blocking disabled, push=DEAD, main-tree=UNVERIFIED",
                },
            }
        )
    )


def _main_tree_bootstrap_stdout() -> str:
    """Canned green report payload for a main tip nothing has verified yet."""

    return (
        "CI gate: UNVERIFIED-MAIN — main tip 9323676 从未出现在任何 PR run 的 head 里\n"
        "CI gate: NOT VERIFIED (bootstrap): main-tree=unverified_main — informational, blocking disabled\n"
        + json.dumps(
            {
                "layer": "main-tree",
                "ok": False,
                "status": "unverified_main",
                "main_sha": "9" * 40,
                "main_tree": "8" * 40,
                "verified_sha": "7" * 40,
                "verified_tree": "6" * 40,
                "verified_run_id": 52913689605,
                "phase": "bootstrap",
                "bootstrap": True,
                "bootstrap_invalid": False,
                "conclusion": "CI gate: UNVERIFIED-MAIN — main tip 9323676 从未出现在任何 PR run 的 head 里",
            }
        )
    )


def test_run_quality_gate_passes_under_a_legitimate_bootstrap(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Green is allowed for a legitimate bootstrap, but both rows stay NOT VERIFIED."""

    module = _load_script("run_quality_gate.py")
    baseline_path = tmp_path / "baseline.json"
    baseline_path.write_text(
        json.dumps({"findings": [{"package": "pip", "id": "CVE-2026-1703", "fix_versions": ["26.0"]}]}),
        encoding="utf-8",
    )

    def fake_run_command(*, name: str, command: list[str], cwd: Path):
        _ = (command, cwd)
        if name == "ci_trigger_health":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=5,
                stdout=_ci_health_bootstrap_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "ci_main_tree_verified":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=0,
                stdout=_main_tree_bootstrap_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "workflow_consistency":
            return module.CommandResult(
                name=name,
                command=[name],
                returncode=3,
                stdout=_consistency_skipped_stdout(),
                stderr="",
                elapsed_ms=1.0,
            )
        if name == "pip_audit":
            return module.CommandResult(
                name=name,
                command=["pip-audit"],
                returncode=1,
                stdout=_pip_payload(vuln_id="CVE-2026-1703"),
                stderr="",
                elapsed_ms=12.0,
            )
        return module.CommandResult(
            name=name,
            command=[name],
            returncode=0,
            stdout="ok",
            stderr="",
            elapsed_ms=8.0,
        )

    monkeypatch.setattr(module, "_run_command", fake_run_command)

    summary = module.run_quality_gate(
        root=tmp_path,
        output_dir=tmp_path / "out",
        baseline_path=baseline_path,
        fail_on_new_vulns=True,
        python_exe=sys.executable,
        include_hotspot_checks=False,
    )

    names = [row["name"] for row in summary["not_verified_checks"]]
    assert "ci_trigger_health" in names
    assert "ci_main_tree_verified" in names
    # The season explains the two rows and stops there: it fails nothing.
    assert summary["passed"] is True
    assert summary["not_verified_checks"]
    main_tree_row = next(
        row for row in summary["commands"] if row["name"] == "ci_main_tree_verified"
    )
    assert main_tree_row["status"] == "bootstrap"
    assert main_tree_row["passed"] is False
    assert "UNVERIFIED-MAIN" in main_tree_row["not_verified_reason"]
