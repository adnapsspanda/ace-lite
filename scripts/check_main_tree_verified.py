#!/usr/bin/env python
"""Is `main`'s tip the tree that a green pull_request run actually verified?

`check_ci_trigger_health.py` answers "is a trigger alive?". This script answers
a different and stricter question: "was the commit that is on main now ever the
head of a successful PR run, or does it carry the same tree as one?" The two
answers are independent on purpose — a live PR channel says nothing about
whether main's current tip went through it.

Judgement — the three shapes a verified PR can reach main in; any one is OK:

    (a) origin/main == <verified head sha>            # the very same commit
        origin/main^{tree} == <verified head tree>    # ... or the same content
    (b) squash: origin/main^ == <PR base sha> and
        patch-id(origin/main^...origin/main) == patch-id(<PR base>...<PR head>)
    (c) merge commit: <PR merge_commit_sha> == origin/main

Every OK carries an evidence line naming the PR and the tree / patch-id /
merge_commit_sha that proved it, so a reader can re-run the check by hand.

`git merge-base --is-ancestor` is *not* used as a pass criterion: it only proves
that some verification happened somewhere in main's history, not that main's tip
was verified. It is printed as a diagnostic only, so a main that moved past a
verified commit cannot masquerade as OK.

Finding no evidence is not the same as "no verification exists": when a PR's
base sha or a patch-id cannot be read, the answer is UNKNOWN (exit 3) with the
reason spelled out — never a bare UNVERIFIED-MAIN, and never OK.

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
import os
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
GITHUB_SUMMARY_HEADER = "## CI main tree verified"

MAIN_REF = "origin/main"
MAIN_BRANCH = "main"
PER_PAGE = 100
# Marks a *non-fatal* truncation note from `_merged_pr_map`, so the caller can
# tell "the API failed" (unreadable evidence) from "the window may be too small"
# (a warning that must not turn a readable listing into exit 3).
MERGED_WINDOW_TRUNCATED = "merged PR listing truncated"

STATUS_OK = "ok"
STATUS_STALE = "stale"
STATUS_UNVERIFIED_MAIN = "unverified_main"
STATUS_UNKNOWN = "unknown"
STATUS_UNREADABLE = "unreadable_evidence"

CONCLUSION_OK = "CI gate: OK — main tip {main} 与已验证 {verified} 同树/同提交"
CONCLUSION_STALE = "CI gate: STALE — main tip {main} tree {tree} 与所有已验证 tree 都不同"
CONCLUSION_UNVERIFIED = "CI gate: UNVERIFIED-MAIN — main tip {main} 从未出现在任何 PR run 的 head 里"
CONCLUSION_UNKNOWN = "CI gate: UNKNOWN — 无法读取 GitHub API（{detail}）"
CONCLUSION_UNREADABLE = "CI gate: UNKNOWN-EVIDENCE — 证据不可读，不可判为 OK（{detail}）"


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


def _pr_base_sha(run: dict[str, Any]) -> str:
    """The base commit the pull_request run was opened against, from the run payload.

    GitHub puts `pull_requests[0].base.sha` on a pull_request run, which is the
    one fact a squash merge needs: main's parent must be that very commit.
    """

    pulls = run.get("pull_requests")
    if isinstance(pulls, list) and pulls and isinstance(pulls[0], dict):
        base = pulls[0].get("base")
        if isinstance(base, dict):
            sha = str(base.get("sha") or "").strip()
            if sha:
                return sha
    return ""


def _merged_pr_entry(value: Any) -> tuple[int, str]:
    """(pr_number, pr_head_sha) from a merged-PR map value; int is a legacy map."""

    if isinstance(value, (tuple, list)) and len(value) == 2:
        number, head = value
        try:
            return int(number), str(head or "")
        except (TypeError, ValueError):
            return 0, str(head or "")
    try:
        return int(value), ""
    except (TypeError, ValueError):
        return 0, ""


def _merged_pr_map(*, repo: str) -> tuple[dict[str, tuple[int, str]], str]:
    """{merge_commit_sha: pr_number} for recently merged PRs — one API call.

    A merge-commit merge leaves the PR's `merge_commit_sha` on main's first
    parent, so this is proof by identity. Reading it per run would cost one API
    call per PR; one listing answers the same question for the whole window.

    The listing is pinned to `base=main`: a merge into any other branch can
    never leave its merge_commit_sha on main's tip, so counting it would only
    spend window budget on PRs that cannot match. `per_page` is not infinite,
    and a full page means the window may have cut off an older merge — that is
    reported (``MERGED_WINDOW_TRUNCATED``) instead of being mistaken for "no
    merge matches", which would read as a bare unverified tip.
    """

    ok, payload, detail = _gh_json(
        f"repos/{repo}/pulls?state=closed&base={MAIN_BRANCH}&sort=updated"
        f"&direction=desc&per_page={PER_PAGE}"
    )
    if not ok or not isinstance(payload, list):
        return {}, detail or "gh api returned a non-list payload"
    mapping: dict[str, tuple[int, str]] = {}
    for item in payload:
        if not isinstance(item, dict) or not item.get("merged_at"):
            continue
        sha = str(item.get("merge_commit_sha") or "").strip()
        number = item.get("number")
        if not sha or not isinstance(number, int):
            continue
        # The merged PR's head travels with the number: a pull_request run for a
        # merged PR does not always carry a `pull_requests` payload (older runs
        # answer `null`), so the PR number cannot always be read back from the
        # run. The head commit still says which content was verified.
        head = item.get("head")
        head_sha = ""
        if isinstance(head, dict):
            head_sha = str(head.get("sha") or "").strip()
        mapping[sha] = (number, head_sha)
    if len(payload) >= PER_PAGE:
        # A full page: the most recently updated PER_PAGE closed PRs filled the
        # window, so an older merge_commit_sha may fall outside it. Say so; the
        # caller treats this as a warning, never as unreadable evidence.
        return mapping, (
            f"{MERGED_WINDOW_TRUNCATED}: the listing returned a full page "
            f"(per_page={PER_PAGE}); an older merge_commit_sha of base=main may "
            "fall outside the window"
        )
    return mapping, ""


def _first_parent(*, root: Path | None, sha: str) -> str:
    """`sha^`, or "" when unreadable. Delegates to the sibling script."""

    return str(_carrier_module()._first_parent(root=root, sha=sha) or "")


def _diff_patch_id(*, root: Path | None, base: str, head: str) -> tuple[str, str]:
    """(patch_id, detail); an empty id always means "no evidence", never "equal"."""

    patch_id, detail = _carrier_module()._diff_patch_id(root=root, base=base, head=head)
    return str(patch_id or ""), str(detail or "")


def _object_present(*, root: Path | None, sha: str) -> bool:
    """True when `sha` resolves to a commit in the local clone.

    Only a *readable* repository can say an object is absent: when git cannot
    even open the repo here, the existence question is unanswerable and the
    patch-id attempt below is allowed to decide instead of pre-empting it.
    """

    if root is None or not sha:
        return False
    repo_code, _out, _err = _exec(["git", "-C", str(root), "rev-parse", "--git-dir"])
    if repo_code != 0:
        return True
    code, _stdout, _stderr = _exec(
        ["git", "-C", str(root), "cat-file", "-e", f"{sha}^{{commit}}"]
    )
    return code == 0


def _unreadable_candidate(*, root: Path | None, base: str, head: str) -> str:
    """Why this candidate cannot be compared, or "" when both ends resolve.

    A shallow CI checkout only holds the commits the run needs, so the head of
    a long-closed PR (or its base) can be absent. Comparing it would fail with
    `Invalid symmetric difference expression` — a fact about the clone, not
    about main's tip. Such a candidate is skipped and the reason recorded;
    it never promotes the whole judgement to UNKNOWN on its own.
    """

    if root is None:
        # Nothing can be proven about object availability, but the patch-id
        # attempt below still decides; do not pre-empt it here.
        return ""
    for label, sha in (("base", base), ("head", head)):
        if not _object_present(root=root, sha=sha):
            return f"{label} {sha[:7]} unreadable (not in clone)"
    return ""


def _with_skips(detail: str, skipped: list[str]) -> str:
    """Append the skipped-candidate notes to a detail line, when any."""

    if not skipped:
        return detail
    return f"{detail}；{'；'.join(skipped)}"


def _skipped_notes(detail: str) -> list[str]:
    """Extract the `skipped PR #...` notes appended to a verdict detail."""

    return [part.strip() for part in detail.split("；") if "skipped PR #" in part]


def write_github_summary(path: Path, *, result: TreeResult) -> None:
    """Append skipped-candidate notes to `$GITHUB_STEP_SUMMARY` when any exist.

    The step summary is an audit trail, not a second verdict: it carries only
    the skipped count and each reason (and never changes the verdict's exit
    code). Normal paths with no skipped candidates write nothing, and a
    non-writable path is ignored so a healthy verdict cannot be turned red.
    """

    skipped = _skipped_notes(result.detail)
    if not skipped:
        return
    lines = [
        GITHUB_SUMMARY_HEADER,
        "",
        f"CI gate skipped candidates: {len(skipped)}",
        *(f"- {note}" for note in skipped),
    ]
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as handle:
            handle.write("\n".join(lines) + "\n")
    except OSError:
        return


def _is_ancestor(*, root: Path | None, ancestor: str, descendant: str) -> bool:
    """True when `ancestor` is reachable from `descendant` (fail-closed: unknown → False)."""

    if root is None or not ancestor or not descendant:
        return False
    code, _stdout, _stderr = _exec(
        ["git", "-C", str(root), "merge-base", "--is-ancestor", ancestor, descendant]
    )
    return code == 0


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
    evidence: str = ""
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
        if self.status == STATUS_UNREADABLE:
            return CONCLUSION_UNREADABLE.format(detail=self.detail or "unreadable")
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
            "evidence": self.evidence,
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
    merged_prs: dict[str, Any] | None = None,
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
                    "base": _pr_base_sha(run),
                }
            )

    all_pr_heads = {
        str(run.get("head_sha") or "").strip()
        for run in runs
        if str(run.get("head_sha") or "").strip()
    }

    # ---- shape (a): the same commit, or the same tree ---------------------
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
                evidence=(
                    f"条件 (a) 同提交：main tip {main_sha} == PR #{item.get('pr')} 的 head "
                    f"{item['sha']}（tree {main_tree[:7]}）"
                ),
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
                evidence=(
                    f"条件 (a) 同树：main tree {main_tree} == PR #{item.get('pr')} 的 head "
                    f"{str(item['sha'])[:7]} tree {item['tree']!s}"
                ),
                repo=resolved_repo,
            )

    # Evidence that could not be read is never silence: it is recorded here and
    # turned into UNKNOWN (exit 3) *after* the remaining shapes had their say.
    unknown: list[str] = []
    # Non-fatal coverage warning from `_merged_pr_map` (a full page); surfaced in
    # the detail so a reader knows the window may have cut off an older merge.
    truncation_note = ""

    # ---- shape (b): squash — same parent commit, same patch ---------------
    main_parent = _first_parent(root=root, sha=main_sha) if root is not None else ""
    if root is not None and not main_parent:
        unknown.append(f"cannot read the first parent of main tip {main_sha[:7]}")
    # Candidates whose objects do not resolve (a shallow CI clone only holds the
    # commits the run needs) are *skipped*, never promoted to "all evidence is
    # unreadable": one stale PR from long ago must not turn a decidable case
    # into exit 3. The reason is kept so a reader sees what was not compared,
    # and it only becomes UNKNOWN when no candidate was readable at all.
    skipped: list[str] = []
    comparable = 0
    main_patch = ""
    if main_parent:
        main_patch, main_patch_detail = _diff_patch_id(
            root=root, base=main_parent, head=main_sha
        )
        if not main_patch:
            # main's own tip cannot be read: this is evidence about nothing.
            unknown.append(
                f"patch-id unreadable for main tip {main_sha[:7]} 的父提交 "
                f"{main_parent[:7]}: {main_patch_detail}"
            )
    if main_patch:
        for item in verified:
            base = str(item.get("base") or "")
            head = str(item.get("sha") or "")
            if not base or not head:
                continue
            # main can move between the PR's green run and the squash landing on
            # top of it. Requiring `base == main_parent` would then fall through
            # to UNVERIFIED-MAIN (exit 6) even though the squash is provably the
            # same patch. Accept the PR's base as *an ancestor* of main's parent
            # and prove equivalence below with patch-ids; when that ancestry
            # cannot be established nothing is accepted (fail-closed).
            main_moved = base != main_parent
            if main_moved and not _is_ancestor(
                root=root, ancestor=base, descendant=main_parent
            ):
                continue
            unreadable = _unreadable_candidate(root=root, base=base, head=head)
            if unreadable:
                skipped.append(f"skipped PR #{item.get('pr')}: {unreadable}")
                continue
            pr_patch, pr_detail = _diff_patch_id(root=root, base=base, head=head)
            if not pr_patch:
                skipped.append(
                    f"skipped PR #{item.get('pr')}: head {head[:7]} unreadable "
                    f"({pr_detail})"
                )
                continue
            comparable += 1
            if main_patch == pr_patch:
                return TreeResult(
                    ok=True,
                    status=STATUS_OK,
                    main_sha=main_sha,
                    main_tree=main_tree,
                    verified_sha=head,
                    verified_tree=str(item.get("tree") or ""),
                    verified_run_id=item.get("run_id"),
                    verified_pr=item.get("pr"),
                    verified_runs=len(verified),
                    detail=_with_skips(
                        "main tip is the squash of a verified PR "
                        "(same parent commit, same patch-id)",
                        skipped,
                    ),
                    evidence=(
                        f"条件 (b) squash：main tip {main_sha[:7]} 的父提交 "
                        f"{main_parent[:7]} == PR #{item.get('pr')} base {base[:7]}；"
                        f"patch-id {main_patch} == {pr_patch}"
                        + ("；main 在 PR base 之后前进（base 为 main 父提交的祖先）" if main_moved else "")
                    ),
                    repo=resolved_repo,
                )

    # ---- shape (c): the merge commit itself ------------------------------
    if merged_prs is None:
        merged_prs, merged_detail = _merged_pr_map(repo=resolved_repo)
        if merged_detail.startswith(MERGED_WINDOW_TRUNCATED):
            # A full page is a warning about coverage, not unreadable evidence:
            # the mapping below is still valid for what it did return. Record it
            # so a reader can see the window may have cut off an older merge.
            truncation_note = merged_detail
        elif merged_detail:
            unknown.append(f"cannot list merged PRs: {merged_detail}")
    if merged_prs and main_sha in merged_prs:
        merged_pr, merged_head = _merged_pr_entry(merged_prs[main_sha])
        # A merge_commit_sha on main's tip only proves *a PR landed there*; it
        # does not prove that PR's CI was green. Shape (c) therefore only counts
        # when that same PR also owns a successful pull_request run, so the
        # claim stays "verified by a green PR run" rather than "was merged".
        verified_prs = {
            int(item["pr"])
            for item in verified
            if isinstance(item.get("pr"), int)
        }
        verified_heads = {
            str(item.get("sha") or "").strip()
            for item in verified
            if str(item.get("sha") or "").strip()
        }
        # Older pull_request runs answer `pull_requests: null`, so the PR number
        # cannot always be read back from the run. The merged PR's own head still
        # names the content its green run verified: match on either identity.
        matched_by_head = bool(merged_head) and merged_head in verified_heads
        if merged_pr in verified_prs or matched_by_head:
            return TreeResult(
                ok=True,
                status=STATUS_OK,
                main_sha=main_sha,
                main_tree=main_tree,
                verified_sha=main_sha,
                verified_tree=main_tree,
                verified_pr=merged_pr,
                verified_runs=len(verified),
                detail=_with_skips(
                    "main tip is the merge_commit_sha of a merged PR "
                    "that also carries a green pull_request run",
                    skipped,
                ),
                evidence=(
                    f"条件 (c) merge-commit：PR #{merged_pr} 的 "
                    f"merge_commit_sha {main_sha} == main tip，且该 PR 有成功的 "
                    f"pull_request run"
                    + (f"（head {merged_head[:7]}）" if matched_by_head else "")
                ),
                repo=resolved_repo,
            )
        # The merged PR owns no green run: the merge alone is not verification.
        # Fall through to the stale/unverified verdicts below so the result stays
        # non-zero without pretending the evidence was unreadable.

    if main_parent and main_patch and comparable == 0 and skipped:
        # Candidates existed and main's own patch was readable, yet not one of
        # them could be compared: that is *no readable evidence* (exit 3), not a
        # silent "no match", and certainly not OK.
        unknown.append("no readable squash candidate: " + "; ".join(skipped))

    if unknown:
        return TreeResult(
            ok=False,
            status=STATUS_UNREADABLE,
            main_sha=main_sha,
            main_tree=main_tree,
            verified_runs=len(verified),
            detail="; ".join(unknown),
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
    detail = (
        f"main tip {main_sha[:7]} 不满足三种落地形态（同提交/同树、squash patch-id 等价、"
        f"merge_commit_sha 相同）；已比对 {len(all_pr_heads)} 个 PR run head 与 "
        f"{len(verified)} 条绿色 run"
    )
    if truncation_note:
        # Surface the coverage warning on the verdict a reader actually sees.
        detail = f"{detail}；{truncation_note}"
    # Skipped candidates are named on the non-OK verdict too: "not compared" must
    # never read as "compared and unequal".
    detail = _with_skips(detail, skipped)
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
        detail=detail,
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
    parser.add_argument(
        "--github-summary",
        default=None,
        help="Append skipped-candidate notes here (pass $GITHUB_STEP_SUMMARY).",
    )
    args = parser.parse_args(argv)
    mode = str(args.mode)
    summary_path = (
        Path(str(args.github_summary)).expanduser().resolve()
        if args.github_summary
        else Path(os.environ["GITHUB_STEP_SUMMARY"]).expanduser().resolve()
        if os.environ.get("GITHUB_STEP_SUMMARY")
        else None
    )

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
    if result.evidence:
        # Audit trail: PR number plus tree / patch-id / merge_commit_sha, so a
        # reader can re-run the proof by hand instead of trusting the verdict.
        print(f"CI gate evidence: {result.evidence}")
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
    if summary_path is not None:
        write_github_summary(summary_path, result=result)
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
