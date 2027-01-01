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
        # Injected so unit tests never reach the network. An empty map means
        # "no merged PR's merge_commit_sha matches", not "could not ask".
        "merged_prs": {},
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
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    module = _load()

    monkeypatch.setattr(
        module,
        "check_main_tree",
        lambda **_: module.TreeResult(
            ok=False, status="unverified_main", main_sha=MAIN_SHA, detail="not in any PR head"
        ),
    )

    # A root without a carrier file: no season, so UNVERIFIED-MAIN still blocks.
    code = module.main(["--root", str(tmp_path), "--repo", "owner/name", "--json"])

    out = capsys.readouterr().out
    assert code == 6
    assert "CI gate: UNVERIFIED-MAIN" in out
    payload = json.loads(out.strip().splitlines()[-1])
    assert payload["status"] == "unverified_main"


# --------------------------------------------------------------------------
# The bootstrap season, applied to main-tree
# --------------------------------------------------------------------------


def _write_carrier(root: Path, text: str) -> None:
    carrier = root / ".github" / "ci-carrier.yml"
    carrier.parent.mkdir(parents=True, exist_ok=True)
    carrier.write_text(text, encoding="utf-8")


def _stub_tree(
    module: Any,
    monkeypatch: pytest.MonkeyPatch,
    *,
    status: str,
) -> None:
    monkeypatch.setattr(
        module,
        "check_main_tree",
        lambda **_: module.TreeResult(
            ok=status == module.STATUS_OK,
            status=status,
            main_sha=MAIN_SHA,
            main_tree=MAIN_TREE,
            verified_sha=OLD_SHA,
            verified_tree=OLD_TREE,
            verified_run_id=42,
            detail="main tip 9323676 从未出现在任何 PR run 的 head 里",
        ),
    )


def test_report_mode_is_green_on_a_legitimate_bootstrap(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    module = _load()
    _write_carrier(tmp_path, "phase: bootstrap\n")
    _stub_tree(module, monkeypatch, status=module.STATUS_UNVERIFIED_MAIN)
    outputs = tmp_path / "out"

    code = module.main(
        ["--root", str(tmp_path), "--mode", "report", "--github-output", str(outputs), "--json"]
    )

    out = capsys.readouterr().out
    # The conclusion line is unchanged — only blocking moved.
    assert code == 0
    assert "CI gate: UNVERIFIED-MAIN" in out
    assert "NOT VERIFIED (bootstrap):" in out
    assert "phase=bootstrap" in outputs.read_text(encoding="utf-8")
    payload = json.loads(out.strip().splitlines()[-1])
    assert payload["bootstrap"] is True
    assert payload["exit_code"] == 0
    assert payload["mode"] == "report"


def test_verdict_mode_is_green_for_the_same_legitimate_bootstrap(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    module = _load()
    _write_carrier(tmp_path, "phase: bootstrap\n")
    _stub_tree(module, monkeypatch, status=module.STATUS_UNVERIFIED_MAIN)

    assert module.main(["--root", str(tmp_path), "--mode", "verdict"]) == 0


def test_report_mode_without_a_carrier_file_is_exit_3_and_says_so(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    module = _load()
    _stub_tree(module, monkeypatch, status=module.STATUS_UNVERIFIED_MAIN)

    code = module.main(["--root", str(tmp_path), "--mode", "report"])

    out = capsys.readouterr().out
    assert code == 3
    assert "CI carrier: no decision" in out


@pytest.mark.parametrize(
    "carrier_text",
    [
        "phase: bootstrap\nwaivers:\n  - id: w1\n",
        "phase: bootstrap\nbootstrap_until: 2027-01-31\n",
    ],
)
def test_report_mode_with_an_illegal_carrier_is_exit_2(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, carrier_text: str
) -> None:
    module = _load()
    _write_carrier(tmp_path, carrier_text)
    _stub_tree(module, monkeypatch, status=module.STATUS_UNVERIFIED_MAIN)

    assert module.main(["--root", str(tmp_path), "--mode", "report"]) == 2


def test_bootstrap_that_outlived_its_reason_is_exit_3_and_named(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str], tmp_path: Path
) -> None:
    module = _load()
    _write_carrier(tmp_path, "phase: bootstrap\n")
    _stub_tree(module, monkeypatch, status=module.STATUS_OK)

    code = module.main(["--root", str(tmp_path), "--mode", "report"])

    out = capsys.readouterr().out
    assert code == 3
    assert (
        "CI carrier: bootstrap phase no longer legitimate — main already carries a verified tree"
        in out
    )


@pytest.mark.parametrize(
    ("status", "expected"),
    [
        ("ok", 0),
        ("stale", 3),
        ("unknown", 3),
        ("unverified_main", 6),
    ],
)
def test_steady_keeps_the_original_verdicts(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, status: str, expected: int
) -> None:
    module = _load()
    _write_carrier(tmp_path, "phase: steady\n")
    _stub_tree(module, monkeypatch, status=status)

    assert module.main(["--root", str(tmp_path), "--mode", "report"]) == expected
    assert module.main(["--root", str(tmp_path), "--mode", "verdict"]) == expected


# --------------------------------------------------------------------------
# The three shapes a verified PR can reach main in: (a) same tree,
# (b) squash with equal patch-ids, (c) merge_commit_sha == main tip
# --------------------------------------------------------------------------

BASE_SHA = "d" * 40
PR_HEAD_SHA = "b" * 40
PATCH_ID = "f" * 40


def test_same_tree_as_a_pr_head_is_ok_with_pr_and_tree_evidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """(a) main's tree equals a green PR head's tree, the shas differ."""

    module = _load()
    monkeypatch.setattr(module, "_ancestor_diagnostic", lambda **_: "")

    result = _check(
        module,
        runs=[_run(sha=SQUASH_SHA)],
        verified=[{"sha": SQUASH_SHA, "tree": MAIN_TREE, "run_id": 3, "pr": 4}],
    )

    assert result.status == "ok"
    assert result.exit_code == 0
    assert result.verified_pr == 4
    assert "条件 (a) 同树" in result.evidence
    assert "#4" in result.evidence
    assert MAIN_TREE in result.evidence


def test_squash_with_equal_patch_id_is_ok_and_prints_both_ids(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """(b) main's parent is the PR's base and the patches are identical."""

    module = _load()
    monkeypatch.setattr(module, "_ancestor_diagnostic", lambda **_: "")
    monkeypatch.setattr(module, "_first_parent", lambda **_: BASE_SHA)
    monkeypatch.setattr(
        module, "_diff_patch_id", lambda **_: (PATCH_ID, "")
    )

    result = _check(
        module,
        root=tmp_path,
        runs=[_run(sha=PR_HEAD_SHA)],
        verified=[
            {
                "sha": PR_HEAD_SHA,
                "tree": OLD_TREE,  # deliberately different: squash rewrote it
                "run_id": 5,
                "pr": 6,
                "base": BASE_SHA,
            }
        ],
    )

    assert result.status == "ok"
    assert result.exit_code == 0
    assert result.verified_pr == 6
    assert "条件 (b) squash" in result.evidence
    assert f"patch-id {PATCH_ID} == {PATCH_ID}" in result.evidence


def test_merge_commit_sha_equal_to_main_tip_is_ok_with_pr_number(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """(c) main's tip is the merge_commit_sha of a merged PR."""

    module = _load()
    monkeypatch.setattr(module, "_ancestor_diagnostic", lambda **_: "")

    result = _check(
        module,
        runs=[_run(sha=PR_HEAD_SHA)],
        verified=[{"sha": PR_HEAD_SHA, "tree": OLD_TREE, "run_id": 7, "pr": 6}],
        merged_prs={MAIN_SHA: 6},
    )

    assert result.status == "ok"
    assert result.exit_code == 0
    assert result.verified_pr == 6
    assert "条件 (c) merge-commit" in result.evidence
    assert MAIN_SHA in result.evidence


def test_merge_commit_sha_on_main_tip_without_a_green_pr_run_is_not_ok(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """(c) alone is not enough: a merged PR whose CI never ran green must fail.

    `merge_commit_sha == main tip` only proves the PR landed there. If that PR
    owns no successful pull_request run, the tip was never verified by a green
    run, so shape (c) must not report OK.
    """

    module = _load()
    monkeypatch.setattr(module, "_ancestor_diagnostic", lambda **_: "")

    result = _check(
        module,
        runs=[_run(sha=PR_HEAD_SHA, conclusion="failure")],
        verified=[],
        merged_prs={MAIN_SHA: 6},
    )

    assert result.ok is False
    assert result.exit_code != 0
    assert result.status == module.STATUS_UNVERIFIED_MAIN
    assert "条件 (c) merge-commit" not in result.evidence


def test_merge_commit_sha_for_a_different_pr_than_the_green_run_is_not_ok(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The green run must belong to the *merged* PR, not merely exist."""

    module = _load()
    monkeypatch.setattr(module, "_ancestor_diagnostic", lambda **_: "")

    result = _check(
        module,
        runs=[_run(sha=PR_HEAD_SHA)],
        # PR 6 is the merge_commit_sha owner; the only green run is PR 7.
        verified=[{"sha": PR_HEAD_SHA, "tree": OLD_TREE, "run_id": 7, "pr": 7}],
        merged_prs={MAIN_SHA: 6},
    )

    assert result.ok is False
    assert result.exit_code != 0
    assert result.status == module.STATUS_UNVERIFIED_MAIN


def test_squash_is_ok_after_main_moved_past_the_pr_base(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """(b) main advanced after the PR's base: still OK when patch-ids agree."""

    module = _load()
    monkeypatch.setattr(module, "_ancestor_diagnostic", lambda **_: "")
    monkeypatch.setattr(module, "_first_parent", lambda **_: MAIN_SHA)
    monkeypatch.setattr(
        module,
        "_is_ancestor",
        lambda *, root, ancestor, descendant: ancestor == BASE_SHA
        and descendant == MAIN_SHA,
    )
    monkeypatch.setattr(module, "_diff_patch_id", lambda **_: (PATCH_ID, ""))

    result = _check(
        module,
        root=tmp_path,
        runs=[_run(sha=PR_HEAD_SHA)],
        verified=[
            {
                "sha": PR_HEAD_SHA,
                "tree": OLD_TREE,
                "run_id": 5,
                "pr": 6,
                "base": BASE_SHA,
            }
        ],
    )

    assert result.status == "ok"
    assert result.exit_code == 0
    assert result.verified_pr == 6
    assert "条件 (b) squash" in result.evidence
    assert "main 在 PR base 之后前进" in result.evidence


def test_squash_without_provable_ancestry_is_nonzero(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """(b) when the PR base cannot be shown to be an ancestor: fail closed."""

    module = _load()
    monkeypatch.setattr(module, "_ancestor_diagnostic", lambda **_: "")
    monkeypatch.setattr(module, "_first_parent", lambda **_: MAIN_SHA)
    monkeypatch.setattr(module, "_is_ancestor", lambda **_: False)
    monkeypatch.setattr(module, "_diff_patch_id", lambda **_: (PATCH_ID, ""))

    result = _check(
        module,
        root=tmp_path,
        runs=[_run(sha=PR_HEAD_SHA)],
        verified=[
            {
                "sha": PR_HEAD_SHA,
                "tree": OLD_TREE,
                "run_id": 5,
                "pr": 6,
                "base": BASE_SHA,
            }
        ],
        merged_prs={},
    )

    assert result.ok is False
    assert result.exit_code != 0
    assert result.status == module.STATUS_UNVERIFIED_MAIN


def test_no_shape_matches_is_nonzero_and_says_all_three_were_tried(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """None of (a)/(b)/(c) holds: fail closed, and the detail names the shapes."""

    module = _load()
    monkeypatch.setattr(module, "_ancestor_diagnostic", lambda **_: "")
    monkeypatch.setattr(module, "_first_parent", lambda **_: BASE_SHA)

    def _unequal_patch_ids(*, root: Any, base: str, head: str) -> tuple[str, str]:
        # Same parent, *different* patches: this is what makes shape (b) fail.
        # Returning one constant id for both sides would be an equal patch-id
        # and would legitimately pass as a squash — the very opposite of this case.
        return ("f" * 40 if head == MAIN_SHA else "0" * 40), ""

    monkeypatch.setattr(module, "_diff_patch_id", _unequal_patch_ids)

    result = _check(
        module,
        root=tmp_path,
        runs=[_run(sha=PR_HEAD_SHA)],
        verified=[
            {"sha": PR_HEAD_SHA, "tree": OLD_TREE, "run_id": 8, "pr": 6, "base": BASE_SHA}
        ],
        merged_prs={},
    )

    assert result.ok is False
    assert result.exit_code != 0
    assert result.status == "unverified_main"
    assert "三种落地形态" in result.detail


def test_unreadable_patch_id_is_unknown_evidence_not_a_bare_unverified_main(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A patch-id that cannot be read is missing evidence: exit 3, never OK."""

    module = _load()
    monkeypatch.setattr(module, "_ancestor_diagnostic", lambda **_: "")
    monkeypatch.setattr(module, "_first_parent", lambda **_: BASE_SHA)
    monkeypatch.setattr(
        module, "_diff_patch_id", lambda **_: ("", "git patch-id produced no id")
    )

    result = _check(
        module,
        root=tmp_path,
        runs=[_run(sha=PR_HEAD_SHA)],
        verified=[
            {"sha": PR_HEAD_SHA, "tree": OLD_TREE, "run_id": 9, "pr": 6, "base": BASE_SHA}
        ],
        merged_prs={},
    )

    line = result.conclusion_line()
    assert result.ok is False
    assert result.exit_code == 3
    assert result.status == module.STATUS_UNREADABLE
    assert "CI gate: UNKNOWN-EVIDENCE" in line
    assert "git patch-id produced no id" in line
    assert "UNVERIFIED-MAIN" not in line



# --------------------------------------------------------------------------
# The merged-PR window: pinned to base=main, and honest about truncation
# --------------------------------------------------------------------------


def test_merged_pr_map_queries_base_main(monkeypatch: pytest.MonkeyPatch) -> None:
    """A merge into any other branch can never leave its sha on main's tip."""

    module = _load()
    seen: list[str] = []

    def fake_gh_json(endpoint: str) -> tuple[bool, Any, str]:
        seen.append(endpoint)
        return True, [], ""

    monkeypatch.setattr(module, "_gh_json", fake_gh_json)

    mapping, detail = module._merged_pr_map(repo="owner/name")

    assert mapping == {}
    assert detail == ""
    assert len(seen) == 1
    assert "base=main" in seen[0]
    assert "state=closed" in seen[0]


def test_merged_pr_map_flags_a_full_page_as_a_coverage_warning(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A full page may have cut off an older merge: say so instead of silence."""

    module = _load()
    rows = [
        {"number": 100 + index, "merged_at": "2026-12-31T00:00:00Z",
         "merge_commit_sha": f"{index:040d}"}
        for index in range(module.PER_PAGE)
    ]
    monkeypatch.setattr(module, "_gh_json", lambda endpoint: (True, rows, ""))

    mapping, detail = module._merged_pr_map(repo="owner/name")

    assert len(mapping) == module.PER_PAGE
    assert detail.startswith(module.MERGED_WINDOW_TRUNCATED)
    assert "base=main" in detail


def test_truncated_merged_pr_window_is_reported_on_the_unverified_verdict(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The coverage warning reaches the verdict line, not just a local variable."""

    module = _load()
    monkeypatch.setattr(module, "_ancestor_diagnostic", lambda **_: "")
    rows = [
        {"number": 100 + index, "merged_at": "2026-12-31T00:00:00Z",
         "merge_commit_sha": f"{index:040d}"}
        for index in range(module.PER_PAGE)
    ]
    monkeypatch.setattr(module, "_gh_json", lambda endpoint: (True, rows, ""))

    result = _check(
        module,
        runs=[_run(sha=PR_HEAD_SHA)],
        verified=[{"sha": PR_HEAD_SHA, "tree": OLD_TREE, "run_id": 4, "pr": 6}],
        merged_prs=None,
    )

    assert result.ok is False
    assert result.exit_code != 0
    assert result.status == module.STATUS_UNVERIFIED_MAIN
    # The marker is a warning, not unreadable evidence: exit 6, never exit 3.
    assert result.status != module.STATUS_UNREADABLE
    assert module.MERGED_WINDOW_TRUNCATED in result.detail
    assert module.MERGED_WINDOW_TRUNCATED in json.dumps(result.to_payload())


# --------------------------------------------------------------------------
# Candidate isolation: an unreadable *candidate* is skipped, not escalated
# --------------------------------------------------------------------------


def test_unreadable_closed_pr_head_does_not_block_a_provable_ok(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """A stale PR head missing from a shallow clone must not sink the judgement.

    PR #2 was closed without merging long ago, so its head is absent from a CI
    checkout. It can only be *skipped*; the merged PR #6 (whose head the clone
    does hold) still proves main's tip, and the skip is named in the detail.
    """

    module = _load()
    monkeypatch.setattr(module, "_ancestor_diagnostic", lambda **_: "")
    monkeypatch.setattr(module, "_first_parent", lambda **_: BASE_SHA)
    monkeypatch.setattr(module, "_diff_patch_id", lambda **_: (PATCH_ID, ""))

    missing = "9" * 40

    def fake_object_present(*, root: Any, sha: str) -> bool:
        return sha != missing

    monkeypatch.setattr(module, "_object_present", fake_object_present)

    result = _check(
        module,
        root=tmp_path,
        runs=[_run(sha=PR_HEAD_SHA), _run(sha=missing, pr=2)],
        verified=[
            # The stale candidate first: it must not decide anything.
            {"sha": missing, "tree": OLD_TREE, "run_id": 2, "pr": 2, "base": BASE_SHA},
            {"sha": PR_HEAD_SHA, "tree": OLD_TREE, "run_id": 7, "pr": 6, "base": BASE_SHA},
        ],
        merged_prs={MAIN_SHA: 6},
    )

    assert result.status == "ok"
    assert result.exit_code == 0
    assert result.verified_pr == 6
    assert "skipped PR #2" in result.detail
    assert "unreadable" in result.detail
    assert result.status != module.STATUS_UNREADABLE


def test_readable_candidates_that_really_differ_stay_nonzero(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Not compared is not the same as compared-and-different: this one is red."""

    module = _load()
    monkeypatch.setattr(module, "_ancestor_diagnostic", lambda **_: "")
    monkeypatch.setattr(module, "_first_parent", lambda **_: BASE_SHA)
    monkeypatch.setattr(module, "_object_present", lambda **_: True)

    def unequal(*, root: Any, base: str, head: str) -> tuple[str, str]:
        return ("f" * 40 if head == MAIN_SHA else "0" * 40), ""

    monkeypatch.setattr(module, "_diff_patch_id", unequal)

    result = _check(
        module,
        root=tmp_path,
        runs=[_run(sha=PR_HEAD_SHA)],
        verified=[
            {"sha": PR_HEAD_SHA, "tree": OLD_TREE, "run_id": 8, "pr": 6, "base": BASE_SHA}
        ],
        merged_prs={},
    )

    assert result.ok is False
    assert result.exit_code != 0
    assert result.status == module.STATUS_UNVERIFIED_MAIN
    assert result.status != module.STATUS_UNREADABLE


def test_all_candidates_unreadable_is_unknown_evidence(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Zero comparable candidates is no readable evidence at all: exit 3, never OK."""

    module = _load()
    monkeypatch.setattr(module, "_ancestor_diagnostic", lambda **_: "")
    monkeypatch.setattr(module, "_first_parent", lambda **_: BASE_SHA)
    # main's own patch stays readable; only the candidates are missing.
    monkeypatch.setattr(module, "_diff_patch_id", lambda **_: (PATCH_ID, ""))
    monkeypatch.setattr(module, "_object_present", lambda **_: False)

    result = _check(
        module,
        root=tmp_path,
        runs=[_run(sha=PR_HEAD_SHA)],
        verified=[
            {"sha": PR_HEAD_SHA, "tree": OLD_TREE, "run_id": 9, "pr": 6, "base": BASE_SHA}
        ],
        merged_prs={},
    )

    line = result.conclusion_line()
    assert result.ok is False
    assert result.exit_code == 3
    assert result.status == module.STATUS_UNREADABLE
    assert "CI gate: UNKNOWN-EVIDENCE" in line
    assert "no readable squash candidate" in result.detail
    assert "skipped PR #6: base ddddddd unreadable (not in clone)" in result.detail
    assert "UNVERIFIED-MAIN" not in line


def test_object_presence_check_keeps_an_unreadable_head_out_of_patch_id(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """The existence check must precede the patch-id call, not follow it."""

    module = _load()
    monkeypatch.setattr(module, "_ancestor_diagnostic", lambda **_: "")
    monkeypatch.setattr(module, "_first_parent", lambda **_: BASE_SHA)

    missing = "7" * 40
    patch_id_heads: list[str] = []

    def recording_patch_id(*, root: Any, base: str, head: str) -> tuple[str, str]:
        patch_id_heads.append(head)
        return PATCH_ID, ""

    monkeypatch.setattr(module, "_diff_patch_id", recording_patch_id)
    monkeypatch.setattr(
        module, "_object_present", lambda *, root, sha: sha != missing
    )

    _check(
        module,
        root=tmp_path,
        runs=[_run(sha=missing, pr=2), _run(sha=PR_HEAD_SHA)],
        verified=[
            {"sha": missing, "tree": OLD_TREE, "run_id": 2, "pr": 2, "base": BASE_SHA},
            {"sha": PR_HEAD_SHA, "tree": OLD_TREE, "run_id": 7, "pr": 6, "base": BASE_SHA},
        ],
        merged_prs={MAIN_SHA: 6},
    )

    assert missing not in patch_id_heads
    assert PR_HEAD_SHA in patch_id_heads


def test_main_writes_skipped_notes_to_github_step_summary(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """An unreadable candidate must be visible in the run's step summary too."""

    module = _load()
    monkeypatch.setattr(module, "_ancestor_diagnostic", lambda **_: "")
    monkeypatch.setattr(module, "_first_parent", lambda **_: BASE_SHA)
    monkeypatch.setattr(module, "_object_present", lambda *, root, sha: sha != "7" * 40)
    monkeypatch.setattr(module, "_diff_patch_id", lambda **_: (PATCH_ID, ""))

    missing = "7" * 40
    result = _check(
        module,
        root=tmp_path,
        runs=[_run(sha=missing, pr=2), _run(sha=PR_HEAD_SHA)],
        verified=[
            {"sha": missing, "tree": OLD_TREE, "run_id": 2, "pr": 2, "base": BASE_SHA},
            {"sha": PR_HEAD_SHA, "tree": OLD_TREE, "run_id": 7, "pr": 6, "base": BASE_SHA},
        ],
        merged_prs={MAIN_SHA: 6},
    )
    assert result.ok is True
    assert "skipped PR #2" in result.detail

    summary = tmp_path / "summary.md"
    monkeypatch.setattr(
        module,
        "check_main_tree",
        lambda **_: module.TreeResult(
            ok=result.ok,
            status=result.status,
            main_sha=result.main_sha,
            main_tree=result.main_tree,
            detail=result.detail,
            evidence=result.evidence,
        ),
    )
    code = module.main(
        [
            "--root",
            str(tmp_path),
            "--repo",
            "owner/name",
            "--github-summary",
            str(summary),
        ]
    )
    assert code == 0
    text = summary.read_text(encoding="utf-8")
    assert "CI gate skipped candidates: 1" in text
    assert "skipped PR #2: head 7777777 unreadable (not in clone)" in text
    assert "skipped PR #6" not in text
    assert "CI gate: OK" not in text


def test_github_step_summary_env_var_writes_skipped_notes_without_side_effects(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """`$GITHUB_STEP_SUMMARY` is honored when set; unset gives the same exit code."""

    module = _load()
    monkeypatch.setattr(module, "_ancestor_diagnostic", lambda **_: "")
    monkeypatch.setattr(module, "_first_parent", lambda **_: BASE_SHA)
    monkeypatch.setattr(module, "_object_present", lambda *, root, sha: sha != "7" * 40)
    monkeypatch.setattr(module, "_diff_patch_id", lambda **_: (PATCH_ID, ""))
    notes = "no readable squash candidate: skipped PR #2: head 7777777 unreadable (not in clone)"
    monkeypatch.setattr(
        module,
        "check_main_tree",
        lambda **_: module.TreeResult(
            ok=False,
            status=module.STATUS_UNREADABLE,
            main_sha=MAIN_SHA,
            main_tree=MAIN_TREE,
            detail=notes,
        ),
    )

    summary = tmp_path / "step_summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    code_with_env = module.main(["--root", str(tmp_path), "--repo", "owner/name"])
    text = summary.read_text(encoding="utf-8")
    assert code_with_env == 3
    assert "CI gate skipped candidates: 1" in text
    assert "skipped PR #2: head 7777777 unreadable (not in clone)" in text

    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    code_without_env = module.main(["--root", str(tmp_path), "--repo", "owner/name"])
    assert code_without_env == code_with_env


def test_github_step_summary_normal_path_and_write_failure_are_safe(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """No skipped notes writes nothing; an unwritable summary cannot turn OK red."""

    module = _load()
    monkeypatch.setattr(module, "_ancestor_diagnostic", lambda **_: "")
    monkeypatch.setattr(
        module,
        "check_main_tree",
        lambda **_: module.TreeResult(
            ok=True,
            status=module.STATUS_OK,
            main_sha=MAIN_SHA,
            verified_sha=MAIN_SHA,
            main_tree=MAIN_TREE,
            detail="",
        ),
    )

    clean = tmp_path / "clean.md"
    assert (
        module.main(
            ["--root", str(tmp_path), "--repo", "owner/name", "--github-summary", str(clean)]
        )
        == 0
    )
    assert not clean.exists()

    monkeypatch.setattr(
        module,
        "check_main_tree",
        lambda **_: module.TreeResult(
            ok=True,
            status=module.STATUS_OK,
            main_sha=MAIN_SHA,
            verified_sha=MAIN_SHA,
            main_tree=MAIN_TREE,
            detail="skipped PR #2: head 7777777 unreadable (not in clone)",
        ),
    )
    blocked = tmp_path / "dir_not_file"
    blocked.mkdir()
    assert (
        module.main(
            ["--root", str(tmp_path), "--repo", "owner/name", "--github-summary", str(blocked)]
        )
        == 0
    )
