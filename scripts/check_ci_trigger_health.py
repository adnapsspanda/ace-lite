#!/usr/bin/env python
"""Two-layer CI trigger health check: declaration (static) + liveness.

Why this exists: `.github/workflows/ci.yml` already declares `push` (main,
release/**), `pull_request` and `workflow_dispatch`, yet every one of the
repository's 28 recorded runs is `workflow_dispatch` — `event=push`,
`pull_request` and `schedule` add up to zero. The declaration was never the
problem; the mechanism is dead. A gate that only reads the YAML would stay
green forever, so this script checks both halves:

1. Static layer — parse `.github/workflows/ci.yml` and assert the three
   triggers exist: `push` including `branches: main`, `pull_request`,
   `workflow_dispatch`. Any missing item fails (exit 1) and is named.
2. Liveness layer — ask the GitHub API for `event=push&branch=main` runs,
   assert at least one run was created inside the last N days (default 7), and
   assert that the newest such run's `head_sha` equals the current
   `origin/main` SHA. A run from last week for an older commit proves nothing
   about the commit that is on main now, so an old run is STALE, not OK.
   `release/**` pushes and `workflow_dispatch` runs are excluded by the query
   and re-checked run by run.

The liveness layer is its own signal, never a silent pass and never a silent
downgrade to report-only (downgrading needs an owner-approved ledger entry):

    CI liveness: OK — 最近 7 天 N 次 push run
    CI liveness: DEAD — 最近 7 天 0 次 push run，远端未验证
    CI liveness: STALE — 最近 push run 为 abc1234，origin/main 为 def5678，main 最新提交未被 CI 验证
    CI liveness: UNKNOWN — 无法访问 GitHub API
    CI liveness: UNVERIFIABLE — 所选载体没有可观测的远端 CI

The verdict is split in two on purpose: the *carrier* says what could be
observed (GitHub Actions via `gh`, or no remote at all) and the *conclusion*
says what was observed. Carriers are pluggable — `GhProvider` is the default,
`NullProvider` is for a local-only gate and answers UNVERIFIABLE instead of
crashing or quietly passing. The policy is not hard-wired to GitHub.

Exit codes:
    0  both layers green
    1  static layer failed (a declared trigger is missing)
    2  usage / argument error
    3  liveness layer not green (DEAD, STALE or UNKNOWN) — separate from 1
    4  UNVERIFIABLE: the selected carrier has no observable remote CI

Offline, without `gh`, or unauthenticated the static layer still runs and the
liveness layer reports UNKNOWN with exit code 3, so an unverifiable remote can
never look like a pass.

`--json` prints one machine-readable payload (static.layer, static.ok,
liveness.layer, liveness.ok, liveness.push_runs_7d, verdict, ...) so the
quality gate can count "not verified" separately from "failed".

Usage:
    python scripts/check_ci_trigger_health.py --root . --json
    python scripts/check_ci_trigger_health.py --repo owner/name --days 7
"""

from __future__ import annotations

# ruff: noqa: RUF001, RUF002 (fixed liveness conclusions carry a full-width comma)
import argparse
import json
import os
import re
import subprocess
import sys
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Protocol

import yaml

# Exit codes. 1 is the static layer, 2 is usage, 3 is the liveness layer; the
# liveness signal is deliberately separate so a red gate can say "remote not
# verified" instead of blurring it into "a test failed".
STATIC_EXIT = 1
USAGE_EXIT = 2
LIVENESS_EXIT = 3
UNVERIFIABLE_EXIT = 4

DEFAULT_WINDOW_DAYS = 7
DEFAULT_WORKFLOW = Path(".github/workflows/ci.yml")
MAIN_BRANCH = "main"
PER_PAGE = 100

CONCLUSION_OK = "CI liveness: OK — 最近 {days} 天 {count} 次 push run"
CONCLUSION_DEAD = "CI liveness: DEAD — 最近 {days} 天 0 次 push run，远端未验证"
CONCLUSION_STALE = (
    "CI liveness: STALE — 最近 push run 为 {run_sha}，origin/main 为 {base_sha}，"
    "main 最新提交未被 CI 验证"
)
CONCLUSION_UNKNOWN = "CI liveness: UNKNOWN — 无法访问 GitHub API"
CONCLUSION_UNVERIFIABLE = "CI liveness: UNVERIFIABLE — {reason}"

CARRIER_GITHUB = "github-actions"
CARRIER_NONE = "none"

STATUS_OK = "ok"
STATUS_DEAD = "dead"
STATUS_STALE = "stale"
STATUS_UNKNOWN = "unknown"
STATUS_UNVERIFIABLE = "unverifiable"

_MISSING = object()


@dataclass(slots=True)
class StaticResult:
    ok: bool
    missing: list[str] = field(default_factory=list)
    present: list[str] = field(default_factory=list)
    workflow_path: str = ""
    error: str = ""

    def to_payload(self) -> dict[str, Any]:
        return {
            "layer": "static",
            "ok": bool(self.ok),
            "workflow_path": self.workflow_path,
            "present": list(self.present),
            "missing": list(self.missing),
            "error": self.error,
        }


@dataclass(slots=True)
class LivenessResult:
    ok: bool
    status: str  # ok | dead | stale | unknown | unverifiable
    push_runs_7d: int | None
    detail: str = ""
    repo: str = ""
    total_count: int | None = None
    window_days: int = DEFAULT_WINDOW_DAYS
    provider: str = "gh"
    carrier: str = CARRIER_GITHUB
    base_sha: str = ""
    run_sha: str = ""
    run_created_at: str = ""

    def conclusion_line(self) -> str:
        if self.status == STATUS_OK:
            return CONCLUSION_OK.format(days=self.window_days, count=int(self.push_runs_7d or 0))
        if self.status == STATUS_DEAD:
            return CONCLUSION_DEAD.format(days=self.window_days)
        if self.status == STATUS_STALE:
            return CONCLUSION_STALE.format(
                run_sha=self.run_sha[:7] or "unknown",
                base_sha=self.base_sha[:7] or "unknown",
            )
        if self.status == STATUS_UNVERIFIABLE:
            return CONCLUSION_UNVERIFIABLE.format(
                reason=self.detail or "所选载体没有可观测的远端 CI"
            )
        return CONCLUSION_UNKNOWN

    def to_payload(self) -> dict[str, Any]:
        return {
            "layer": "liveness",
            "ok": bool(self.ok),
            "status": self.status,
            "push_runs_7d": self.push_runs_7d,
            "window_days": int(self.window_days),
            "total_count": self.total_count,
            "repo": self.repo,
            "provider": self.provider,
            "carrier": self.carrier,
            "base_sha": self.base_sha,
            "run_sha": self.run_sha,
            "run_created_at": self.run_created_at,
            "detail": self.detail,
            "conclusion": self.conclusion_line(),
        }


@dataclass(slots=True)
class Report:
    static: StaticResult
    liveness: LivenessResult | None
    verdict: str  # "ok" | "static_failed" | "dead" | "stale" | "unknown" | "unverifiable"

    @property
    def exit_code(self) -> int:
        if self.verdict == "ok":
            return 0
        if self.verdict == "static_failed":
            return STATIC_EXIT
        if self.verdict == STATUS_UNVERIFIABLE:
            return UNVERIFIABLE_EXIT
        return LIVENESS_EXIT

    def to_payload(self) -> dict[str, Any]:
        return {
            "verdict": self.verdict,
            "static": self.static.to_payload(),
            "liveness": self.liveness.to_payload() if self.liveness is not None else None,
        }


# --------------------------------------------------------------------------
# Static layer
# --------------------------------------------------------------------------


def _triggers_block(payload: dict[str, Any]) -> Any:
    """Return the `on:` block, tolerating YAML 1.1 turning it into boolean True."""

    for key in ("on", True, "On", "ON"):
        if key in payload:
            return payload[key]
    return None


def _as_trigger_keys(triggers: Any) -> dict[str, Any]:
    if isinstance(triggers, str):
        return {triggers: None}
    if isinstance(triggers, list):
        return {str(item): None for item in triggers}
    if isinstance(triggers, dict):
        return {str(key): value for key, value in triggers.items()}
    return {}


def check_static(*, workflow_path: Path) -> StaticResult:
    path = Path(workflow_path)
    result = StaticResult(ok=False, workflow_path=str(path))
    if not path.exists() or not path.is_file():
        result.missing.extend(["push", "pull_request", "workflow_dispatch"])
        result.error = f"workflow file missing: {path}"
        return result
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        result.missing.extend(["push", "pull_request", "workflow_dispatch"])
        result.error = f"workflow yaml parse error: {exc.__class__.__name__}: {exc}"
        return result
    if not isinstance(payload, dict):
        result.missing.extend(["push", "pull_request", "workflow_dispatch"])
        result.error = "workflow yaml root is not a mapping"
        return result

    triggers = _as_trigger_keys(_triggers_block(payload))
    if not triggers:
        result.missing.extend(["push", "pull_request", "workflow_dispatch"])
        result.error = "workflow has no `on:` trigger block"
        return result

    push = triggers.get("push", _MISSING)
    if push is _MISSING:
        result.missing.append("push")
    elif push is None:
        # `push:` with no filters fires on every branch, main included.
        result.present.append(f"push (branches: {MAIN_BRANCH})")
    elif isinstance(push, dict):
        branches_raw = push.get("branches")
        branches = (
            [str(item).strip() for item in branches_raw]
            if isinstance(branches_raw, list)
            else []
        )
        if branches and MAIN_BRANCH in branches:
            result.present.append(f"push (branches: {MAIN_BRANCH})")
        elif branches:
            result.missing.append(
                f"push.branches: {MAIN_BRANCH} (declared: {', '.join(branches)})"
            )
        elif push:
            # Filters such as tags/paths without branches never fire on main.
            result.missing.append(f"push.branches: {MAIN_BRANCH} (no branches filter)")
        else:
            result.present.append(f"push (branches: {MAIN_BRANCH})")
    else:
        result.present.append(f"push (branches: {MAIN_BRANCH})")

    if "pull_request" in triggers:
        result.present.append("pull_request")
    else:
        result.missing.append("pull_request")

    if "workflow_dispatch" in triggers:
        result.present.append("workflow_dispatch")
    else:
        result.missing.append("workflow_dispatch")

    result.ok = not result.missing
    return result


def static_conclusion_line(*, result: StaticResult) -> str:
    if result.ok:
        return "CI static: OK — triggers present: " + ", ".join(result.present)
    detail = "; ".join(result.missing)
    line = f"CI static: FAIL — 缺少触发项: {detail}"
    if result.error:
        line += f" ({result.error})"
    return line


# --------------------------------------------------------------------------
# Liveness layer
# --------------------------------------------------------------------------


def _exec(command: list[str], *, timeout: float = 30.0) -> tuple[int, str, str]:
    """Run a command; a missing binary reports as returncode 127 instead of raising."""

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


_REMOTE_RE = re.compile(r"github\.com[:/]+(?P<owner>[^/\s]+)/(?P<repo>[^/\s]+)")


def _repo_from_git_remote() -> str | None:
    for remote in ("origin", "upstream"):
        code, stdout, _stderr = _exec(["git", "remote", "get-url", remote])
        if code != 0:
            continue
        match = _REMOTE_RE.search(stdout.strip())
        if match is None:
            continue
        repo = re.sub(r"\.git$", "", match.group("repo"))
        return f"{match.group('owner')}/{repo}"
    return None


def _repo_from_gh() -> str | None:
    code, stdout, _stderr = _exec(
        ["gh", "repo", "view", "--json", "nameWithOwner", "--jq", ".nameWithOwner"]
    )
    if code != 0:
        return None
    value = stdout.strip()
    return value or None


def resolve_repo(*, explicit: str | None = None) -> str | None:
    if explicit and explicit.strip():
        return explicit.strip()
    env_value = os.environ.get("GITHUB_REPOSITORY", "").strip()
    if env_value:
        return env_value
    return _repo_from_gh() or _repo_from_git_remote()


def fetch_push_runs(*, repo: str, per_page: int = PER_PAGE) -> tuple[bool, dict[str, Any] | None, str]:
    """Read `event=push&branch=main` runs. Returns (ok, payload, detail)."""

    endpoint = f"repos/{repo}/actions/runs?event=push&branch={MAIN_BRANCH}&per_page={per_page}"
    code, stdout, stderr = _exec(["gh", "api", endpoint])
    if code != 0:
        detail = (stderr or stdout).strip() or f"gh api exited {code}"
        return False, None, detail
    try:
        payload = json.loads(stdout)
    except json.JSONDecodeError as exc:
        return False, None, f"gh api returned non-json output: {exc}"
    if not isinstance(payload, dict):
        return False, None, "gh api returned a non-object payload"
    return True, payload, ""


def _parse_created_at(value: Any) -> datetime | None:
    text = str(value or "").strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed


def recent_push_runs(
    *,
    payload: dict[str, Any],
    window_days: int,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Runs that count: event=push, branch main, created inside the window."""

    reference = now if isinstance(now, datetime) else datetime.now(timezone.utc)
    cutoff = reference - timedelta(days=int(window_days))
    runs_raw = payload.get("workflow_runs")
    runs = runs_raw if isinstance(runs_raw, list) else []
    kept: list[dict[str, Any]] = []
    for run in runs:
        if not isinstance(run, dict):
            continue
        # The API query already filters these; re-check per run so a loosened
        # query can never inflate the count with release/** or dispatch runs.
        if str(run.get("event") or "") != "push":
            continue
        if str(run.get("head_branch") or "") != MAIN_BRANCH:
            continue
        created = _parse_created_at(run.get("created_at"))
        if created is None or created < cutoff:
            continue
        kept.append(run)
    return kept


def count_recent_push_runs(
    *,
    payload: dict[str, Any],
    window_days: int,
    now: datetime | None = None,
) -> int:
    return len(recent_push_runs(payload=payload, window_days=window_days, now=now))


def _newest_run(runs: list[dict[str, Any]]) -> dict[str, Any] | None:
    newest: dict[str, Any] | None = None
    newest_at: datetime | None = None
    for run in runs:
        created = _parse_created_at(run.get("created_at"))
        if created is None:
            continue
        if newest_at is None or created > newest_at:
            newest, newest_at = run, created
    return newest


def _total_count(payload: dict[str, Any]) -> int | None:
    raw = payload.get("total_count")
    return int(raw) if isinstance(raw, int) else None


# --------------------------------------------------------------------------
# Liveness providers (the carrier)
# --------------------------------------------------------------------------


class LivenessProvider(Protocol):
    """Carrier interface: what remote CI, if any, can be observed.

    Splitting the carrier out keeps the check from being hard-wired to GitHub.
    A local-only gate selects `NullProvider` and gets UNVERIFIABLE (exit 4)
    instead of a crash or a silent pass; a future carrier (GitLab, Buildkite,
    a recorded run log) only has to implement these two methods.
    """

    name: str
    carrier: str

    def fetch_push_runs(
        self, *, repo: str, per_page: int = PER_PAGE
    ) -> tuple[bool, dict[str, Any] | None, str]: ...

    def resolve_base_sha(self, *, repo: str) -> tuple[str | None, str]: ...


@dataclass(slots=True)
class GhProvider:
    """GitHub Actions through the `gh` CLI."""

    root: Path | None = None
    name: str = "gh"
    carrier: str = CARRIER_GITHUB

    def fetch_push_runs(
        self, *, repo: str, per_page: int = PER_PAGE
    ) -> tuple[bool, dict[str, Any] | None, str]:
        return fetch_push_runs(repo=repo, per_page=per_page)

    def resolve_base_sha(self, *, repo: str) -> tuple[str | None, str]:
        """Current `main` SHA: git ls-remote first (offline git repo), then the API."""

        if isinstance(self.root, Path):
            code, stdout, stderr = _exec(
                ["git", "-C", str(self.root), "ls-remote", "origin", "refs/heads/main"]
            )
            if code == 0:
                for line in stdout.splitlines():
                    parts = line.split()
                    if len(parts) >= 2 and parts[1].endswith("refs/heads/main"):
                        return parts[0].strip(), ""
            else:
                _ = stderr
        code, stdout, stderr = _exec(
            ["gh", "api", f"repos/{repo}/commits/{MAIN_BRANCH}", "--jq", ".sha"]
        )
        if code != 0:
            detail = (stderr or stdout).strip() or f"gh api exited {code}"
            return None, f"cannot read {MAIN_BRANCH} sha: {detail}"
        sha = stdout.strip().splitlines()[0].strip() if stdout.strip() else ""
        if not sha:
            return None, f"cannot read {MAIN_BRANCH} sha: empty response"
        return sha, ""


@dataclass(slots=True)
class NullProvider:
    """No observable remote CI (local-only gate): answers UNVERIFIABLE."""

    reason: str = "所选载体没有可观测的远端 CI（本地门禁）"
    name: str = "none"
    carrier: str = CARRIER_NONE

    def fetch_push_runs(
        self, *, repo: str, per_page: int = PER_PAGE
    ) -> tuple[bool, dict[str, Any] | None, str]:
        _ = (repo, per_page)
        return False, None, self.reason

    def resolve_base_sha(self, *, repo: str) -> tuple[str | None, str]:
        _ = repo
        return None, self.reason


def select_provider(*, name: str = "gh", root: Path | None = None) -> LivenessProvider:
    if name == "none":
        return NullProvider()
    return GhProvider(root=root)


def check_liveness(
    *,
    repo: str | None,
    window_days: int = DEFAULT_WINDOW_DAYS,
    now: datetime | None = None,
    provider: LivenessProvider | None = None,
    expected_sha: str | None = None,
    check_sha: bool = True,
) -> LivenessResult:
    carrier = provider if provider is not None else GhProvider()
    window = int(window_days)
    if carrier.carrier == CARRIER_NONE:
        return LivenessResult(
            ok=False,
            status=STATUS_UNVERIFIABLE,
            push_runs_7d=None,
            detail=str(getattr(carrier, "reason", "") or "no observable remote CI"),
            repo=repo or "",
            window_days=window,
            provider=carrier.name,
            carrier=carrier.carrier,
        )
    if not repo:
        return LivenessResult(
            ok=False,
            status=STATUS_UNKNOWN,
            push_runs_7d=None,
            detail="cannot resolve owner/repo (no --repo, GITHUB_REPOSITORY or git remote)",
            window_days=window,
            provider=carrier.name,
            carrier=carrier.carrier,
        )
    ok, payload, detail = carrier.fetch_push_runs(repo=repo)
    if not ok or payload is None:
        return LivenessResult(
            ok=False,
            status=STATUS_UNKNOWN,
            push_runs_7d=None,
            detail=detail,
            repo=repo,
            window_days=window,
            provider=carrier.name,
            carrier=carrier.carrier,
        )
    runs = recent_push_runs(payload=payload, window_days=window_days, now=now)
    total = _total_count(payload)
    if not runs:
        return LivenessResult(
            ok=False,
            status=STATUS_DEAD,
            push_runs_7d=0,
            detail=(
                f"0 push runs on {MAIN_BRANCH} in the last {window}d "
                f"(api total_count={total if total is not None else 'unknown'})"
            ),
            repo=repo,
            total_count=total,
            window_days=window,
            provider=carrier.name,
            carrier=carrier.carrier,
        )
    newest = _newest_run(runs)
    run_sha = str((newest or {}).get("head_sha") or "").strip()
    run_created = str((newest or {}).get("created_at") or "").strip()
    base_sha = (expected_sha or "").strip()
    sha_detail = ""
    if check_sha:
        if not base_sha:
            base_sha, sha_detail = carrier.resolve_base_sha(repo=repo)
        if not base_sha:
            return LivenessResult(
                ok=False,
                status=STATUS_UNKNOWN,
                push_runs_7d=len(runs),
                detail=(
                    f"{len(runs)} push runs in the last {window}d but the current "
                    f"{MAIN_BRANCH} sha is unknown: {sha_detail or 'unresolved'}"
                ),
                repo=repo,
                total_count=total,
                window_days=window,
                provider=carrier.name,
                carrier=carrier.carrier,
                run_sha=run_sha,
                run_created_at=run_created,
            )
        if not run_sha:
            return LivenessResult(
                ok=False,
                status=STATUS_UNKNOWN,
                push_runs_7d=len(runs),
                detail=f"newest push run has no head_sha; {MAIN_BRANCH} is {base_sha[:7]}",
                repo=repo,
                total_count=total,
                window_days=window,
                provider=carrier.name,
                carrier=carrier.carrier,
                base_sha=base_sha,
                run_created_at=run_created,
            )
        if run_sha != base_sha:
            return LivenessResult(
                ok=False,
                status=STATUS_STALE,
                push_runs_7d=len(runs),
                detail=(
                    f"newest push run {run_sha[:7]} ({run_created or 'unknown time'}) is not "
                    f"{MAIN_BRANCH} {base_sha[:7]}: main has moved past the last verified commit"
                ),
                repo=repo,
                total_count=total,
                window_days=window,
                provider=carrier.name,
                carrier=carrier.carrier,
                base_sha=base_sha,
                run_sha=run_sha,
                run_created_at=run_created,
            )
    return LivenessResult(
        ok=True,
        status=STATUS_OK,
        push_runs_7d=len(runs),
        detail=(
            f"{len(runs)} push runs on {MAIN_BRANCH} in the last {window}d"
            + (f", newest {run_sha[:7] or 'unknown'} == {MAIN_BRANCH} {base_sha[:7]}" if check_sha else "")
        ),
        repo=repo,
        total_count=total,
        window_days=window,
        provider=carrier.name,
        carrier=carrier.carrier,
        base_sha=base_sha,
        run_sha=run_sha,
        run_created_at=run_created,
    )


# --------------------------------------------------------------------------
# Report / CLI
# --------------------------------------------------------------------------


def build_report(
    *,
    root: Path,
    workflow_path: Path | None = None,
    repo: str | None = None,
    window_days: int = DEFAULT_WINDOW_DAYS,
    now: datetime | None = None,
    skip_liveness: bool = False,
    provider: LivenessProvider | None = None,
    expected_sha: str | None = None,
) -> Report:
    resolved_workflow = (
        Path(workflow_path)
        if isinstance(workflow_path, Path)
        else Path(root) / DEFAULT_WORKFLOW
    )
    static = check_static(workflow_path=resolved_workflow)
    if not static.ok:
        return Report(static=static, liveness=None, verdict="static_failed")
    if skip_liveness:
        return Report(static=static, liveness=None, verdict="ok")
    resolved_provider = (
        provider if provider is not None else GhProvider(root=Path(root))
    )
    liveness = check_liveness(
        repo=resolve_repo(explicit=repo),
        window_days=window_days,
        now=now,
        provider=resolved_provider,
        expected_sha=expected_sha,
    )
    return Report(static=static, liveness=liveness, verdict=liveness.status)


def _print_report(*, report: Report, json_output: bool) -> None:
    print(static_conclusion_line(result=report.static))
    if report.static.missing:
        print("CI static missing: " + ", ".join(report.static.missing))
    if report.liveness is None:
        if report.verdict == "static_failed":
            print("CI liveness: NOT RUN — static layer failed first")
        else:
            print("CI liveness: SKIPPED — --skip-liveness")
    else:
        print(report.liveness.conclusion_line())
        if report.liveness.status != "ok" and report.liveness.detail:
            print(f"CI liveness detail: {report.liveness.detail}")
    if json_output:
        print(json.dumps(report.to_payload(), ensure_ascii=False))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Two-layer CI trigger health check: static workflow declaration plus "
            "recent push-run liveness against the GitHub API."
        )
    )
    parser.add_argument("--root", default=".", help="Repository root path.")
    parser.add_argument(
        "--workflow",
        default=None,
        help=f"Workflow file to inspect (default: <root>/{DEFAULT_WORKFLOW.as_posix()}).",
    )
    parser.add_argument(
        "--repo",
        default=None,
        help="owner/repo for the liveness query (default: GITHUB_REPOSITORY, gh, git remote).",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=DEFAULT_WINDOW_DAYS,
        help=f"Liveness window in days (default: {DEFAULT_WINDOW_DAYS}).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Print the machine-readable payload (static/liveness/verdict) to stdout.",
    )
    parser.add_argument(
        "--provider",
        choices=("gh", "none"),
        default="gh",
        help=(
            "Liveness carrier: `gh` (GitHub Actions, default) or `none` "
            "(local-only gate: reports UNVERIFIABLE with exit 4)."
        ),
    )
    parser.add_argument(
        "--expect-sha",
        default=None,
        help=(
            "Expected current main SHA (default: git ls-remote origin, then the API). "
            "The newest push run must carry exactly this sha to count as OK."
        ),
    )
    parser.add_argument(
        "--skip-liveness",
        action="store_true",
        help=(
            "Static layer only. Debug aid; the quality gate always runs both layers, "
            "so this can never enable a silent pass there."
        ),
    )
    args = parser.parse_args(argv)

    if int(args.days) <= 0:
        print(f"error: --days must be positive (got {args.days})", file=sys.stderr)
        return USAGE_EXIT

    root = Path(str(args.root)).expanduser().resolve()
    workflow_path = (
        Path(str(args.workflow)).expanduser().resolve() if args.workflow else None
    )

    report = build_report(
        root=root,
        workflow_path=workflow_path,
        repo=args.repo,
        window_days=int(args.days),
        skip_liveness=bool(args.skip_liveness),
        provider=select_provider(name=str(args.provider), root=root),
        expected_sha=str(args.expect_sha) if args.expect_sha else None,
    )
    _print_report(report=report, json_output=bool(args.json_output))
    return report.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
