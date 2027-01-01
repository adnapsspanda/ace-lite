from __future__ import annotations

# Fixed conclusion lines carry a full-width comma on purpose: they are the
# owner-facing text and must match byte for byte.
# ruff: noqa: RUF001
import importlib.util
import json
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

import pytest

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


@pytest.fixture(autouse=True)
def _no_ci_self_reference(monkeypatch: pytest.MonkeyPatch) -> None:
    """This suite runs *inside* CI, where the real run id and head are exported.

    Leaving them set would make "which run is me" depend on the job running the
    tests; every test that needs a self-reference sets it explicitly.
    """

    monkeypatch.delenv("GITHUB_RUN_ID", raising=False)
    monkeypatch.delenv("GITHUB_HEAD_SHA", raising=False)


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


def _write_carrier(root: Path, text: str) -> Path:
    path = root / ".github" / "ci-carrier.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


MAIN_SHA = "a" * 40
OLD_SHA = "b" * 40
OTHER_SHA = "c" * 40


def _fake_gh(  # type: ignore[no-untyped-def]
    monkeypatch: pytest.MonkeyPatch,
    module: Any,
    *,
    runs_by_event: dict[str, dict[str, Any]] | None = None,
    payload: dict[str, Any] | None = None,
    returncode: int = 0,
    stderr: str = "",
    raises: BaseException | None = None,
    base_sha: str | None = MAIN_SHA,
    base_sha_returncode: int = 0,
    trees: dict[str, str] | None = None,
    merged_prs: list[dict[str, Any]] | None = None,
    local_main_sha: str | None = None,
    fetched_main_sha: str | None = None,
    fetch_fails: bool = False,
) -> list[list[str]]:
    """Fake every external process, routing `actions/runs` by the event in the URL.

    Both channels are queried through the same CLI, so a single canned payload
    would make the two channels indistinguishable; the router keeps each event's
    answer its own.
    """

    calls: list[list[str]] = []
    state = {"fetched": False}

    def fake_run(command, **kwargs):  # type: ignore[no-untyped-def]
        calls.append(list(command))
        if raises is not None:
            raise raises
        text = " ".join(str(part) for part in command)
        if " fetch " in f" {text} ":
            # `git fetch origin <refspec>` into the scratch ref. A default run
            # fetches fine (as a networked runner does); `fetch_fails` simulates
            # a runner where *both* attempts fail.
            if fetch_fails:
                return subprocess.CompletedProcess(command, 128, "", "could not fetch")
            state["fetched"] = True
            return subprocess.CompletedProcess(command, 0, "", "")
        if "update-ref" in text:
            # The gate deletes the scratch ref again before deciding.
            state["deleted"] = True
            return subprocess.CompletedProcess(command, 0, "", "")
        if "ls-remote" in text:
            output = f"{base_sha}\trefs/heads/main\n" if base_sha else ""
            return subprocess.CompletedProcess(command, base_sha_returncode, output, "")
        if "rev-parse" in text:
            # No local object database in a tmp_path: every tree comes from gh,
            # exactly as in CI where only the checked-out commit is present.
            # `local_main_sha` opts into a stale local `origin/main` ref so the
            # anchor staleness check can be exercised; the scratch ref holds
            # `fetched_main_sha` (default: the carrier's main tip).
            if state["fetched"]:
                ref_sha = fetched_main_sha or base_sha or local_main_sha
            else:
                ref_sha = local_main_sha
            if ref_sha and "^{tree}" not in text:
                return subprocess.CompletedProcess(command, 0, f"{ref_sha}\n", "")
            return subprocess.CompletedProcess(command, 128, "", "not a git repository")
        if "commits/main" in text:
            output = f"{base_sha}\n" if base_sha else ""
            return subprocess.CompletedProcess(command, base_sha_returncode, output, "")
        if "git/commits/" in text:
            sha = text.split("git/commits/")[1].split()[0]
            tree = (trees or {}).get(sha, "")
            if not tree:
                return subprocess.CompletedProcess(command, 1, "", f"no tree for {sha}")
            return subprocess.CompletedProcess(command, 0, f"{tree}\n", "")
        if "pulls?state=closed" in text:
            # steady's two conditions are anchored on the last merged PR, so the
            # fake answers that lookup explicitly instead of leaving it to the
            # generic payload below.
            rows = merged_prs
            if rows is None:
                rows = [
                    {
                        "number": 1,
                        "head": PR_HEAD_SHA,
                        "merged_at": "2026-12-31T00:00:00Z",
                        "merge_commit": MAIN_SHA,
                    }
                ]
            return subprocess.CompletedProcess(command, 0, json.dumps(rows), "")
        if "actions/runs" in text and runs_by_event is not None:
            event = "push" if "event=push" in text else "pull_request"
            body = runs_by_event.get(event)
            if body is None:
                return subprocess.CompletedProcess(command, 1, "", "no such event")
            return subprocess.CompletedProcess(command, returncode, json.dumps(body), stderr)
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
    conclusion: str | None = None,
    run_id: int = 101,
    pr_head: str | None = None,
    status: str | None = None,
) -> dict[str, Any]:
    created = datetime.now(timezone.utc) - timedelta(days=days_ago)
    run: dict[str, Any] = {
        "id": run_id,
        "event": event,
        "head_branch": branch,
        "head_sha": sha,
        "created_at": created.strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    if conclusion is not None:
        run["conclusion"] = conclusion
    if status is not None:
        run["status"] = status
    if pr_head is not None:
        run["pull_requests"] = [{"head": {"sha": pr_head}}]
    return run


def _payload(runs: list[dict[str, Any]], total_count: int | None = None) -> dict[str, Any]:
    return {
        "total_count": len(runs) if total_count is None else total_count,
        "workflow_runs": runs,
    }


def _green_push_7d() -> dict[str, Any]:
    return _payload([_run(event="push", sha=MAIN_SHA)])


def _green_pr_7d() -> dict[str, Any]:
    return _payload([_run(event="pull_request", branch="feat/x", conclusion="success", run_id=202)])


def _main(module: Any, root: Path, *extra: str) -> int:
    return int(module.main(["--root", str(root), "--repo", "owner/name", *extra]))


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
# Liveness layer — push channel
# --------------------------------------------------------------------------


def test_liveness_push_dead_is_its_own_exit_code(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    calls = _fake_gh(
        monkeypatch,
        module,
        runs_by_event={"push": _payload([], total_count=0), "pull_request": _green_pr_7d()},
    )

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    # No carrier decision on file: a dead push channel is a hard red, never 5.
    assert "CI liveness: push=DEAD — 最近 7 天 0 次 push run on main" in out
    api_calls = [call for call in calls if call[:2] == ["gh", "api"]]
    push_calls = [call for call in api_calls if "event=push" in call[2]]
    assert len(push_calls) == 1
    assert "repos/owner/name/actions/runs" in push_calls[0][2]
    assert "branch=main" in push_calls[0][2]


def test_stale_runs_outside_window_are_dead(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={
            "push": _payload([_run(event="push", days_ago=9)]),
            "pull_request": _green_pr_7d(),
        },
    )

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert "push=DEAD" in out
    assert "最近 7 天 0 次 push run on main" in out


def test_release_and_dispatch_runs_do_not_count_as_liveness(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={
            "push": _payload(
                [
                    _run(event="push", branch="release/1.0"),
                    _run(event="workflow_dispatch", branch="main"),
                ]
            ),
            "pull_request": _green_pr_7d(),
        },
    )

    assert _main(module, tmp_path) == 3
    assert "push=DEAD" in capsys.readouterr().out


def test_gh_unavailable_is_unknown_not_a_pass(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(monkeypatch, module, raises=FileNotFoundError("gh"))

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert "CI liveness: UNKNOWN — 无法访问 GitHub API" in out


def test_gh_api_error_is_unknown_not_a_pass(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(monkeypatch, module, returncode=1, stderr="HTTP 401: Bad credentials")

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert "CI liveness: UNKNOWN — 无法访问 GitHub API" in out
    assert "Bad credentials" in out


def test_unselectable_provider_is_unverifiable(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    calls = _fake_gh(monkeypatch, module, runs_by_event={})

    assert _main(module, tmp_path, "--provider", "none") == 4
    out = capsys.readouterr().out
    assert "CI liveness: UNVERIFIABLE" in out
    # A carrier with no observable remote CI must never reach the API.
    assert calls == []


def test_all_green_exits_zero_and_reports_count(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={
            "push": _payload([_run(event="push", sha=MAIN_SHA), _run(event="push", days_ago=3)]),
            "pull_request": _green_pr_7d(),
        },
    )

    assert _main(module, tmp_path) == 0
    out = capsys.readouterr().out
    assert "CI static: OK" in out
    assert "CI liveness: push=OK — 最近 7 天 2 次 push run on main" in out


def test_json_payload_carries_both_layers_and_verdict(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={"push": _payload([_run(event="push")]), "pull_request": _green_pr_7d()},
    )

    assert _main(module, tmp_path, "--json") == 0
    payload = json.loads(capsys.readouterr().out)

    assert payload["static"]["layer"] == "static"
    assert payload["static"]["ok"] is True
    assert payload["liveness"]["layer"] == "liveness"
    assert payload["liveness"]["ok"] is True
    assert payload["liveness"]["push_runs_7d"] == 1
    assert payload["liveness"]["phase"] == ""
    assert payload["liveness"]["bootstrap"] is False
    assert payload["liveness"]["bootstrap_invalid"] is False
    assert payload["verdict"] == "ok"
    events = {item["event"]: item["status"] for item in payload["liveness"]["channels"]}
    assert events == {"push": "ok", "pull_request": "ok"}


def test_run_sha_mismatch_with_origin_main_is_stale(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={
            "push": _payload([_run(event="push", sha=OLD_SHA)]),
            "pull_request": _green_pr_7d(),
        },
        base_sha=MAIN_SHA,
    )

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert "push=STALE" in out


def test_sha_match_is_ok_even_with_older_runs_in_window(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={
            "push": _payload(
                [_run(event="push", sha=OLD_SHA, run_id=1), _run(event="push", sha=MAIN_SHA, run_id=2)]
            ),
            "pull_request": _green_pr_7d(),
        },
        base_sha=MAIN_SHA,
    )

    assert _main(module, tmp_path) == 0
    assert "CI liveness: push=OK — 最近 7 天 2 次 push run on main" in capsys.readouterr().out


def test_oldest_run_sha_does_not_define_liveness(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={
            "push": _payload(
                [
                    _run(event="push", sha=OLD_SHA, days_ago=6.0, run_id=1),
                    _run(event="push", sha=MAIN_SHA, days_ago=0.5, run_id=2),
                ]
            ),
            "pull_request": _green_pr_7d(),
        },
        base_sha=MAIN_SHA,
    )

    assert _main(module, tmp_path) == 0


def test_unresolvable_origin_main_sha_is_unknown_not_ok(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={"push": _payload([_run(event="push")]), "pull_request": _green_pr_7d()},
        base_sha=None,
        base_sha_returncode=1,
    )

    assert _main(module, tmp_path) == 3
    assert "push=UNKNOWN" in capsys.readouterr().out


def test_expect_sha_override_avoids_any_sha_lookup(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    calls = _fake_gh(
        monkeypatch,
        module,
        runs_by_event={"push": _payload([_run(event="push")]), "pull_request": _green_pr_7d()},
        base_sha=None,
        base_sha_returncode=1,
    )

    assert _main(module, tmp_path, "--expect-sha", MAIN_SHA) == 0
    assert not [call for call in calls if "ls-remote" in " ".join(call)]


# --------------------------------------------------------------------------
# Liveness layer — the bootstrap season and unverified
# --------------------------------------------------------------------------

CARRIER_BOOTSTRAP = "phase: bootstrap\n"
CARRIER_STEADY = "phase: steady\n"

TREE_MAIN = "1" * 40
TREE_OTHER = "2" * 40
PR_HEAD_SHA = "d" * 40


def _bootstrap_runs(*, pr_tree: str) -> dict[str, dict[str, Any]]:
    return {
        "push": _payload([], total_count=0),
        "pull_request": _payload(
            [_run(event="pull_request", branch="feat/x", conclusion="success", run_id=202, sha=PR_HEAD_SHA)]
        ),
    }


def _bootstrap_trees(pr_tree: str) -> dict[str, str]:
    return {MAIN_SHA: TREE_MAIN, PR_HEAD_SHA: pr_tree}


def _steady_runs(*, pr_runs: list[dict[str, Any]] | None = None) -> dict[str, dict[str, Any]]:
    """steady's happy shape: main's tip carries its own green merge push run.

    Condition 3 is about that one commit, so the fake has to hand the gate a push
    run whose head_sha is main's tip — a green run for some other commit is not
    evidence about this tip.
    """

    return {
        "push": _payload(
            [_run(event="push", sha=MAIN_SHA, conclusion="success", run_id=301)]
        ),
        "pull_request": _payload(
            pr_runs
            if pr_runs is not None
            else [
                _run(
                    event="pull_request",
                    branch="feat/x",
                    conclusion="success",
                    run_id=202,
                    sha=PR_HEAD_SHA,
                )
            ]
        ),
    }


def test_bootstrap_with_main_already_verified_is_no_longer_legitimate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The switch cannot outlive its reason: same tree on main and a PR head."""

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_BOOTSTRAP)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event=_bootstrap_runs(pr_tree=TREE_MAIN),
        trees=_bootstrap_trees(pr_tree=TREE_MAIN),
    )

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert (
        "CI carrier: bootstrap phase no longer legitimate — main already carries a verified tree"
        in out
    )
    assert "CI gate: BOOTSTRAP — blocking disabled" not in out


def test_bootstrap_while_main_is_unverified_reports_and_does_not_pass(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_BOOTSTRAP)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event=_bootstrap_runs(pr_tree=TREE_OTHER),
        trees=_bootstrap_trees(pr_tree=TREE_OTHER),
    )

    assert _main(module, tmp_path, "--json") == 5
    payload = json.loads(capsys.readouterr().out)
    assert payload["verdict"] == "bootstrap"
    assert payload["liveness"]["bootstrap"] is True
    # Not blocked is not passed: the dependency stays False so no summary can
    # ever add this run to the passed count.
    assert payload["liveness"]["ok"] is False
    assert payload["liveness"]["phase"] == "bootstrap"


def test_bootstrap_conclusion_lines_are_fixed_text(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_BOOTSTRAP)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event=_bootstrap_runs(pr_tree=TREE_OTHER),
        trees=_bootstrap_trees(pr_tree=TREE_OTHER),
    )

    assert _main(module, tmp_path) == 5
    out = capsys.readouterr().out
    assert "CI gate: BOOTSTRAP — blocking disabled, push=DEAD, main-tree=UNVERIFIED" in out
    assert "本 PR 未被阻断是因为 bootstrap，不是因为它通过了" in out


def test_steady_with_a_main_tree_mismatch_is_nonzero(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Condition 1 alone turns steady red.

    main's tree differs from the merged PR head tree, so the gate blocks:
    "were these exact contents ever verified?" is answered no. Conditions 2 and 3
    hold and print OK — the red is attributed to ① and to nothing else.
    """

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_STEADY)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event=_steady_runs(),
        trees=_bootstrap_trees(pr_tree=TREE_OTHER),
    )
    # Trees differ (via the fake gh above), so the squash-compat arm runs — and
    # the two patch ids differ too. The fallback must not turn a genuinely
    # different landing into OK. `_commit_tree` stays real (backed by the fake
    # gh): stubbing it would make both sides read the same tree and silently
    # pass condition ① through the strict-equality arm.
    monkeypatch.setattr(module, "_first_parent", lambda **_: OLD_SHA)
    monkeypatch.setattr(module, "_ensure_commit", lambda **_: True)
    main_side = {"n": 0}

    def fake_patch_id(*, root, base, head):  # type: ignore[no-untyped-def]
        main_side["n"] += 1
        return (PATCH_A, "") if main_side["n"] == 1 else (PATCH_B, "")

    monkeypatch.setattr(module, "_diff_patch_id", fake_patch_id)

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert "CI gate: BOOTSTRAP" not in out
    assert "CI gate: 条件 1/3 main tree — MISMATCH" in out
    assert "CI gate: 条件 2/3 pull_request — OK" in out
    assert "CI gate: 条件 3/3 push — OK" in out
    assert module.CONCLUSION_STEADY_OK not in out


def test_steady_passes_when_all_three_conditions_hold(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """steady + main tree verified + merged PR OK + main tip's push run green → 0."""

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_STEADY)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event=_steady_runs(),
        trees=_bootstrap_trees(pr_tree=TREE_MAIN),
    )

    assert _main(module, tmp_path) == 0
    out = capsys.readouterr().out
    assert "CI gate: 条件 1/3 main tree — OK" in out
    assert "CI gate: 条件 2/3 pull_request — OK" in out
    assert f"CI gate: 条件 3/3 push — OK：main tip {MAIN_SHA[:7]} 的合并 push run 301 成功" in out
    assert module.CONCLUSION_STEADY_OK in out


def test_steady_without_a_push_run_for_main_tip_is_nonzero(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Condition 3: a declared push trigger nobody ever saw fire is not verified.

    main's tip has no push run at all, so "the merge that produced this tip was
    pushed and seen green" is unanswered — steady blocks even though conditions
    1 and 2 hold. The criterion is this commit, not a window: a green push run
    for an older commit would not help, and is covered by the same line.
    """

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_STEADY)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={
            "push": _payload([], total_count=0),
            "pull_request": _steady_runs()["pull_request"],
        },
        trees=_bootstrap_trees(pr_tree=TREE_MAIN),
    )

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert "CI gate: 条件 1/3 main tree — OK" in out
    assert "CI gate: 条件 2/3 pull_request — OK" in out
    assert f"CI gate: 条件 3/3 push — FAILED：main tip {MAIN_SHA[:7]} 没有成功的 push run" in out
    assert module.CONCLUSION_STEADY_OK not in out


def test_steady_counts_only_the_push_run_for_main_tip(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A green push run on an older main commit, or on another branch, is not it."""

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_STEADY)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={
            "push": _payload(
                [
                    _run(event="push", sha=OLD_SHA, conclusion="success", run_id=302),
                    _run(event="push", branch="release/x", sha=MAIN_SHA, conclusion="success", run_id=303),
                ]
            ),
            "pull_request": _steady_runs()["pull_request"],
        },
        trees=_bootstrap_trees(pr_tree=TREE_MAIN),
    )

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert "CI gate: 条件 3/3 push — FAILED" in out


def test_steady_without_a_green_record_on_the_merged_pr_is_nonzero(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Condition 2: the most recently merged PR must carry an OK record.

    main's tree equals the merged PR's head tree (so condition 1 holds), but that
    head only ever ran to a red conclusion — the PR channel has no OK record and
    steady blocks. Content landing is not the same fact as the channel seeing it.
    """

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_STEADY)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={
            "push": _payload([_run(event="push", sha=MAIN_SHA, conclusion="success", run_id=301)]),
            "pull_request": _payload(
                [
                    _run(
                        event="pull_request",
                        branch="feat/y",
                        conclusion="failure",
                        run_id=204,
                        sha=OTHER_SHA,
                        days_ago=0.5,
                    ),
                ]
            ),
        },
        trees={MAIN_SHA: TREE_MAIN, PR_HEAD_SHA: TREE_OTHER, OTHER_SHA: TREE_MAIN},
        merged_prs=[
            {
                "number": 2,
                "head": OTHER_SHA,
                "merged_at": "2026-12-31T01:00:00Z",
                "merge_commit": MAIN_SHA,
            }
        ],
    )

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert "CI gate: 条件 1/3 main tree — OK" in out
    assert "CI gate: 条件 2/3 pull_request — FAILED" in out
    assert "CI gate: 条件 3/3 push — OK" in out
    assert "没有 OK 记录" in out
    assert f"(b) 合入 PR #2 head {OTHER_SHA[:7]} 在 pull_request 通道没有 OK 记录" in out
    assert module.CONCLUSION_STEADY_OK not in out


def test_steady_without_a_merged_pr_to_look_up_is_nonzero(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Condition ②(a): no merged PR can be read back from main's tip.

    Without a number there is no subject for (b) and nothing to compare in (c),
    so the line must say (a) rather than blaming the PR channel for a run it was
    never asked about.
    """

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_STEADY)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event=_steady_runs(),
        trees=_bootstrap_trees(pr_tree=TREE_MAIN),
        merged_prs=[],
    )

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert "CI gate: 条件 2/3 pull_request — FAILED" in out
    assert f"(a) 无法从 main tip {MAIN_SHA[:7]} 反查出对应的已合入 PR" in out
    assert module.CONCLUSION_STEADY_OK not in out


def test_steady_with_a_merge_commit_that_is_not_main_tip_is_nonzero(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Condition ②(c): a green merged PR that is *not* the merge behind main's tip.

    The PR channel's record is real (its head ran green), but main has moved on
    since, so this PR is history rather than "the most recent merge". Accepting it
    would let any old verified merge stand in for the current tip.
    """

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_STEADY)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event=_steady_runs(),
        trees=_bootstrap_trees(pr_tree=TREE_MAIN),
        merged_prs=[
            {
                "number": 4,
                "head": PR_HEAD_SHA,
                "merged_at": "2026-12-31T00:30:00Z",
                "merge_commit": OLD_SHA,
            }
        ],
    )

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert "CI gate: 条件 2/3 pull_request — FAILED" in out
    assert f"(c) 合入 PR #4 的 merge commit {OLD_SHA[:7]} != main tip {MAIN_SHA[:7]}" in out
    assert module.CONCLUSION_STEADY_OK not in out


def test_steady_ignores_a_red_run_on_the_open_pr_itself(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """All three conditions speak about the *merged* PR or main's tip, never this branch.

    A red run on the open branch is this gate's own history; letting it vote is
    how steady would turn permanently red by construction.
    """

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_STEADY)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={
            "push": _payload(
                [_run(event="push", sha=MAIN_SHA, conclusion="success", run_id=301)]
            ),
            "pull_request": _payload(
                [
                    _run(
                        event="pull_request",
                        branch="ci-carrier-steady",
                        conclusion="failure",
                        run_id=900,
                        sha="e" * 40,
                    ),
                    _run(
                        event="pull_request",
                        branch="feat/x",
                        conclusion="success",
                        run_id=202,
                        sha=PR_HEAD_SHA,
                        days_ago=1.0,
                    ),
                ]
            ),
        },
        trees=_bootstrap_trees(pr_tree=TREE_MAIN),
    )

    assert _main(module, tmp_path) == 0
    out = capsys.readouterr().out
    assert "CI gate: 条件 1/3 main tree — OK" in out
    assert "CI gate: 条件 2/3 pull_request — OK" in out
    assert "CI gate: 条件 3/3 push — OK" in out
    assert module.CONCLUSION_STEADY_OK in out


def test_steady_anchor_missing_main_tip_is_nonzero(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Anchor (i): with no readable main tip the anchor names (i) and blocks.

    A reader who only saw the condition lines might think "no tips compared"
    means "nothing to compare"; the anchor line has to say the anchor is absent.
    """

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_STEADY)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event=_steady_runs(),
        trees=_bootstrap_trees(pr_tree=TREE_MAIN),
        base_sha=None,
    )

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert "CI gate: 锚点 (i) main tip — 缺失" in out
    assert "缺 (i) main tip" in out


def test_steady_anchor_missing_merge_push_run_is_nonzero(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Anchor (ii): no push run for the tip means the anchor names (ii) and blocks."""

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_STEADY)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={
            "push": _payload([_run(event="push", sha=OLD_SHA, conclusion="success", run_id=302)]),
            "pull_request": _steady_runs()["pull_request"],
        },
        trees=_bootstrap_trees(pr_tree=TREE_MAIN),
    )

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert f"CI gate: 锚点 (ii) 合并 push run — 缺失：main tip {MAIN_SHA[:7]} 没有 push run" in out
    assert "缺 (ii) 合并 push run" in out


def test_steady_anchor_missing_main_tree_is_nonzero(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Anchor (iii): an unreadable tree for the tip names (iii) and blocks."""

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_STEADY)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event=_steady_runs(),
        # No tree for main's tip: only the PR head's tree is readable.
        trees={PR_HEAD_SHA: TREE_MAIN},
    )

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert f"CI gate: 锚点 (iii) main tree — 缺失：无法从 main tip {MAIN_SHA[:7]} 推出 tree" in out
    assert "缺 (iii) main tree" in out


def test_steady_stale_anchor_is_exit_3(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The observed main tip lags origin/main: a merge may have bypassed the PR.

    All three conditions are anchored on the *observed* tip, so they can be
    perfectly green while that tip is already history. The staleness line names
    both tips and the gate exits 3 instead of certifying a stale anchor.
    """

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_STEADY)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={
            "push": _payload(
                [_run(event="push", sha=OLD_SHA, conclusion="success", run_id=301)]
            ),
            "pull_request": _payload(
                [
                    _run(
                        event="pull_request",
                        branch="feat/x",
                        conclusion="success",
                        run_id=202,
                        sha=PR_HEAD_SHA,
                    )
                ]
            ),
        },
        trees={OLD_SHA: TREE_MAIN, PR_HEAD_SHA: TREE_MAIN},
        merged_prs=[
            {
                "number": 5,
                "head": PR_HEAD_SHA,
                "merged_at": "2026-12-31T03:00:00Z",
                "merge_commit": OLD_SHA,
            }
        ],
        local_main_sha=OLD_SHA,
        # The fetch confirms OLD_SHA instead of moving the ref: the checkout is
        # not stale *relative to itself*, but the tip is behind the remote HEAD
        # the API reports — the second way this check must fire.
        fetched_main_sha=OLD_SHA,
        base_sha=MAIN_SHA,
    )

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert "CI gate: 条件 1/3 main tree — OK" in out
    assert "CI gate: 条件 2/3 pull_request — OK" in out
    assert "CI gate: 条件 3/3 push — OK" in out
    assert (
        f"CI gate: 锚点陈旧 — main tip {OLD_SHA} 落后于 origin/main {MAIN_SHA}（合并可能绕过 PR）"
        in out
    )
    assert module.CONCLUSION_STEADY_OK not in out


def test_steady_stale_check_fails_when_both_fetch_attempts_fail(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """No usable fetch: the remote main cannot be determined, so steady is not decided.

    Falling back to "whatever ref we happen to have" would be judging on a guess:
    a checkout with no `origin/main` and no network has no trustworthy remote tip
    at all. The gate names the two failed attempts and blocks.
    """

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_STEADY)
    calls = _fake_gh(
        monkeypatch,
        module,
        runs_by_event=_steady_runs(),
        trees=_bootstrap_trees(pr_tree=TREE_MAIN),
        fetch_fails=True,
    )

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert "CI gate: 锚点陈旧检查 — 无法确定远端 main（两次 fetch 均失败）" in out
    # No guess: neither a judged tip nor a stale/fresh verdict is printed.
    assert "判定用 main tip" not in out
    assert "CI gate: 锚点陈旧 —" not in out
    assert "锚点陈旧检查 — OK" not in out
    assert module.CONCLUSION_STEADY_OK not in out
    # Both attempts were really made (forced refspec, then the plain one).
    fetch_calls = [" ".join(call) for call in calls if " fetch " in f" {' '.join(call)} "]
    assert len(fetch_calls) == 2
    assert "refs/heads/main:refs/ace-anchor/main" in fetch_calls[0]
    assert fetch_calls[0].lstrip().startswith("git") or " -C " in fetch_calls[0]


def test_steady_fetches_into_a_scratch_ref_and_cleans_it_up(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The fetch never rewrites the developer's `origin/main`, and the scratch ref goes away.

    A hand-run gate must not have silent side effects on someone else's refs, so
    main is fetched into `ANCHOR_REF` and that ref is deleted again before the
    verdict is printed.
    """

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_STEADY)
    calls = _fake_gh(
        monkeypatch,
        module,
        runs_by_event=_steady_runs(),
        trees=_bootstrap_trees(pr_tree=TREE_MAIN),
    )

    assert _main(module, tmp_path) == 0
    out = capsys.readouterr().out
    fetched = [" ".join(call) for call in calls if " fetch " in f" {' '.join(call)} "]
    assert fetched
    assert all(f"refs/heads/main:{module.ANCHOR_REF}" in call for call in fetched)
    assert not any("refs/remotes/origin/main" in call for call in fetched)
    assert any(
        "update-ref" in " ".join(call) and module.ANCHOR_REF in " ".join(call) for call in calls
    )
    assert f"CI gate: 锚点陈旧检查 — 判定用 main tip {MAIN_SHA[:7]}（来源：fetch 后 {module.ANCHOR_REF}）" in out


def test_steady_stale_check_fires_when_the_fetch_moves_origin_main(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The ref this run started from was behind: fetch moves it → exit 3.

    This is the case that proves the check is not dumb: a checkout whose
    `origin/main` sits at an older baseline is refreshed, the before/after pair
    is printed, and the gate fails instead of certifying a stale anchor.
    """

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_STEADY)
    _fake_gh(
        monkeypatch,
        module,
        # The PR run itself is green and every condition holds on the *fresh* tip.
        runs_by_event=_steady_runs(),
        trees=_bootstrap_trees(pr_tree=TREE_MAIN),
        local_main_sha=OLD_SHA,
        fetched_main_sha=MAIN_SHA,
    )

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert f"CI gate: 锚点陈旧检查 — fetch 前 origin/main {OLD_SHA[:7]}" in out
    assert f"，fetch 后 {module.ANCHOR_REF} {MAIN_SHA[:7]}（已前进）" in out
    assert (
        f"CI gate: 锚点陈旧检查 — 判定用 main tip {MAIN_SHA[:7]}"
        f"（来源：fetch 后 {module.ANCHOR_REF}）" in out
    )
    assert (
        f"CI gate: 锚点陈旧 — main tip {OLD_SHA} 落后于 origin/main {MAIN_SHA}（合并可能绕过 PR）"
        in out
    )


def _informational_line(label: str) -> str:
    return f"CI liveness: pull_request={label} (informational, self run excluded)"


def _bootstrap_with_pr_runs(*runs: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {"push": _payload([], total_count=0), "pull_request": _payload(list(runs))}


def test_bootstrap_reports_none_when_only_this_run_exists(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The gate's own run is named and skipped, so the line says NONE — not OK.

    "Do not consult the channel" was rejected: the self-reference is
    identifiable, so it is excluded precisely and the rest is still reported.
    """

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_BOOTSTRAP)
    monkeypatch.setenv("GITHUB_RUN_ID", "777")
    monkeypatch.setenv("GITHUB_HEAD_SHA", PR_HEAD_SHA)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event=_bootstrap_with_pr_runs(
            _run(
                event="pull_request",
                branch="feat/x",
                sha=PR_HEAD_SHA,
                run_id=777,
                status="in_progress",
            )
        ),
        trees=_bootstrap_trees(pr_tree=TREE_OTHER),
    )

    assert _main(module, tmp_path) == 5
    out = capsys.readouterr().out
    assert _informational_line("NONE") in out
    assert "CI gate: BOOTSTRAP — blocking disabled, push=DEAD, main-tree=UNVERIFIED" in out


def test_bootstrap_excludes_an_in_flight_sibling_for_the_same_head(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Not only "this run": any run for the current head without a verdict."""

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_BOOTSTRAP)
    monkeypatch.setenv("GITHUB_RUN_ID", "777")
    monkeypatch.setenv("GITHUB_HEAD_SHA", PR_HEAD_SHA)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event=_bootstrap_with_pr_runs(
            _run(
                event="pull_request",
                branch="feat/x",
                sha=PR_HEAD_SHA,
                run_id=888,
                status="in_progress",
            )
        ),
        trees=_bootstrap_trees(pr_tree=TREE_OTHER),
    )

    assert _main(module, tmp_path) == 5
    assert _informational_line("NONE") in capsys.readouterr().out


def test_bootstrap_reports_informational_ok_for_a_completed_green_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_BOOTSTRAP)
    monkeypatch.setenv("GITHUB_RUN_ID", "777")
    monkeypatch.setenv("GITHUB_HEAD_SHA", PR_HEAD_SHA)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event=_bootstrap_with_pr_runs(
            _run(
                event="pull_request",
                branch="feat/x",
                sha=PR_HEAD_SHA,
                run_id=888,
                conclusion="success",
                status="completed",
            )
        ),
        trees=_bootstrap_trees(pr_tree=TREE_OTHER),
    )

    assert _main(module, tmp_path) == 5
    out = capsys.readouterr().out
    assert _informational_line("OK") in out
    assert "CI gate: BOOTSTRAP — blocking disabled" in out


def test_bootstrap_reports_informational_failed_and_still_exits_5(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A red PR run is reported, and it still does not vote: exit stays 5."""

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_BOOTSTRAP)
    monkeypatch.setenv("GITHUB_RUN_ID", "777")
    monkeypatch.setenv("GITHUB_HEAD_SHA", PR_HEAD_SHA)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event=_bootstrap_with_pr_runs(
            _run(
                event="pull_request",
                branch="feat/x",
                sha=PR_HEAD_SHA,
                run_id=888,
                conclusion="failure",
                status="completed",
            )
        ),
        trees=_bootstrap_trees(pr_tree=TREE_OTHER),
    )

    assert _main(module, tmp_path) == 5
    out = capsys.readouterr().out
    assert _informational_line("FAILED") in out
    assert "CI gate: BOOTSTRAP — blocking disabled" in out


def test_steady_still_waits_with_pending_for_an_in_flight_run(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Regression: steady keeps its PENDING rule, from the same exclusion code."""

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_STEADY)
    monkeypatch.setenv("GITHUB_RUN_ID", "777")
    monkeypatch.setenv("GITHUB_HEAD_SHA", PR_HEAD_SHA)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={
            "push": _payload(
                [_run(event="push", sha=MAIN_SHA, conclusion="success", run_id=301)]
            ),
            "pull_request": _payload(
                [
                    _run(
                        event="pull_request",
                        branch="feat/x",
                        sha=PR_HEAD_SHA,
                        run_id=888,
                        status="in_progress",
                        pr_head=PR_HEAD_SHA,
                    )
                ]
            ),
        },
    )

    assert _main(module, tmp_path) == 0
    out = capsys.readouterr().out
    assert module.CONCLUSION_STEADY_PENDING in out
    # steady prints its three condition lines; the bootstrap block is not here.
    assert "CI gate: BOOTSTRAP" not in out
    assert "informational, self run excluded" not in out


def test_push_dead_without_carrier_file_is_hard_red(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A missing file is "no decision", never an implied bootstrap."""

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={"push": _payload([], total_count=0), "pull_request": _green_pr_7d()},
    )

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert "CI gate: BOOTSTRAP" not in out
    assert "carrier decision missing" in out


@pytest.mark.parametrize(
    "carrier_text",
    [
        "phase: BootStrap\n",  # case is not a synonym
        "phase: park\n",  # a season nobody defined
        "phase:\n",  # empty value: no default, no guessing
        "carrier: pr-only\ndecided_at: 2026-12-31T00:00:00Z\n",  # the retired waivers shape
        "phase: bootstrap\nwaivers:\n  - id: w1\n",  # A-plan entry point, deliberately absent
        "phase: bootstrap\nbootstrap_until: 2027-01-31\n",  # expiry-by-date, refused
        "phase: steady\nunknown_key: 1\n",
    ],
)
def test_invalid_carrier_file_is_a_configuration_error(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    carrier_text: str,
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, carrier_text)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={"push": _payload([], total_count=0), "pull_request": _green_pr_7d()},
    )

    assert _main(module, tmp_path) == 2
    err = capsys.readouterr().err
    assert "burst" not in err  # never silently treated as any phase
    assert "ci-carrier.yml" in err


def test_bootstrap_with_unreadable_api_is_unknown_not_blocking_disabled(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Legitimacy cannot be checked offline, so the season cannot be claimed."""

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_BOOTSTRAP)

    def fake_run(command, **kwargs):  # type: ignore[no-untyped-def]
        text = " ".join(str(part) for part in command)
        if "ls-remote" in text:
            return subprocess.CompletedProcess(command, 0, f"{MAIN_SHA}\trefs/heads/main\n", "")
        if "pull_request" in text and "actions/runs" in text:
            return subprocess.CompletedProcess(command, 1, "", "HTTP 502")
        return subprocess.CompletedProcess(command, 0, json.dumps(_payload([], total_count=0)), "")

    monkeypatch.setattr(module.subprocess, "run", fake_run)

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert "CI gate: BOOTSTRAP" not in out
    assert "pull_request=UNKNOWN" in out


def test_pull_request_channel_failed_is_reported_per_event(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={
            "push": _green_push_7d(),
            "pull_request": _payload(
                [_run(event="pull_request", branch="feat/x", conclusion="failure", run_id=303)]
            ),
        },
    )

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert "CI liveness: push=OK — 最近 7 天 1 次 push run on main" in out
    assert "CI liveness: pull_request=FAILED" in out


def test_in_progress_run_is_not_counted_as_failed(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The gate must not judge its own still-running pull_request run.

    Inside CI the newest run is the one executing the check itself: no
    conclusion yet. Treating that as failure made every PR red by construction.
    """

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={
            "push": _green_push_7d(),
            "pull_request": _payload(
                [
                    _run(event="pull_request", branch="feat/x", run_id=999),  # in progress
                    _run(event="pull_request", branch="feat/x", conclusion="success", run_id=202),
                ]
            ),
        },
    )

    assert _main(module, tmp_path) == 0
    out = capsys.readouterr().out
    assert "CI liveness: pull_request=OK — 最近一次 run 202" in out


def test_own_in_progress_run_for_the_new_head_is_pending_not_red(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The run asking the question must not answer "stale" about itself.

    When the PR head moves, the newest completed run covers the old head and the
    newest run overall covers the new head but is still executing — which is the
    gate's own run. Reporting STALE there makes quality red on every push.
    """

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={
            "push": _green_push_7d(),
            "pull_request": _payload(
                [
                    _run(
                        event="pull_request",
                        branch="feat/x",
                        days_ago=0.01,
                        sha="b" * 40,
                        run_id=999,
                        pr_head="b" * 40,
                    ),
                    _run(
                        event="pull_request",
                        branch="feat/x",
                        conclusion="success",
                        sha="a" * 40,
                        run_id=202,
                        # the API reports the PR's *current* head on every run
                        pr_head="b" * 40,
                    ),
                ]
            ),
        },
    )

    assert _main(module, tmp_path) == 0
    out = capsys.readouterr().out
    assert "CI liveness: pull_request=PENDING" in out
    assert "run 999" in out


def test_only_in_progress_runs_is_not_a_pass(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={
            "push": _green_push_7d(),
            "pull_request": _payload([_run(event="pull_request", branch="feat/x", run_id=999)]),
        },
    )

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert "pull_request=DEAD" in out


def test_pull_request_head_moved_after_run_is_stale(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={
            "push": _green_push_7d(),
            "pull_request": _payload(
                [
                    _run(
                        event="pull_request",
                        branch="feat/x",
                        conclusion="success",
                        sha=OTHER_SHA,
                        pr_head=MAIN_SHA,
                        run_id=404,
                    )
                ]
            ),
        },
    )

    assert _main(module, tmp_path) == 3
    assert "pull_request=STALE" in capsys.readouterr().out


# --------------------------------------------------------------------------
# Gate integration: bootstrap lands in "not verified", never in "passed"
# --------------------------------------------------------------------------


def _gate_result(module: Any, *, returncode: int, payload: dict[str, Any]) -> Any:
    return module.CommandResult(
        name=module.CI_TRIGGER_HEALTH_STEP,
        command=["python", module.CI_TRIGGER_HEALTH_SCRIPT],
        returncode=returncode,
        stdout=json.dumps(payload),
        stderr="",
        elapsed_ms=1.0,
    )


def _bootstrap_payload() -> dict[str, Any]:
    return {
        "verdict": "bootstrap",
        "static": {"layer": "static", "ok": True},
        "liveness": {
            "layer": "liveness",
            "ok": False,
            "status": "bootstrap",
            "push_runs_7d": 0,
            "phase": "bootstrap",
            "bootstrap": True,
            "bootstrap_invalid": False,
            "conclusion": (
                "CI gate: BOOTSTRAP — blocking disabled, push=DEAD, main-tree=UNVERIFIED\n"
                "本 PR 未被阻断是因为 bootstrap，不是因为它通过了"
            ),
            "carrier_decision": {"path": ".github/ci-carrier.yml", "phase": "bootstrap"},
            "channels": [
                {"event": "push", "status": "dead"},
                {"event": "pull_request", "status": "ok"},
            ],
        },
    }


def test_gate_puts_bootstrap_in_the_not_verified_bucket() -> None:
    module = _load_gate_module()

    record = module._ci_trigger_health_record(
        result=_gate_result(module, returncode=5, payload=_bootstrap_payload())
    )

    assert record["status"] == "bootstrap"
    # Never a pass: exit 5 disables blocking, it does not prove anything.
    assert record["passed"] is False
    assert "CI gate: BOOTSTRAP" in record["not_verified_reason"]
    assert record["ci_trigger_health"]["bootstrap"] is True
    assert record["ci_trigger_health"]["phase"] == "bootstrap"
    assert "degraded_reason" not in record


def test_gate_keeps_unverified_separate_from_bootstrap() -> None:
    module = _load_gate_module()

    record = module._ci_trigger_health_record(
        result=_gate_result(
            module,
            returncode=3,
            payload={
                "verdict": "unknown",
                "static": {"layer": "static", "ok": True},
                "liveness": {
                    "layer": "liveness",
                    "ok": False,
                    "status": "unknown",
                    "bootstrap": False,
                    "conclusion": "CI liveness: UNKNOWN — 无法访问 GitHub API",
                },
            },
        )
    )

    assert record["status"] == "unverified"
    assert record["ci_trigger_health"]["bootstrap"] is False


def test_gate_table_labels_bootstrap_as_not_verified() -> None:
    module = _load_gate_module()

    summary = {
        "commands": [
            {"name": module.CI_TRIGGER_HEALTH_STEP, "status": "bootstrap", "returncode": 5}
        ],
        "not_verified_checks": [{"name": module.CI_TRIGGER_HEALTH_STEP, "reason": "bootstrap"}],
    }

    markdown = module._build_markdown(summary)

    assert "| " + module.CI_TRIGGER_HEALTH_STEP + " | NOT VERIFIED |" in markdown
    assert "Degraded checks" not in markdown
    assert "### Not Verified Checks" in markdown


def test_gate_counts_not_verified_apart_from_skipped() -> None:
    module = _load_gate_module()

    summary = {
        "commands": [],
        "skipped_checks": [{"name": "a"}],
        "not_verified_checks": [{"name": "b"}, {"name": "c"}],
    }

    assert module._skipped_check_count(summary) == 1
    assert module._not_verified_check_count(summary) == 2
    assert not hasattr(module, "_degraded_check_count")


# --------------------------------------------------------------------------
# main-tree under the same season: accounting, never a pass and never a failure
# --------------------------------------------------------------------------


def _main_tree_payload(*, status: str, bootstrap: bool) -> dict[str, Any]:
    return {
        "layer": "main-tree",
        "ok": status == "ok",
        "status": status,
        "main_sha": "932367662ece15312474184ff0bcde26e1dd5013",
        "main_tree": "010ad5a2ace277a6ab6e2854848ee32d1efa2b13",
        "verified_sha": "f404cd792109591ca2afe84dc385504cb5b4d864",
        "verified_tree": "452df78778b3d2ab8f134242ee1e86fadcf800f8",
        "phase": "bootstrap" if bootstrap else "none",
        "bootstrap": bootstrap,
        "conclusion": "CI gate: UNVERIFIED-MAIN — main tip 9323676 从未出现在任何 PR run 的 head 里",
    }


def test_gate_puts_main_tree_bootstrap_in_the_not_verified_bucket() -> None:
    module = _load_gate_module()
    result = module.CommandResult(
        name=module.CI_MAIN_TREE_STEP,
        command=["python", module.CI_MAIN_TREE_SCRIPT],
        returncode=0,
        stdout=json.dumps(_main_tree_payload(status="unverified_main", bootstrap=True)),
        stderr="",
        elapsed_ms=1.0,
    )

    record = module._main_tree_record(result=result)

    assert record["status"] == "bootstrap"
    # Green in CI, but never counted as a pass: the whole reason is unverified.
    assert record["passed"] is False
    assert "CI gate: UNVERIFIED-MAIN" in record["not_verified_reason"]
    assert record["ci_main_tree"]["bootstrap"] is True


def test_gate_keeps_steady_main_tree_unverified_as_a_failure() -> None:
    module = _load_gate_module()
    result = module.CommandResult(
        name=module.CI_MAIN_TREE_STEP,
        command=["python", module.CI_MAIN_TREE_SCRIPT],
        returncode=6,
        stdout=json.dumps(_main_tree_payload(status="unverified_main", bootstrap=False)),
        stderr="",
        elapsed_ms=1.0,
    )

    record = module._main_tree_record(result=result)

    assert record["status"] == "failed"
    assert record["passed"] is False
    assert "not_verified_reason" not in record


# --------------------------------------------------------------------------
# Two steps, not one: the report step's own exit codes, and the CSV split
# --------------------------------------------------------------------------


def test_report_mode_goes_green_on_a_legitimate_bootstrap(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A green report step is allowed — silence is not: NOT VERIFIED is printed."""

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_BOOTSTRAP)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event=_bootstrap_runs(pr_tree=TREE_OTHER),
        trees=_bootstrap_trees(pr_tree=TREE_OTHER),
    )
    outputs = tmp_path / "github-output"

    assert (
        _main(module, tmp_path, "--mode", "report", "--github-output", str(outputs)) == 0
    )
    out = capsys.readouterr().out
    assert "CI gate: BOOTSTRAP — blocking disabled, push=DEAD, main-tree=UNVERIFIED" in out
    assert "本 PR 未被阻断是因为 bootstrap，不是因为它通过了" in out
    assert module.CONCLUSION_NOT_VERIFIED in out
    assert "phase=bootstrap" in outputs.read_text(encoding="utf-8")


def test_report_mode_without_a_carrier_file_is_no_decision_exit_3(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={"push": _payload([], total_count=0), "pull_request": _green_pr_7d()},
    )

    assert _main(module, tmp_path, "--mode", "report") == 3
    out = capsys.readouterr().out
    assert "CI carrier: no decision" in out


@pytest.mark.parametrize(
    "carrier_text",
    [
        "phase: park\n",
        "phase: bootstrap\nwaivers:\n  - id: w1\n",
        "phase: bootstrap\nbootstrap_until: 2027-01-31\n",
    ],
)
def test_report_mode_with_an_illegal_phase_is_exit_2(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    carrier_text: str,
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, carrier_text)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={"push": _payload([], total_count=0), "pull_request": _green_pr_7d()},
    )

    assert _main(module, tmp_path, "--mode", "report") == 2
    captured = capsys.readouterr()
    assert "ci-carrier.yml" in captured.err
    # It still reported: a red step has to say what it saw before it goes red.
    assert "CI liveness" in captured.out or "CI static" in captured.out


def test_report_mode_bootstrap_that_outlived_its_reason_is_exit_3(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_BOOTSTRAP)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event=_bootstrap_runs(pr_tree=TREE_MAIN),
        trees=_bootstrap_trees(pr_tree=TREE_MAIN),
    )

    assert _main(module, tmp_path, "--mode", "report") == 3
    out = capsys.readouterr().out
    assert (
        "CI carrier: bootstrap phase no longer legitimate — main already carries a verified tree"
        in out
    )
    assert module.CONCLUSION_NOT_VERIFIED not in out


def test_verdict_mode_votes_on_all_three_steady_conditions(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """The verdict step votes on the same three conditions as the report step.

    push is a hard condition again: a dead push channel means main's tip was
    never seen pushed, so the verdict blocks instead of labelling the line.
    """

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_STEADY)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={
            "push": _payload([], total_count=0),
            "pull_request": _green_pr_7d(),
        },
        trees={MAIN_SHA: TREE_MAIN},
        merged_prs=[
            {"number": 3, "head": MAIN_SHA, "merged_at": "2026-12-31T02:00:00Z", "merge_commit": MAIN_SHA}
        ],
    )

    assert _main(module, tmp_path, "--mode", "verdict") == 3
    out = capsys.readouterr().out
    assert "CI gate: 条件 1/3 main tree — OK" in out
    assert "CI gate: 条件 2/3 pull_request — OK" in out
    assert "CI gate: 条件 3/3 push — FAILED" in out
    assert module.CONCLUSION_STEADY_OK not in out
    assert module.CONCLUSION_NOT_VERIFIED not in out


def test_verdict_mode_passes_when_the_merge_push_run_is_green(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_STEADY)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event={
            "push": _payload(
                [_run(event="push", sha=MAIN_SHA, conclusion="success", run_id=301)]
            ),
            "pull_request": _green_pr_7d(),
        },
        trees={MAIN_SHA: TREE_MAIN},
        merged_prs=[
            {"number": 3, "head": MAIN_SHA, "merged_at": "2026-12-31T02:00:00Z", "merge_commit": MAIN_SHA}
        ],
    )

    assert _main(module, tmp_path, "--mode", "verdict") == 0
    out = capsys.readouterr().out
    assert module.CONCLUSION_STEADY_OK in out
    assert module.CONCLUSION_NOT_VERIFIED not in out


def _quality_steps() -> list[dict[str, Any]]:
    import yaml

    workflow = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "ci.yml"
    document = yaml.safe_load(workflow.read_text(encoding="utf-8"))
    return list(document["jobs"]["quality"]["steps"])


def test_ci_workflow_splits_report_and_verdict_steps() -> None:
    steps = _quality_steps()
    by_name = {step.get("name"): step for step in steps}

    report = by_name["CI trigger health report"]
    assert "--mode report" in str(report["run"])
    assert report["id"] == "ci_trigger_health_report"
    assert 'echo "CI trigger verdict: skipped: bootstrap phase"' in str(report["run"])
    assert "NOT VERIFIED" in str(report["run"])

    verdict = by_name["CI trigger health verdict"]
    assert "--mode verdict" in str(verdict["run"])
    # `if: false` on bootstrap, but named and readable rather than a grey check.
    assert verdict["if"] == (
        "steps.ci_trigger_health_report.outputs.phase != 'bootstrap'"
    )

    # The trigger section must never be touched by the two-step split.
    workflow = Path(__file__).resolve().parents[2] / ".github" / "workflows" / "ci.yml"
    import yaml

    document = yaml.safe_load(workflow.read_text(encoding="utf-8"))
    triggers = document.get(True) or document.get("on")
    assert "main" in triggers["push"]["branches"]
    assert "pull_request" in triggers
    assert "workflow_dispatch" in triggers


def test_ci_workflow_splits_main_tree_report_and_verdict_steps() -> None:
    """main-tree gets the same pair: a green report step, a blocking verdict step."""

    steps = _quality_steps()
    by_name = {step.get("name"): step for step in steps}

    report = by_name["CI main tree verified"]
    assert report["id"] == "ci_main_tree_report"
    assert "--mode report" in str(report["run"])
    assert '--github-summary "$GITHUB_STEP_SUMMARY"' in str(report["run"])
    assert 'echo "CI main tree verdict: skipped: bootstrap phase"' in str(report["run"])
    assert "NOT VERIFIED" in str(report["run"])
    # Both accounting rows must reach the step summary, not just one.
    assert "UNVERIFIED-MAIN is the reason this season exists" in str(report["run"])

    verdict = by_name["CI main tree verdict"]
    assert "--mode verdict" in str(verdict["run"])
    assert verdict["if"] == "steps.ci_main_tree_report.outputs.phase != 'bootstrap'"

    names = [step.get("name") for step in steps]
    assert names.index("CI main tree verified") < names.index("CI main tree verdict")


# --------------------------------------------------------------------------
# Condition ① under a squash merge: trees differ, the patch-id decides
# --------------------------------------------------------------------------

PATCH_A = "1" * 40
PATCH_B = "2" * 40


def _stub_condition_one_readers(
    monkeypatch: pytest.MonkeyPatch,
    module: Any,
    *,
    pr_tree: str,
    patch_ids: list[tuple[str, str]],
) -> list[tuple[str, str]]:
    """Stub the four git/gh readers `_main_tree_condition` asks for.

    `patch_ids` is consumed in call order: main side first, PR side second —
    the same order the real function uses.
    """

    monkeypatch.setattr(module, "_commit_tree", lambda **_: pr_tree)
    monkeypatch.setattr(module, "_first_parent", lambda **_: OLD_SHA)
    monkeypatch.setattr(module, "_ensure_commit", lambda **_: True)
    seen: list[tuple[str, str]] = []

    def fake_patch_id(*, root, base, head):  # type: ignore[no-untyped-def]
        seen.append((base, head))
        if len(seen) <= len(patch_ids):
            return patch_ids[len(seen) - 1]
        return "", "unexpected extra diff call"

    monkeypatch.setattr(module, "_diff_patch_id", fake_patch_id)
    return seen


def test_condition_one_accepts_a_squash_equivalent_patch_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Trees differ (the squash rewrote them) but the change is the same → OK.

    This is the case `main tree == pr head tree` can never cover, and the reason
    the patch-id fallback exists: without it every squashing repository would be
    stuck in bootstrap forever.
    """

    module = _load_script_module()
    seen = _stub_condition_one_readers(
        monkeypatch,
        module,
        pr_tree=TREE_OTHER,
        patch_ids=[(PATCH_A, ""), (PATCH_A, "")],
    )

    status, detail = module._main_tree_condition(
        root=Path("/nonexistent"),
        repo="owner/name",
        main_sha=MAIN_SHA,
        main_tree=TREE_MAIN,
        pr_head=PR_HEAD_SHA,
        pr_label="#1 ",
    )

    assert status == module.CONDITION_OK
    # Both sides were really compared, in the documented order.
    assert [call[1] for call in seen] == [MAIN_SHA, PR_HEAD_SHA]
    assert f"patch-id {PATCH_A} == {PATCH_A}" in detail


def test_condition_one_rejects_different_patch_ids(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Genuinely different content must stay a MISMATCH, not a lenient OK."""

    module = _load_script_module()
    _stub_condition_one_readers(
        monkeypatch,
        module,
        pr_tree=TREE_OTHER,
        patch_ids=[(PATCH_A, ""), (PATCH_B, "")],
    )

    status, detail = module._main_tree_condition(
        root=Path("/nonexistent"),
        repo="owner/name",
        main_sha=MAIN_SHA,
        main_tree=TREE_MAIN,
        pr_head=PR_HEAD_SHA,
        pr_label="#1 ",
    )

    assert status == module.CONDITION_MISMATCH
    # The printed conclusion line upper-cases the status, so this is the FAIL text.
    assert status.upper() == "MISMATCH"
    assert f"patch-id {PATCH_A} != {PATCH_B}" in detail


def test_condition_one_is_unknown_when_a_patch_id_is_missing(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Fail-closed: no id on either side is UNKNOWN, never OK."""

    module = _load_script_module()
    _stub_condition_one_readers(
        monkeypatch,
        module,
        pr_tree=TREE_OTHER,
        patch_ids=[("", "git patch-id produced no id"), ("", "git patch-id produced no id")],
    )

    status, detail = module._main_tree_condition(
        root=Path("/nonexistent"),
        repo="owner/name",
        main_sha=MAIN_SHA,
        main_tree=TREE_MAIN,
        pr_head=PR_HEAD_SHA,
        pr_label="#1 ",
    )

    assert status == module.CONDITION_UNKNOWN
    assert status != module.CONDITION_OK
    assert "取不到两侧" in detail


def test_diff_patch_id_has_no_id_when_patch_id_output_is_empty(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """An empty `git patch-id` run is no evidence, and says so."""

    module = _load_script_module()
    monkeypatch.setattr(
        module, "_exec", lambda command, **_kwargs: (0, "diff --git a/b b/b\n", "")
    )
    monkeypatch.setattr(
        module.subprocess,
        "run",
        lambda command, **_kwargs: subprocess.CompletedProcess(command, 0, "", ""),
    )

    patch_id, detail = module._diff_patch_id(
        root=Path("/nonexistent"), base=OLD_SHA, head=MAIN_SHA
    )

    assert patch_id == ""
    assert detail == "git patch-id produced no id"


def test_diff_patch_id_refuses_a_range_with_several_distinct_ids(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Several distinct ids mean "no single patch", so there is no evidence.

    `git patch-id` prints one line per commit in the diff. A range that still
    carries several commits yields several ids, and picking the first one would
    compare an arbitrary patch — which can turn a real mismatch into OK. The
    function must refuse instead, and the duplicate line here proves the
    counting is over *distinct* ids rather than raw lines.
    """

    module = _load_script_module()
    monkeypatch.setattr(
        module, "_exec", lambda command, **_kwargs: (0, "diff --git a/b b/b\n", "")
    )
    monkeypatch.setattr(
        module.subprocess,
        "run",
        lambda command, **_kwargs: subprocess.CompletedProcess(
            command, 0, f"{PATCH_A} 1\n{PATCH_B} 1\n{PATCH_A} 2\n", ""
        ),
    )

    patch_id, detail = module._diff_patch_id(
        root=Path("/nonexistent"), base=OLD_SHA, head=MAIN_SHA
    )

    assert patch_id == ""
    assert "2 distinct ids" in detail
    assert PATCH_A in detail and PATCH_B in detail


def test_steady_with_a_non_single_patch_id_is_nonzero(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """A multi-patch range is not evidence, so condition ① stays red.

    Trees differ, so the squash-compat arm runs; the ids cannot be boiled down
    to one, so the condition is UNKNOWN (never OK) and the gate exits non-zero.
    """

    module = _load_script_module()
    _write_workflow(tmp_path, WORKFLOW_FULL)
    _write_carrier(tmp_path, CARRIER_STEADY)
    _fake_gh(
        monkeypatch,
        module,
        runs_by_event=_steady_runs(),
        trees=_bootstrap_trees(pr_tree=TREE_OTHER),
    )
    monkeypatch.setattr(module, "_first_parent", lambda **_: OLD_SHA)
    monkeypatch.setattr(module, "_ensure_commit", lambda **_: True)
    monkeypatch.setattr(
        module,
        "_diff_patch_id",
        lambda **_: ("", f"git patch-id produced 2 distinct ids (not a single patch): {PATCH_A}, {PATCH_B}"),
    )

    assert _main(module, tmp_path) == 3
    out = capsys.readouterr().out
    assert "CI gate: 条件 1/3 main tree — UNKNOWN" in out
    assert "CI gate: 条件 1/3 main tree — OK" not in out
    assert "2 distinct ids" in out
    assert module.CONCLUSION_STEADY_OK not in out


# --------------------------------------------------------------------------
# Liveness: an abandoned PR's red run is not evidence about main
# --------------------------------------------------------------------------


def test_closed_unmerged_pr_failure_does_not_sink_the_pull_request_channel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failure on a PR closed without merging is dropped; a green one is kept."""

    module = _load_script_module()
    monkeypatch.setattr(
        module, "_closed_unmerged_pr_heads", lambda **_: ({OTHER_SHA}, "")
    )

    red = _run(
        event="pull_request",
        branch="feat/abandoned",
        sha=OTHER_SHA,
        conclusion="failure",
        run_id=404,
    )
    green = _run(
        event="pull_request",
        branch="feat/abandoned",
        sha=OTHER_SHA,
        conclusion="success",
        run_id=405,
    )

    kept = module._pull_request_runs_for_main(repo="owner/name", runs=[red, green])

    assert [item["id"] for item in kept] == [405]



# --------------------------------------------------------------------------
# In-flight runs stay visible; only finished failures on abandoned PRs go
# --------------------------------------------------------------------------


def test_in_flight_run_on_closed_unmerged_pr_is_kept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The docstring promises every in-flight run stays visible — keep it."""

    module = _load_script_module()
    monkeypatch.setattr(
        module, "_closed_unmerged_pr_heads", lambda **_: ({OTHER_SHA}, "")
    )

    in_flight = _run(
        event="pull_request",
        branch="feat/abandoned",
        sha=OTHER_SHA,
        run_id=406,
        status="in_progress",
    )

    kept = module._pull_request_runs_for_main(repo="owner/name", runs=[in_flight])

    assert [item["id"] for item in kept] == [406]


def test_finished_failed_run_on_closed_unmerged_pr_is_dropped(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Only a finished, failed run from an unmerged PR is counter-evidence."""

    module = _load_script_module()
    monkeypatch.setattr(
        module, "_closed_unmerged_pr_heads", lambda **_: ({OTHER_SHA}, "")
    )

    red = _run(
        event="pull_request",
        branch="feat/abandoned",
        sha=OTHER_SHA,
        conclusion="failure",
        run_id=407,
    )
    cancelled = _run(
        event="pull_request",
        branch="feat/abandoned",
        sha=OTHER_SHA,
        conclusion="cancelled",
        run_id=408,
    )

    kept = module._pull_request_runs_for_main(repo="owner/name", runs=[red, cancelled])

    assert kept == []


def test_degraded_closed_unmerged_lookup_is_stamped_on_kept_runs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A failed lookup filters nothing, but the degradation must be visible."""

    module = _load_script_module()
    monkeypatch.setattr(
        module, "_closed_unmerged_pr_heads", lambda **_: (set(), "gh api exited 1")
    )

    red = _run(
        event="pull_request",
        branch="feat/abandoned",
        sha=OTHER_SHA,
        conclusion="failure",
        run_id=409,
    )

    kept = module._pull_request_runs_for_main(repo="owner/name", runs=[red])

    assert [item["id"] for item in kept] == [409]
    note = kept[0]["_filter_note"]
    assert "closed-unmerged PR filter degraded" in note
    assert "gh api exited 1" in note


def test_pull_request_channel_surfaces_a_degraded_filter_in_its_detail(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The degradation reaches the reader of the channel result, not just the run."""

    module = _load_script_module()
    monkeypatch.setattr(
        module, "_closed_unmerged_pr_heads", lambda **_: (set(), "gh api exited 1")
    )
    monkeypatch.setattr(module, "_current_head_sha", lambda runs: "")
    monkeypatch.setattr(module, "_github_run_id", lambda: None)

    class _Carrier:
        name = "gh"
        carrier = module.CARRIER_GITHUB

        def fetch_runs(self, *, repo, event, branch=None, per_page=module.PER_PAGE):  # type: ignore[no-untyped-def]
            return True, _payload([_run(event=event, branch="feat/x", conclusion="success", run_id=410)]), ""

        def resolve_base_sha(self, *, repo):  # type: ignore[no-untyped-def]
            return MAIN_SHA, ""

    result = module._pull_request_channel(
        carrier=_Carrier(), repo="owner/name", window_days=7, now=None
    )

    assert result.status == module.STATUS_OK
    assert "closed-unmerged PR filter degraded" in result.detail
    assert "gh api exited 1" in result.detail
