#!/usr/bin/env python
"""Is `main`'s tip the tree that a green pull_request run actually verified?

`check_ci_trigger_health.py` answers "is a trigger alive?". This script answers
a different and stricter question: "was the commit that is on main now ever the
head of a successful PR run, or does it carry the same tree as one?" The two
answers are independent on purpose — a live PR channel says nothing about
whether main's current tip went through it.

Judgement (only these two count as OK):

    (a) origin/main == <verified head sha>          # same commit
    (b) origin/main^{tree} == <verified_sha>^{tree} # same content (squash)

`git merge-base --is-ancestor` is *not* used as a pass criterion: it only proves
that some verification happened somewhere in main's history, not that main's tip
was verified. It is printed as a diagnostic only, so a main that moved past a
verified commit cannot masquerade as OK.

Three conclusions, never merged:

    CI gate: OK — main tip <sha7> 与已验证 <sha7> 同树/同提交
    CI gate: STALE — main tip <sha7> tree <tsha7> 与所有已验证 tree 都不同
    CI gate: UNVERIFIED-MAIN — main tip <sha7> 从未出现在任何 PR run 的 head 里

STALE means "something was verified, but main's content has drifted since";
UNVERIFIED-MAIN means "main's tip was never verified at all". They are different
failures with different fixes, so they get different exit codes.

Exit codes:
    0  OK
    2  usage / argument error
    3  STALE, or the remote/API was unreadable (UNKNOWN)
    6  UNVERIFIED-MAIN

Neither exit 3 nor exit 6 may ever be downgraded to 0 or to a soft season:
`phase: bootstrap` in `.github/ci-carrier.yml` only ever switches *blocking* off
(and only while main carries no verified tree — see check_ci_trigger_health.py);
it never makes an unverified main tip green.

That is exactly why the bootstrap season must cover this layer too: the whole
point of `phase: bootstrap` is "main's tip has not been verified yet", which is
the very fact `UNVERIFIED-MAIN` reports. During a *legitimate* bootstrap the
conclusion line is printed unchanged but stops blocking (`--mode report`, exit
0, plus a `NOT VERIFIED` accounting line); the season stops being legitimate the
moment main does carry a verified tree (exit 3, "no longer legitimate"), when
the carrier file is missing (exit 3) or unreadable (exit 2). In `steady` the
original verdicts stand: OK 0, STALE 3, UNKNOWN 3, UNVERIFIED-MAIN 6.

Usage:
    python scripts/check_main_tree_verified.py --root . --json
    python scripts/check_main_tree_verified.py --main-ref origin/main
    python scripts/check_main_tree_verified.py --root . --mode report --github-output "$GITHUB_OUTPUT"
"""

from __future__ import annotations

# ruff: noqa: RUF001 (fixed conclusion lines carry full-width characters)
import argparse
import json
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

STATIC_EXIT = 2
STALE_EXIT = 3
UNVERIFIED_MAIN_EXIT = 6

MODE_FULL = "full"
MODE_REPORT = "report"
MODE_VERDICT = "verdict"
MODES = (MODE_FULL, MODE_REPORT, MODE_VERDICT)

CONCLUSION_NO_LONGER_LEGITIMATE = (
    "CI carrier: bootstrap phase no longer legitimate — main already carries a verified tree"
)
CONCLUSION_NOT_VERIFIED = (
    "CI gate: NOT VERIFIED (bootstrap): main-tree={status} — informational, blocking disabled"
)
CONCLUSION_NO_DECISION = "CI carrier: no decision — {path} is missing (report step exits 3)"

MAIN_REF = "origin/main"
PER_PAGE = 100

STATUS_OK = "ok"
STATUS_STALE = "stale"
STATUS_UNVERIFIED_MAIN = "unverified_main"
STATUS_UNKNOWN = "unknown"

CONCLUSION_OK = "CI gate: OK — main tip {main} 与已验证 {verified} 同树/同提交"
CONCLUSION_STALE = "CI gate: STALE — main tip {main} tree {tree} 与所有已验证 tree 都不同"
CONCLUSION_UNVERIFIED = "CI gate: UNVERIFIED-MAIN — main tip {main} 从未出现在任何 PR run 的 head 里"
CONCLUSION_UNKNOWN = "CI gate: UNKNOWN — 无法读取 GitHub API（{detail}）"


def _exec(command: list[str], *, timeout: float = 30.0) -> tuple[int, str, str]:
    try:
        completed = subprocess.run(
            command,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=timeout,
        )
    except FileNotFoundError:
        return 127, "", f"command not found: {command[0]}"
    except subprocess.TimeoutExpired:
        return 124, "", f"command timed out after {timeout:g}s: {' '.join(command)}"
    except OSError as exc:
        return 126, "", f"{exc.__class__.__name__}: {exc}"
    return int(completed.returncode), str(completed.stdout or ""), str(completed.stderr or "")


def _resolve_repo(*, explicit: str | None) -> str | None:
    if explicit and explicit.strip():
        return explicit.strip()
    import os

    env_value = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if env_value:
        return env_value
    for remote in ("origin", "upstream"):
        code, stdout, _stderr = _exec(["git", "remote", "get-url", remote])
        if code != 0:
            continue
        line = stdout.strip()
        for marker in ("github.com:", "github.com/"):
            if marker in line:
                tail = line.split(marker, 1)[1].strip().rstrip("/")
                if tail.endswith(".git"):
                    tail = tail[: -len(".git")]
                return tail
    code, stdout, _stderr = _exec(
        ["gh", "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner"]
    )
    if code == 0 and stdout.strip():
        return stdout.strip()
    return None


def _gh_json(endpoint: str) -> tuple[bool, Any, str]:
    code, stdout, stderr = _exec(["gh", "api", endpoint])
    if code != 0:
        return False, None, (stderr or stdout).strip() or f"gh api exited {code}"
    try:
        return True, json.loads(stdout), ""
    except json.JSONDecodeError as exc:
        return False, None, f"gh api returned non-json output: {exc}"


def _gh_scalar(endpoint: str, jq: str) -> tuple[str, str]:
    code, stdout, stderr = _exec(["gh", "api", endpoint, "--jq", jq])
    if code != 0:
        return "", (stderr or stdout).strip() or f"gh api exited {code}"
    return stdout.strip(), ""


def _local_rev(root: Path | None, rev: str) -> str:
    if root is None:
        return ""
    code, stdout, _stderr = _exec(["git", "-C", str(root), "rev-parse", "--verify", "--quiet", rev])
    return stdout.strip() if code == 0 else ""


def read_main_tip(
    *, root: Path | None, repo: str | None, main_ref: str = MAIN_REF
) -> tuple[str, str, str]:
    """(sha, tree, detail) for `main` — local git first, the API as a fallback."""

    sha = _local_rev(root, main_ref)
    tree = _local_rev(root, f"{main_ref}^{{tree}}") if sha else ""
    if sha and tree:
        return sha, tree, ""
    if not repo:
        return "", "", f"cannot resolve {main_ref} locally and no owner/repo for the API"
    sha, detail = _gh_scalar(f"repos/{repo}/commits/main", ".sha")
    if not sha:
        return "", "", f"cannot read main sha: {detail}"
    tree, detail = _gh_scalar(f"repos/{repo}/git/commits/{sha}", ".tree.sha")
    if not tree:
        return sha, "", f"cannot read main tree: {detail}"
    return sha, tree, ""


def list_pr_runs(*, repo: str) -> tuple[bool, list[dict[str, Any]], str]:
    ok, payload, detail = _gh_json(f"repos/{repo}/actions/runs?event=pull_request&per_page={PER_PAGE}")
    if not ok or not isinstance(payload, dict):
        return False, [], detail or "gh api returned a non-object payload"
    runs_raw = payload.get("workflow_runs")
    runs = [run for run in runs_raw if isinstance(run, dict)] if isinstance(runs_raw, list) else []
    return True, runs, ""


def _run_pr_number(run: dict[str, Any]) -> int | None:
    pulls = run.get("pull_requests")
    if isinstance(pulls, list) and pulls and isinstance(pulls[0], dict):
        value = pulls[0].get("number")
        if isinstance(value, int):
            return value
    return None


def commit_tree(*, root: Path | None, repo: str, sha: str) -> str:
    tree = _local_rev(root, f"{sha}^{{tree}}")
    if tree:
        return tree
    tree, _detail = _gh_scalar(f"repos/{repo}/git/commits/{sha}", ".tree.sha")
    return tree


def _ancestor_diagnostic(*, root: Path | None, verified_sha: str, main_ref: str) -> str:
    if root is None or not verified_sha:
        return ""
    code, _stdout, _stderr = _exec(
        ["git", "-C", str(root), "merge-base", "--is-ancestor", verified_sha, main_ref]
    )
    if code == 0:
        return (
            f"ancestor: verified {verified_sha[:7]} 是 main 的祖先，但 main tip 本身未被验证"
        )
    return ""


@dataclass(slots=True)
class TreeResult:
    ok: bool
    status: str
    main_sha: str = ""
    main_tree: str = ""
    verified_sha: str = ""
    verified_tree: str = ""
    verified_run_id: int | None = None
    verified_pr: int | None = None
    verified_runs: int = 0
    ancestor_note: str = ""
    detail: str = ""
    repo: str = ""
    phase: str = ""
    bootstrap: bool = False
    bootstrap_invalid: bool = False
    carrier_error: str = ""
    carrier_exists: bool = False
    carrier_path: str = ""

    @property
    def exit_code(self) -> int:
        if self.status == STATUS_OK:
            return 0
        if self.status == STATUS_UNVERIFIED_MAIN:
            return UNVERIFIED_MAIN_EXIT
        return STALE_EXIT

    def conclusion_line(self) -> str:
        if self.status == STATUS_OK:
            return CONCLUSION_OK.format(main=self.main_sha[:7], verified=self.verified_sha[:7])
        if self.status == STATUS_STALE:
            return CONCLUSION_STALE.format(main=self.main_sha[:7], tree=(self.main_tree or "unknown")[:7])
        if self.status == STATUS_UNVERIFIED_MAIN:
            return CONCLUSION_UNVERIFIED.format(main=self.main_sha[:7])
        return CONCLUSION_UNKNOWN.format(detail=self.detail or "unreadable")

    def to_payload(self) -> dict[str, Any]:
        return {
            "layer": "main-tree",
            "ok": bool(self.ok),
            "status": self.status,
            "exit_code": self.exit_code,
            "repo": self.repo,
            "main_sha": self.main_sha,
            "main_tree": self.main_tree,
            "verified_sha": self.verified_sha,
            "verified_tree": self.verified_tree,
            "verified_run_id": self.verified_run_id,
            "verified_pr": self.verified_pr,
            "verified_runs": int(self.verified_runs),
            "ancestor_note": self.ancestor_note,
            "detail": self.detail,
            "conclusion": self.conclusion_line(),
            "phase": self.phase,
            "bootstrap": bool(self.bootstrap),
            "bootstrap_invalid": bool(self.bootstrap_invalid),
            "carrier": {
                "path": self.carrier_path,
                "exists": bool(self.carrier_exists),
                "error": self.carrier_error,
            },
        }


def _carrier_module() -> Any:
    """Import the sibling carrier reader instead of re-implementing it.

    `scripts/` is on `sys.path` when either script runs as `python scripts/...`,
    but a test that loads this file by path is not; adding the directory keeps
    both callers on one implementation of "which season are we in".
    """

    scripts_dir = str(Path(__file__).resolve().parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import check_ci_trigger_health as module

    return module


def read_carrier(root: Path | None = None, *, carrier_file: str | None = None) -> Any:
    module = _carrier_module()
    if carrier_file:
        return module.read_carrier_decision(Path(str(carrier_file)))
    return module.load_carrier_decision(root if root is not None else Path.cwd())


def _apply_carrier(result: TreeResult, carrier: Any) -> None:
    """Attach the season, and decide whether it still says something true."""

    result.phase = str(getattr(carrier, "phase", "") or "")
    result.carrier_exists = bool(getattr(carrier, "exists", False))
    result.carrier_error = str(getattr(carrier, "error", "") or "")
    result.carrier_path = str(getattr(carrier, "path", "") or "")
    result.bootstrap = bool(
        result.carrier_exists and not result.carrier_error and result.phase == "bootstrap"
    )
    if not result.bootstrap:
        return
    # Legitimacy, without a second API round trip: this script already answered
    # "does main carry a verified tree?" — if it does, `phase: bootstrap` is a
    # false statement and must fail. STALE means a tree *was* verified and main
    # has drifted since: also not a season any more.
    if result.status in (STATUS_OK, STATUS_STALE):
        result.bootstrap_invalid = True
        result.bootstrap = False


def _report_exit_code(result: TreeResult) -> int:
    """The report step: may go green during a legitimate bootstrap, never mute."""

    if result.carrier_error:
        return STATIC_EXIT
    if result.bootstrap_invalid:
        return STALE_EXIT
    if not result.carrier_exists:
        return STALE_EXIT
    if result.bootstrap:
        # UNVERIFIED-MAIN is the very reason the season exists; anything else
        # (STALE/UNKNOWN) cannot be called legitimate, so it stays red above.
        return 0 if result.status == STATUS_UNVERIFIED_MAIN else STALE_EXIT
    return result.exit_code


def verdict_exit_code(result: TreeResult) -> int:
    if result.carrier_error:
        return STATIC_EXIT
    if result.bootstrap_invalid:
        return STALE_EXIT
    if result.bootstrap and result.status == STATUS_UNVERIFIED_MAIN:
        # Blocking is off, but only for the fact the season names.
        return 0
    return result.exit_code


def check_main_tree(
    *,
    root: Path | None = None,
    repo: str | None = None,
    main_ref: str = MAIN_REF,
    runs: list[dict[str, Any]] | None = None,
    main_sha: str | None = None,
    main_tree: str | None = None,
    verified: list[dict[str, Any]] | None = None,
) -> TreeResult:
    """Judge main's tip against successful PR runs.

    `runs` / `verified` / `main_sha` / `main_tree` are injectable so tests never
    touch the network; production callers leave them None.
    """

    resolved_repo = repo or ""
    if main_sha is None or main_tree is None:
        resolved_repo = _resolve_repo(explicit=repo) or ""
        if not resolved_repo:
            return TreeResult(
                ok=False,
                status=STATUS_UNKNOWN,
                detail="cannot resolve owner/repo (no --repo, GITHUB_REPOSITORY or git remote)",
            )
        sha, tree, detail = read_main_tip(root=root, repo=resolved_repo, main_ref=main_ref)
        if not sha or not tree:
            return TreeResult(ok=False, status=STATUS_UNKNOWN, detail=detail, repo=resolved_repo)
        main_sha, main_tree = sha, tree
    if not resolved_repo:
        resolved_repo = repo or ""

    if runs is None:
        ok, runs_list, detail = list_pr_runs(repo=resolved_repo)
        if not ok:
            return TreeResult(
                ok=False,
                status=STATUS_UNKNOWN,
                main_sha=main_sha,
                main_tree=main_tree,
                detail=detail,
                repo=resolved_repo,
            )
        runs = runs_list

    if verified is None:
        verified = []
        for run in runs:
            if str(run.get("conclusion") or "") != "success":
                continue
            sha = str(run.get("head_sha") or "").strip()
            if not sha:
                continue
            tree = commit_tree(root=root, repo=resolved_repo, sha=sha)
            verified.append(
                {
                    "sha": sha,
                    "tree": tree,
                    "run_id": run.get("id") if isinstance(run.get("id"), int) else None,
                    "pr": _run_pr_number(run),
                }
            )

    all_pr_heads = {
        str(run.get("head_sha") or "").strip()
        for run in runs
        if str(run.get("head_sha") or "").strip()
    }

    for item in verified:
        if item["sha"] and item["sha"] == main_sha:
            return TreeResult(
                ok=True,
                status=STATUS_OK,
                main_sha=main_sha,
                main_tree=main_tree,
                verified_sha=str(item["sha"]),
                verified_tree=str(item.get("tree") or ""),
                verified_run_id=item.get("run_id"),
                verified_pr=item.get("pr"),
                verified_runs=len(verified),
                detail="main tip is exactly the verified PR head",
                repo=resolved_repo,
            )
    for item in verified:
        if item.get("tree") and item["tree"] == main_tree:
            return TreeResult(
                ok=True,
                status=STATUS_OK,
                main_sha=main_sha,
                main_tree=main_tree,
                verified_sha=str(item["sha"]),
                verified_tree=str(item["tree"]),
                verified_run_id=item.get("run_id"),
                verified_pr=item.get("pr"),
                verified_runs=len(verified),
                detail="main tip carries the same tree as a verified PR head (squash)",
                repo=resolved_repo,
            )

    newest = verified[0] if verified else None
    diagnostic = ""
    if newest is not None:
        diagnostic = _ancestor_diagnostic(
            root=root, verified_sha=str(newest["sha"]), main_ref=main_ref
        )

    if main_sha in all_pr_heads:
        return TreeResult(
            ok=False,
            status=STATUS_STALE,
            main_sha=main_sha,
            main_tree=main_tree,
            verified_sha=str((newest or {}).get("sha") or ""),
            verified_tree=str((newest or {}).get("tree") or ""),
            verified_run_id=(newest or {}).get("run_id"),
            verified_pr=(newest or {}).get("pr"),
            verified_runs=len(verified),
            ancestor_note=diagnostic,
            detail=(
                "main tip appeared as a PR run head but no verified tree matches it: "
                "the content drifted after verification"
            ),
            repo=resolved_repo,
        )
    return TreeResult(
        ok=False,
        status=STATUS_UNVERIFIED_MAIN,
        main_sha=main_sha,
        main_tree=main_tree,
        verified_sha=str((newest or {}).get("sha") or ""),
        verified_tree=str((newest or {}).get("tree") or ""),
        verified_run_id=(newest or {}).get("run_id"),
        verified_pr=(newest or {}).get("pr"),
        verified_runs=len(verified),
        ancestor_note=diagnostic,
        detail=f"main tip {main_sha[:7]} is not in any PR run head ({len(all_pr_heads)} heads seen)",
        repo=resolved_repo,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Assert that main's tip (or its tree) was verified by a green pull_request run."
    )
    parser.add_argument("--root", default=".", help="Repository root (local git fallback).")
    parser.add_argument("--repo", default=None, help="owner/repo (default: env/remote/gh).")
    parser.add_argument("--main-ref", default=MAIN_REF, help=f"Main ref (default: {MAIN_REF}).")
    parser.add_argument("--json", action="store_true", dest="json_output", help="JSON payload.")
    parser.add_argument(
        "--mode",
        choices=MODES,
        default=MODE_FULL,
        help=(
            "`full` (default) keeps the original verdict; `report` is the "
            "non-blocking report step (green when a legitimate bootstrap explains "
            "UNVERIFIED-MAIN); `verdict` is the blocking step."
        ),
    )
    parser.add_argument(
        "--carrier-file",
        default=None,
        help="Carrier decision file (default: <root>/.github/ci-carrier.yml).",
    )
    parser.add_argument(
        "--github-output",
        default=None,
        help="Append `phase=` / `verdict=` here (pass $GITHUB_OUTPUT).",
    )
    args = parser.parse_args(argv)
    mode = str(args.mode)

    root = Path(str(args.root)).expanduser().resolve()
    result = check_main_tree(root=root, repo=args.repo, main_ref=str(args.main_ref))
    carrier = read_carrier(root, carrier_file=args.carrier_file)
    _apply_carrier(result, carrier)

    print(result.conclusion_line())
    if result.carrier_error:
        print(f"error: {result.carrier_error}", file=sys.stderr)
    if result.bootstrap_invalid:
        print(CONCLUSION_NO_LONGER_LEGITIMATE)
    if result.bootstrap and result.status == STATUS_UNVERIFIED_MAIN:
        # Green is allowed here, silence is not: the accounting line is the
        # only thing that tells a reader *why* the step did not block.
        print(CONCLUSION_NOT_VERIFIED.format(status=STATUS_UNVERIFIED_MAIN))
    if mode == MODE_REPORT and not result.carrier_exists:
        print(CONCLUSION_NO_DECISION.format(path=result.carrier_path))
    if result.ancestor_note:
        print(f"CI gate detail: {result.ancestor_note}")
    if result.status != STATUS_OK and result.detail:
        print(f"CI gate detail: {result.detail}")
    if args.github_output:
        outputs = Path(str(args.github_output))
        outputs.parent.mkdir(parents=True, exist_ok=True)
        with outputs.open("a", encoding="utf-8") as handle:
            handle.write(f"phase={result.phase or 'none'}\n")
            handle.write(f"status={result.status}\n")
    if args.json_output:
        payload = result.to_payload()
        payload["exit_code"] = (
            _report_exit_code(result) if mode == MODE_REPORT else verdict_exit_code(result)
        )
        payload["mode"] = mode
        print(json.dumps(payload, ensure_ascii=False))
    if mode == MODE_REPORT:
        return _report_exit_code(result)
    return verdict_exit_code(result)


if __name__ == "__main__":
    raise SystemExit(main())
