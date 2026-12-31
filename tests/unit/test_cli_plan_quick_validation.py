from __future__ import annotations

from pathlib import Path

from click.testing import CliRunner

from ace_lite.cli_app.commands.plan_quick import plan_quick_command


def _run(tmp_path: Path, *args: str):
    runner = CliRunner()
    return runner.invoke(plan_quick_command, ["--query", "demo", "--root", str(tmp_path), *args])


def test_plan_quick_rejects_out_of_range_top_k(tmp_path: Path) -> None:
    result = _run(tmp_path, "--top-k", "101")

    assert result.exit_code == 2
    assert "--top-k must be between 1 and 100, got 101" in result.output


def test_plan_quick_rejects_missing_root(tmp_path: Path) -> None:
    missing = tmp_path / "absent"
    runner = CliRunner()
    result = runner.invoke(plan_quick_command, ["--query", "demo", "--root", str(missing)])

    assert result.exit_code == 2
    assert f"Directory does not exist: {missing}" in result.output
