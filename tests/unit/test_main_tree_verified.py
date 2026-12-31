from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

# ruff: noqa: RUF001 (fixed conclusion lines carry full-width characters)

MAIN_SHA = "a" * 40
MAIN_TREE = "1" * 40
SQUASH_SHA = "b" * 40
OLD_SHA = "c" * 40
OLD_TREE = "2" * 40


def _load(module_name: str = "check_main_tree_verified") -> Any:
    script_path = (
        Path(__file__).resolve().parents[2] / "scripts" / "check_main_tree_verified.py"
    )
    spec = importlib.util.spec_from_file_location(module_name, script_path)
    if spec is None or spec.loader is None:
        raise AssertionError("failed to load check_main_tree_verified.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _run(*, sha: str, conclusion: str = "success", run_id: int = 1, pr: int = 7) -> dict[str, Any]:
    return {
        "id": run_id,
        "head_sha": sha,
        "conclusion": conclusion,
        "event": "pull_request",
        "pull_requests": [{"number": pr}],
    }


def _check(module: Any, **kwargs: Any) -> Any:
    base: dict[str, Any] = {
        "repo": "owner/name",
        "main_sha": MAIN_SHA,
        "main_tree": MAIN_TREE,
        "root": None,
    }
    base.update(kwargs)
    return module.check_main_tree(**base)


def test_same_commit_is_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _load()
    monkeypatch.setattr(module, "_ancestor_diagnostic", lambda **_: "")

    result = _check(
        module,
        runs=[_run(sha=MAIN_SHA)],
        verified=[{"sha": MAIN_SHA, "tree": MAIN_TREE, "run_id": 9, "pr": 12}],
    )

    assert result.status == "ok"
    assert result.exit_code == 0
    assert result.verified_pr == 12
    assert "CI gate: OK" in result.conclusion_line()


def test_squash_merge_with_same_tree_is_ok(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _load()
    monkeypatch.setattr(module, "_ancestor_diagnostic", lambda **_: "")

    result = _check(
        module,
        runs=[_run(sha=SQUASH_SHA)],
        verified=[{"sha": SQUASH_SHA, "tree": MAIN_TREE, "run_id": 3, "pr": 4}],
    )

    assert result.exit_code == 0
    assert "同树/同提交" in result.conclusion_line()


def test_ancestor_of_verified_commit_is_not_a_pass(monkeypatch: pytest.MonkeyPatch) -> None:
    """The vacuous pass: main is an ancestor of a newer verified PR head.

    Something was verified, but not main's tip — the content drifted. That is
    STALE (exit 3), never OK, and the ancestor fact is diagnostic only.
    """

    module = _load()
    monkeypatch.setattr(
        module,
        "_ancestor_diagnostic",
        lambda **_: "verified head 是 main tip 的后代（main 落后于已验证明细）",
    )

    result = _check(
        module,
        runs=[_run(sha=SQUASH_SHA)],
        verified=[{"sha": SQUASH_SHA, "tree": OLD_TREE, "run_id": 5, "pr": 6}],
    )

    assert result.status in {"stale", "unverified_main"}
    assert result.exit_code in {3, 6}
    assert result.ok is False
    assert "CI gate: OK" not in result.conclusion_line()
    assert "后代" in result.ancestor_note


def test_no_pr_runs_is_unverified_main(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _load()
    monkeypatch.setattr(module, "_ancestor_diagnostic", lambda **_: "")

    result = _check(module, runs=[], verified=[])

    assert result.status == "unverified_main"
    assert result.exit_code == 6
    assert "CI gate: UNVERIFIED-MAIN" in result.conclusion_line()
    assert MAIN_SHA[:7] in result.conclusion_line()


def test_main_head_without_green_run_is_stale_not_vacuous_ok(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load()
    monkeypatch.setattr(module, "_ancestor_diagnostic", lambda **_: "")

    # The run for main's head is red, so nothing verified this tree.
    result = _check(
        module,
        runs=[_run(sha=MAIN_SHA, conclusion="failure")],
        verified=[],
    )

    assert result.exit_code == 3
    assert result.status == "stale"


def test_unreadable_api_is_stale_exit_with_unknown_conclusion(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    module = _load()

    def fake_list(**_: Any) -> tuple[bool, list[dict[str, Any]], str]:
        return False, [], "gh api failed: HTTP 401"

    monkeypatch.setattr(module, "list_pr_runs", fake_list)

    result = _check(module)

    assert result.status == "unknown"
    assert result.exit_code == 3
    assert "CI gate: UNKNOWN — 无法读取 GitHub API" in result.conclusion_line()
    assert "HTTP 401" in result.detail


def test_payload_carries_both_shas_and_trees(monkeypatch: pytest.MonkeyPatch) -> None:
    module = _load()
    monkeypatch.setattr(module, "_ancestor_diagnostic", lambda **_: "")

    result = _check(
        module,
        runs=[_run(sha=MAIN_SHA, run_id=77)],
        verified=[{"sha": MAIN_SHA, "tree": MAIN_TREE, "run_id": 77, "pr": 8}],
    )
    payload = result.to_payload()

    assert payload["layer"] == "main-tree"
    assert payload["status"] == "ok"
    assert payload["main_sha"] == MAIN_SHA
    assert payload["main_tree"] == MAIN_TREE
    assert payload["verified_sha"] == MAIN_SHA
    assert payload["verified_tree"] == MAIN_TREE
    assert payload["verified_run_id"] == 77
    assert payload["exit_code"] == 0
    assert json.dumps(payload)  # serialisable


def test_main_writes_json_after_the_conclusion_line(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    module = _load()

    monkeypatch.setattr(
        module,
        "check_main_tree",
        lambda **_: module.TreeResult(
            ok=False, status="unverified_main", main_sha=MAIN_SHA, detail="not in any PR head"
        ),
    )

    code = module.main(["--root", ".", "--repo", "owner/name", "--json"])

    out = capsys.readouterr().out
    assert code == 6
    assert "CI gate: UNVERIFIED-MAIN" in out
    payload = json.loads(out.strip().splitlines()[-1])
    assert payload["status"] == "unverified_main"
