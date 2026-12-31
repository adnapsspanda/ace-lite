from __future__ import annotations

from pathlib import Path

import yaml

CI_WORKFLOW = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "ci.yml"


def _workflow() -> dict:
    return yaml.safe_load(CI_WORKFLOW.read_text(encoding="utf-8"))


def _jobs() -> dict:
    jobs = _workflow().get("jobs") or {}
    assert isinstance(jobs, dict)
    return jobs


def test_required_quality_job_runs_on_every_pull_request() -> None:
    quality = _jobs()["quality"]
    condition = str(quality.get("if") or "")

    # A label gate would mean the default PR path has no required check at all.
    assert "run-quality" not in condition
    assert "pull_request" in condition


def test_quality_job_runs_both_ci_liveness_steps() -> None:
    steps = _jobs()["quality"]["steps"]
    names = [str(step.get("name") or "") for step in steps]
    commands = " ".join(str(step.get("run") or "") for step in steps)

    # Two steps, not one: the report step may be green during a legitimate
    # bootstrap, the verdict step is the one that blocks (and skips itself,
    # named, during bootstrap).
    assert "CI trigger health report" in names
    assert "CI trigger health verdict" in names
    assert "CI main tree verified" in names
    assert "scripts/check_ci_trigger_health.py" in commands
    assert "scripts/check_main_tree_verified.py" in commands
    # Order matters: a dead channel is reported before the stricter tree check.
    assert names.index("CI trigger health report") < names.index("CI main tree verified")
    assert names.index("CI trigger health verdict") < names.index("CI main tree verified")


def test_trigger_section_still_declares_all_three_triggers() -> None:
    triggers = _workflow().get("on") or _workflow().get(True) or {}

    assert "push" in triggers
    assert triggers["push"]["branches"] == ["main", "release/**"]
    assert "pull_request" in triggers
    assert "workflow_dispatch" in triggers
