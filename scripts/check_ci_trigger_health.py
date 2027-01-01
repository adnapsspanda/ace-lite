#!/usr/bin/env python
"""CI trigger health check: declaration (static) + per-event liveness.

Why this exists: `.github/workflows/ci.yml` already declares `push` (main,
release/**), `pull_request` and `workflow_dispatch`, yet the repository's
recorded history contains zero `event=push` runs — while `event=pull_request`
runs fire within seconds of opening or updating a PR. The declaration was never
the problem; the push mechanism is dead and the PR channel is alive. One DEAD
line must not hide a working channel, so liveness is judged per event:

    CI liveness: push=DEAD — 最近 7 天 0 次 push run on main
    CI liveness: pull_request=OK — 最近一次 run 52913689605 (2026-12-31T06:09:49Z, conclusion=success)
    CI liveness: pull_request=OK — 最近一次 run ... (..., conclusion=success, action=synchronize)
    CI liveness: push=STALE — 最近 push run 为 abc1234，main 为 def5678，main 最新提交未被 CI 验证
    CI liveness: pull_request=STALE — 最近一次 run <id> 的 head <sha7> 不是 PR 当前 head <sha7>
    CI liveness: pull_request=FAILED — 最近一次 run <id> (<time>, conclusion=failure)
    CI liveness: UNKNOWN — 无法访问 GitHub API
    CI liveness: UNVERIFIABLE — <reason>

Counting rules are fixed: the push channel counts only `event=push` runs on
`branch=main` (release/** pushes and `workflow_dispatch` runs are excluded by
the query and re-checked run by run), and the pull_request channel records the
triggering `action` (opened / reopened / synchronize / labeled) so a labelled
probe run can never be read as push-side activity.

Static layer — parse `.github/workflows/ci.yml` and assert the three triggers
exist: `push` including `branches: main`, `pull_request`, `workflow_dispatch`.
Any missing item fails (exit 1) and is named.

Bootstrap phase — blocking may be switched off only while the repository is in
a *season* the code itself can verify: `.github/ci-carrier.yml` carries exactly
one key, `phase: bootstrap|steady` (no default, no waivers, no expiry dates).
While `bootstrap` is legitimate the gate reports, and disappears the moment the
fact behind it changes: the phase is only legitimate while `main` does *not*
already carry a tree that some pull_request run has verified. Once `main` does,
the file still saying `bootstrap` is itself a failure (exit 3) — the switch
cannot outlive its reason, and nobody has to remember to flip it.

Exit codes:
    0  both channels OK (and the static layer green)
    1  static layer failed (a declared trigger is missing)
    2  usage / argument error
    3  liveness not green: DEAD, STALE, FAILED, UNKNOWN — or `phase: bootstrap`
       while main already carries a verified tree
    4  UNVERIFIABLE: the selected carrier has no observable remote CI
    5  BOOTSTRAP: blocking disabled by a legitimate `phase: bootstrap`

Two steps, not one. `run:` turns any non-zero exit into a failed job, so a
single step that both reports `BOOTSTRAP` and blocks in `steady` would block
during bootstrap as well. `--mode report` is the report step (it may go green
during a legitimate bootstrap, and legitimately fails when the carrier cannot
justify the season) and `--mode verdict` is the blocking step (it is skipped by
`if:` during bootstrap, with a named reason):

    report   0  the report was produced: static green and the season readable
             1  static layer failed
             2  `phase` invalid, empty, or an unknown key in an existing file
             3  no carrier file at all (no decision), or `phase: bootstrap`
                while main already carries a verified tree
    verdict  full liveness semantics, unchanged (0 / 3 / 4 / 5)

`--mode full` (the default) is the pre-existing single-step behaviour and is
what the quality gate calls.

Offline, without `gh`, or unauthenticated the static layer still runs and the
liveness layer reports UNKNOWN with exit code 3, so an unverifiable remote can
never look like a pass.

`--json` prints one machine-readable payload (static.layer, static.ok,
liveness.layer, liveness.ok, liveness.channels[], liveness.push_runs_7d,
liveness.phase, liveness.bootstrap, verdict) so the quality gate can count
"not verified", "bootstrap" and "failed" separately.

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
BOOTSTRAP_EXIT = 5

MODE_FULL = "full"
MODE_REPORT = "report"
MODE_VERDICT = "verdict"
MODES = (MODE_FULL, MODE_REPORT, MODE_VERDICT)

DEFAULT_WINDOW_DAYS = 7
DEFAULT_WORKFLOW = Path(".github/workflows/ci.yml")
MAIN_BRANCH = "main"
PER_PAGE = 100

CONCLUSION_UNKNOWN = "CI liveness: UNKNOWN — 无法访问 GitHub API"
CONCLUSION_UNVERIFIABLE = "CI liveness: UNVERIFIABLE — {reason}"

CARRIER_GITHUB = "github-actions"
CARRIER_NONE = "none"

CHANNEL_PUSH = "push"
CHANNEL_PULL_REQUEST = "pull_request"

STATUS_OK = "ok"
STATUS_DEAD = "dead"
STATUS_STALE = "stale"
STATUS_FAILED = "failed"
# PENDING is not a verdict: a run exists for the PR head but has not finished.
# The gate must not call that red — inside CI that run is the gate itself.
STATUS_PENDING = "pending"
# NONE: every pull_request run that could testify was excluded (this run itself,
# or a sibling still executing for the same head). Not OK and not FAILED.
STATUS_NONE = "none"
STATUS_UNKNOWN = "unknown"
# `bootstrap` is a season, not a pass: blocking is off until the code's own
# legitimacy check says main already carries a verified tree.
STATUS_BOOTSTRAP = "bootstrap"
STATUS_BOOTSTRAP_INVALID = "bootstrap_invalid"
STATUS_UNVERIFIABLE = "unverifiable"

# `.github/ci-carrier.yml` has exactly two legal values and one key. There is no
# waivers section and no expiry date: bootstrap ends because a fact changed, not
# because a date passed, so a forgotten switch cannot keep the gate soft.
CARRIER_DECISION_FILE = Path(".github/ci-carrier.yml")
PHASE_BOOTSTRAP = "bootstrap"
PHASE_STEADY = "steady"
ALLOWED_PHASES = (PHASE_BOOTSTRAP, PHASE_STEADY)
CARRIER_DECISION_KEYS = ("phase",)

CONCLUSION_BOOTSTRAP = (
    "CI gate: BOOTSTRAP — blocking disabled, push=DEAD, main-tree=UNVERIFIED"
)
CONCLUSION_BOOTSTRAP_NOTE = "本 PR 未被阻断是因为 bootstrap，不是因为它通过了"
# The accounting line: a green report step must still say out loud that nothing
# was verified. It is printed by `--mode report`, never by `--mode verdict`.
CONCLUSION_NOT_VERIFIED = (
    "CI gate: NOT VERIFIED (bootstrap) — 单独记账，不计入通过数，也不按失败算"
)
CONCLUSION_NO_DECISION = "CI carrier: no decision — {path} is missing (report step exits 3)"

CONCLUSION_PULL_REQUEST_INFO = (
    "CI liveness: pull_request={status} (informational, self run excluded)"
)
CONCLUSION_BOOTSTRAP_INVALID = (
    "CI carrier: bootstrap phase no longer legitimate — main already carries a verified tree"
)

# steady has exactly three hard conditions; these are their lines.
CONCLUSION_STEADY_CONDITION_MAIN_TREE = "CI gate: 条件 1/3 main tree — {status}：{detail}"
CONCLUSION_STEADY_CONDITION_PULL_REQUEST = "CI gate: 条件 2/3 pull_request — {status}：{detail}"
CONCLUSION_STEADY_CONDITION_PUSH = "CI gate: 条件 3/3 push — {status}：{detail}"
CONCLUSION_STEADY_OK = (
    "CI gate: OK — steady: 三条硬性条件都成立（main tree == 已验证 PR head tree；"
    "最近合入的 PR 有 pull_request OK 记录；main tip 的合并 push run 成功）"
)
CONCLUSION_STEADY_FAIL = "CI gate: FAIL — steady: {reasons}"
CONCLUSION_STEADY_PENDING = (
    "CI gate: PENDING — steady: 判定硬性条件所依赖的 run 仍在执行，等它结束再判定"
)
# The anchors behind condition ② are printed on every PR run, one line each, so
# a stale/missing anchor cannot hide behind an otherwise green condition line.
CONCLUSION_ANCHOR_MAIN_TIP = "CI gate: 锚点 (i) main tip — {status}：{detail}"
CONCLUSION_ANCHOR_PUSH_RUN = "CI gate: 锚点 (ii) 合并 push run — {status}：{detail}"
CONCLUSION_ANCHOR_MAIN_TREE = "CI gate: 锚点 (iii) main tree — {status}：{detail}"
CONCLUSION_ANCHOR_STALE = (
    "CI gate: 锚点陈旧 — main tip {main_sha} 落后于 origin/main {latest_sha}（合并可能绕过 PR）"
)
# `origin/main` is a remote-tracking ref: a checkout can leave it sitting at the
# clone's baseline, which would make "落后 origin/main → exit 3" unable to fire.
# So the check fetches main first and shows both sides, including "相同". The
# fetch lands in a scratch ref (`ANCHOR_REF`), never in the developer's
# `origin/main`: a hand-run gate must not silently rewrite someone's refs.
CONCLUSION_ANCHOR_FETCH_MOVED = (
    "CI gate: 锚点陈旧检查 — fetch 前 origin/main {pre}，"
    "fetch 后 {anchor_ref} {post}（已前进）"
)
CONCLUSION_ANCHOR_FETCH_SAME = (
    "CI gate: 锚点陈旧检查 — fetch 前 origin/main {pre}，"
    "fetch 后 {anchor_ref} {post}（相同）"
)
CONCLUSION_ANCHOR_FETCH_NEW = (
    "CI gate: 锚点陈旧检查 — fetch 前 origin/main 不存在 → fetch，"
    "fetch 后 {anchor_ref} {post}"
)
# Two attempts (forced refspec, then the plain branch fetch) both failed: there
# is no trustworthy remote tip, so steady is not decided at all — exit 3.
CONCLUSION_ANCHOR_FETCH_FAILED = (
    "CI gate: 锚点陈旧检查 — 无法确定远端 main（两次 fetch 均失败）"
)
CONCLUSION_ANCHOR_JUDGED = "CI gate: 锚点陈旧检查 — 判定用 main tip {tip}（来源：{source}）"
CONCLUSION_ANCHOR_FRESH = (
    "CI gate: 锚点陈旧检查 — OK：判定用 main tip {tip} 与远端 HEAD 一致，不陈旧"
)
ANCHOR_OK = "ok"
ANCHOR_MISSING = "missing"
ANCHOR_STALE = "stale"
ANCHOR_UNCERTAIN = "uncertain"
ANCHOR_STATUS_LABELS = {
    ANCHOR_OK: "OK",
    ANCHOR_MISSING: "缺失",
    ANCHOR_STALE: "陈旧",
    ANCHOR_UNCERTAIN: "无法确定",
}
# Scratch ref the remote's main is fetched into. It is deliberately *not*
# `origin/main`: rewriting the remote-tracking ref of whoever runs this gate by
# hand would be a silent side effect. The ref is deleted before steady is
# decided, and `deleted` in the returned status says whether that worked.
ANCHOR_REF = "refs/ace-anchor/main"
CONDITION_OK = "ok"
CONDITION_MISMATCH = "mismatch"
CONDITION_UNKNOWN = "unknown"
CONDITION_FAILED = "failed"
CONDITION_PENDING = "pending"

# The last merged PR into main is the subject of both steady conditions, so the
# lookup has to be explicit: inferring "a PR was merged" from main's tip alone is
# the hole condition 2 exists to close.
MERGED_PRS_ENDPOINT = (
    "repos/{repo}/pulls?state=closed&base="
    + MAIN_BRANCH
    + "&sort=updated&direction=desc&per_page=20"
)


@dataclass(slots=True)
class CarrierDecision:
    """`phase` from `.github/ci-carrier.yml`: bootstrap or steady, nothing else."""

    path: str
    exists: bool = False
    phase: str = ""
    error: str = ""

    @property
    def is_bootstrap(self) -> bool:
        return bool(self.exists and not self.error and self.phase == PHASE_BOOTSTRAP)

    @property
    def is_steady(self) -> bool:
        return bool(self.exists and not self.error and self.phase == PHASE_STEADY)

    def to_payload(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "exists": bool(self.exists),
            "phase": self.phase,
            "bootstrap": self.is_bootstrap,
            "error": self.error,
        }

    def reason(self) -> str:
        if not self.exists:
            return f"carrier decision missing ({self.path})"
        if self.error:
            return f"carrier decision unreadable ({self.error})"
        return f"phase={self.phase or 'empty'}"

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
class ChannelResult:
    """One trigger channel (push, pull_request, ...) judged on its own."""

    event: str
    status: str  # ok | dead | stale | failed | unknown
    count_7d: int | None = None
    latest_run_id: int | None = None
    latest_run_at: str = ""
    latest_conclusion: str = ""
    latest_action: str = ""
    head_sha: str = ""
    base_sha: str = ""
    detail: str = ""

    def to_payload(self) -> dict[str, Any]:
        return {
            "event": self.event,
            "status": self.status,
            "ok": self.status in (STATUS_OK, STATUS_PENDING),
            "count_7d": self.count_7d,
            "latest_run_id": self.latest_run_id,
            "latest_run_at": self.latest_run_at,
            "latest_conclusion": self.latest_conclusion,
            "latest_action": self.latest_action,
            "head_sha": self.head_sha,
            "base_sha": self.base_sha,
            "detail": self.detail,
        }

    def conclusion_line(self, *, window_days: int) -> str:
        if self.event == CHANNEL_PUSH:
            if self.status == STATUS_OK:
                return (
                    f"CI liveness: push=OK — 最近 {int(window_days)} 天 "
                    f"{int(self.count_7d or 0)} 次 push run on {MAIN_BRANCH}"
                )
            if self.status == STATUS_DEAD:
                return (
                    f"CI liveness: push=DEAD — 最近 {int(window_days)} 天 "
                    f"0 次 push run on {MAIN_BRANCH}"
                )
            if self.status == STATUS_STALE:
                return (
                    f"CI liveness: push=STALE — 最近 push run 为 "
                    f"{self.head_sha[:7] or 'unknown'}，{MAIN_BRANCH} 为 "
                    f"{self.base_sha[:7] or 'unknown'}，main 最新提交未被 CI 验证"
                )
            return "CI liveness: push=UNKNOWN — 无法访问 GitHub API"
        if self.status == STATUS_OK:
            extras = [f"{self.latest_run_at or 'unknown time'}", f"conclusion={self.latest_conclusion or 'unknown'}"]
            if self.latest_action:
                extras.append(f"action={self.latest_action}")
            return (
                f"CI liveness: {self.event}=OK — 最近一次 run {self.latest_run_id} "
                f"({', '.join(extras)})"
            )
        if self.status == STATUS_PENDING:
            return (
                f"CI liveness: {self.event}=PENDING — PR head "
                f"{self.base_sha[:7] or 'unknown'} 的 run {self.latest_run_id} 仍在执行，"
                "等它结束再判定"
            )
        if self.status == STATUS_DEAD:
            return (
                f"CI liveness: {self.event}=DEAD — 最近 {int(window_days)} 天 "
                f"0 次 {self.event} run"
            )
        if self.status == STATUS_STALE:
            return (
                f"CI liveness: {self.event}=STALE — 最近一次 run {self.latest_run_id} 的 "
                f"head {self.head_sha[:7] or 'unknown'} 不是 PR 当前 head "
                f"{self.base_sha[:7] or 'unknown'}"
            )
        if self.status == STATUS_FAILED:
            return (
                f"CI liveness: {self.event}=FAILED — 最近一次 run {self.latest_run_id} "
                f"({self.latest_run_at or 'unknown time'}, "
                f"conclusion={self.latest_conclusion or 'unknown'})"
            )
        if self.status == STATUS_NONE:
            return (
                f"CI liveness: {self.event}=NONE — 剔除本次 run 与同 head 仍在执行的 run 后 "
                "没有可用 run"
            )
        return f"CI liveness: {self.event}=UNKNOWN — 无法访问 GitHub API"

    def informational_label(self) -> str:
        """OK / FAILED / NONE: the only three labels the informational line allows.

        Anything that is not a completed success or a completed failure —
        excluded, pending, stale, unreachable — is NONE, never a soft OK.
        """

        if self.status == STATUS_OK:
            return "OK"
        if self.status == STATUS_FAILED:
            return "FAILED"
        return "NONE"


@dataclass(slots=True)
class LivenessResult:
    ok: bool
    status: str  # ok | dead | stale | failed | unknown | unverifiable | bootstrap
    channels: list[ChannelResult] = field(default_factory=list)
    detail: str = ""
    repo: str = ""
    window_days: int = DEFAULT_WINDOW_DAYS
    provider: str = "gh"
    carrier: str = CARRIER_GITHUB
    carrier_decision: CarrierDecision | None = None
    phase: str = ""
    bootstrap: bool = False
    bootstrap_invalid: bool = False
    bootstrap_evidence: str = ""
    # steady bookkeeping: three hard conditions, each recorded by name so a
    # reader can see which one failed.
    steady: bool = False
    main_tree_status: str = ""
    main_tree_detail: str = ""
    pull_request_status: str = ""
    # condition 2 speaks about the *merged* PR's own record, never about this
    # branch's newest run: a gate must not answer about itself.
    pull_request_condition_status: str = ""
    pull_request_condition_detail: str = ""
    # condition 3 speaks about the push run that carries main's current tip —
    # the merge itself — not about "some run in the last N days".
    push_condition_status: str = ""
    push_condition_detail: str = ""
    # Anchor visibility for condition ②, printed on every steady (PR) run:
    # (i) main tip, (ii) the push run that carries that tip, (iii) its tree.
    # Missing any one of them is a hard failure that names the letter.
    anchor_status: str = ""
    anchor_missing: list[str] = field(default_factory=list)
    anchor_main_sha: str = ""
    anchor_main_tree: str = ""
    anchor_push_run_id: str = ""
    anchor_push_run_conclusion: str = ""
    anchor_observed_sha: str = ""
    anchor_latest_sha: str = ""
    anchor_stale: bool = False
    anchor_local_ref: bool = False
    # Evidence for the staleness check: origin/main as this run *found* it, and
    # as it stood after an explicit `git fetch`. Comparing the two is the only
    # way the check can actually fire while still answering "is this PR stale
    # relative to the current main?".
    anchor_pre_fetch_sha: str = ""
    anchor_post_fetch_sha: str = ""
    anchor_fetch_ok: bool = False
    # Neither fetch attempt worked: no trustworthy remote tip, so steady is not
    # decided (exit 3) instead of judged on a guess.
    anchor_fetch_failed: bool = False
    anchor_ref_deleted: bool = False

    def channel(self, event: str) -> ChannelResult | None:
        for item in self.channels:
            if item.event == event:
                return item
        return None

    @property
    def push(self) -> ChannelResult | None:
        return self.channel(CHANNEL_PUSH)

    @property
    def pull_request(self) -> ChannelResult | None:
        return self.channel(CHANNEL_PULL_REQUEST)

    def conclusion_lines(self) -> list[str]:
        if self.status == STATUS_UNVERIFIABLE:
            return [CONCLUSION_UNVERIFIABLE.format(reason=self.detail or "所选载体没有可观测的远端 CI")]
        if self.status == STATUS_UNKNOWN and not self.channels:
            return [CONCLUSION_UNKNOWN]
        if self.steady:
            # steady: the three hard-condition lines are the whole verdict, so the
            # per-channel liveness lines (whose 7-day window is not the criterion)
            # are replaced by the conditions themselves.
            return self.steady_conclusion_lines()
        lines = [item.conclusion_line(window_days=self.window_days) for item in self.channels]
        if self.status == STATUS_UNKNOWN:
            # The owner-facing fixed line, kept alongside the per-channel detail:
            # "unknown" is one whole-layer verdict, never a per-trigger nuance.
            lines.append(CONCLUSION_UNKNOWN)
        if self.bootstrap_invalid:
            # The switch outlived its reason: main already carries a verified
            # tree, so `phase: bootstrap` is now a false statement.
            return [CONCLUSION_BOOTSTRAP_INVALID]
        if self.bootstrap:
            # Fixed text, so nobody can reword "not blocked" into "passed". The
            # pull_request line is printed *and* sticky: "informational" is part
            # of the line, so a reader can see at a glance what did not judge.
            return [
                self.pull_request_informational_line(),
                CONCLUSION_BOOTSTRAP,
                CONCLUSION_BOOTSTRAP_NOTE,
            ]
        return lines

    def pull_request_informational_line(self) -> str:
        """The bootstrap-only pull_request line; never feeds the exit code."""

        channel = self.pull_request
        label = channel.informational_label() if channel is not None else "NONE"
        return CONCLUSION_PULL_REQUEST_INFO.format(status=label)

    def steady_conclusion_lines(self) -> list[str]:
        """steady: three hard conditions, printed as three numbered lines.

        The branch's own pull_request channel line is deliberately *not* printed
        here. Its newest run is this gate itself, so it would either say "still
        running" about the run asking the question or blame the branch for a red
        that the conditions below already account for.
        """

        lines = [
            CONCLUSION_STEADY_CONDITION_MAIN_TREE.format(
                status=self.main_tree_status.upper() or "UNKNOWN",
                detail=self.main_tree_detail
                or "main tree 未与最近合入 PR 的 head tree 比对",
            ),
            CONCLUSION_STEADY_CONDITION_PULL_REQUEST.format(
                status=self.pull_request_condition_status.upper() or "UNKNOWN",
                detail=self.pull_request_condition_detail
                or "最近合入的 PR 没有 OK 记录",
            ),
            CONCLUSION_STEADY_CONDITION_PUSH.format(
                status=self.push_condition_status.upper() or "UNKNOWN",
                detail=self.push_condition_detail
                or "main tip 的合并 push run 未确认成功",
            ),
        ]
        lines.extend(self.anchor_conclusion_lines())
        statuses = (
            self.main_tree_status,
            self.pull_request_condition_status,
            self.push_condition_status,
        )
        if CONDITION_PENDING in statuses:
            lines.append(CONCLUSION_STEADY_PENDING)
            return lines
        if self.ok:
            lines.append(CONCLUSION_STEADY_OK)
        else:
            lines.append(CONCLUSION_STEADY_FAIL.format(reasons=self.detail or "see the lines above"))
        return lines

    def anchor_conclusion_lines(self) -> list[str]:
        """The three anchor lines for condition ②, plus the staleness check.

        Printed on every steady run, next to the condition lines, so a reader
        cannot mistake "three greens" for "the anchors behind them are visible".
        Each missing anchor is named by its letter in the line itself.
        """

        main_sha = self.anchor_main_sha
        short = main_sha[:7] if main_sha else "?"
        lines: list[str] = []
        if main_sha:
            lines.append(
                CONCLUSION_ANCHOR_MAIN_TIP.format(
                    status=ANCHOR_STATUS_LABELS[ANCHOR_OK],
                    detail=f"{main_sha}（短 {short}）",
                )
            )
        else:
            lines.append(
                CONCLUSION_ANCHOR_MAIN_TIP.format(
                    status=ANCHOR_STATUS_LABELS[ANCHOR_MISSING],
                    detail="读不到 main tip",
                )
            )
        if self.anchor_push_run_id:
            conclusion = self.anchor_push_run_conclusion or "unknown"
            lines.append(
                CONCLUSION_ANCHOR_PUSH_RUN.format(
                    status=ANCHOR_STATUS_LABELS[ANCHOR_OK],
                    detail=f"run {self.anchor_push_run_id} conclusion={conclusion}",
                )
            )
        else:
            lines.append(
                CONCLUSION_ANCHOR_PUSH_RUN.format(
                    status=ANCHOR_STATUS_LABELS[ANCHOR_MISSING],
                    detail=f"main tip {short} 没有 push run",
                )
            )
        if self.anchor_main_tree:
            lines.append(
                CONCLUSION_ANCHOR_MAIN_TREE.format(
                    status=ANCHOR_STATUS_LABELS[ANCHOR_OK],
                    detail=self.anchor_main_tree,
                )
            )
        else:
            lines.append(
                CONCLUSION_ANCHOR_MAIN_TREE.format(
                    status=ANCHOR_STATUS_LABELS[ANCHOR_MISSING],
                    detail=f"无法从 main tip {short} 推出 tree",
                )
            )
        pre = self.anchor_pre_fetch_sha
        post = self.anchor_post_fetch_sha
        pre_short = pre[:7] if pre else "不存在"
        post_short = post[:7] if post else "不存在"
        if self.anchor_fetch_failed:
            # No side to compare and no tip to judge on: say the remote main
            # could not be determined and stop the staleness check here, rather
            # than printing a verdict built on a guessed tip.
            lines.append(CONCLUSION_ANCHOR_FETCH_FAILED)
            return lines
        if pre and post:
            template = (
                CONCLUSION_ANCHOR_FETCH_SAME if pre == post else CONCLUSION_ANCHOR_FETCH_MOVED
            )
            lines.append(template.format(pre=pre_short, post=post_short, anchor_ref=ANCHOR_REF))
        elif post:
            lines.append(CONCLUSION_ANCHOR_FETCH_NEW.format(post=post_short, anchor_ref=ANCHOR_REF))
        else:
            lines.append(CONCLUSION_ANCHOR_FETCH_FAILED)
        judged = self.anchor_observed_sha
        judged_short = judged[:7] if judged else "不存在"
        source = f"fetch 后 {ANCHOR_REF}" if post else "远端 HEAD（无本地 ref）"
        lines.append(CONCLUSION_ANCHOR_JUDGED.format(tip=judged_short, source=source))
        if self.anchor_stale:
            # Name the side that lagged: the tip this run started from vs the
            # remote's HEAD (the ref after the fetch, or the API's answer).
            moved = bool(pre and post and pre != post)
            lines.append(
                CONCLUSION_ANCHOR_STALE.format(
                    main_sha=(pre if moved else judged) or "?",
                    latest_sha=self.anchor_latest_sha or post or "?",
                )
            )
        else:
            lines.append(CONCLUSION_ANCHOR_FRESH.format(tip=judged_short))
        return lines

    def conclusion_line(self) -> str:
        return "\n".join(self.conclusion_lines())

    def to_payload(self) -> dict[str, Any]:
        push = self.push
        return {
            "layer": "liveness",
            "ok": bool(self.ok),
            "status": self.status,
            "push_runs_7d": push.count_7d if push is not None else None,
            "window_days": int(self.window_days),
            "repo": self.repo,
            "provider": self.provider,
            "carrier": self.carrier,
            "phase": self.phase,
            "bootstrap": bool(self.bootstrap),
            "bootstrap_invalid": bool(self.bootstrap_invalid),
            "bootstrap_evidence": self.bootstrap_evidence,
            "steady": bool(self.steady),
            "main_tree_status": self.main_tree_status,
            "main_tree_detail": self.main_tree_detail,
            "pull_request_status": self.pull_request_status,
            "pull_request_condition_status": self.pull_request_condition_status,
            "pull_request_condition_detail": self.pull_request_condition_detail,
            "push_condition_status": self.push_condition_status,
            "push_condition_detail": self.push_condition_detail,
            "anchor_status": self.anchor_status,
            "anchor_missing": list(self.anchor_missing),
            "anchor_main_sha": self.anchor_main_sha,
            "anchor_main_tree": self.anchor_main_tree,
            "anchor_push_run_id": self.anchor_push_run_id,
            "anchor_push_run_conclusion": self.anchor_push_run_conclusion,
            "anchor_observed_sha": self.anchor_observed_sha,
            "anchor_latest_sha": self.anchor_latest_sha,
            "anchor_stale": bool(self.anchor_stale),
            "anchor_local_ref": bool(self.anchor_local_ref),
            "anchor_pre_fetch_sha": self.anchor_pre_fetch_sha,
            "anchor_post_fetch_sha": self.anchor_post_fetch_sha,
            "anchor_fetch_ok": bool(self.anchor_fetch_ok),
            "anchor_fetch_failed": bool(self.anchor_fetch_failed),
            "anchor_ref_deleted": bool(self.anchor_ref_deleted),
            "carrier_decision": self.carrier_decision.to_payload() if self.carrier_decision else None,
            "channels": [item.to_payload() for item in self.channels],
            "base_sha": push.base_sha if push is not None else "",
            "run_sha": push.head_sha if push is not None else "",
            "detail": self.detail,
            "conclusion": self.conclusion_line(),
        }


@dataclass(slots=True)
class Report:
    static: StaticResult
    liveness: LivenessResult | None
    # "ok" | "static_failed" | "dead" | "stale" | "failed" | "unknown" |
    # "unverifiable" | "bootstrap" | "bootstrap_invalid"
    verdict: str

    @property
    def exit_code(self) -> int:
        if self.verdict == "ok":
            return 0
        if self.verdict == "static_failed":
            return STATIC_EXIT
        if self.verdict == STATUS_UNVERIFIABLE:
            return UNVERIFIABLE_EXIT
        if self.verdict == STATUS_BOOTSTRAP:
            return BOOTSTRAP_EXIT
        if self.verdict == STATUS_BOOTSTRAP_INVALID:
            return LIVENESS_EXIT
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


def fetch_runs(
    *, repo: str, event: str, branch: str | None = None, per_page: int = PER_PAGE
) -> tuple[bool, dict[str, Any] | None, str]:
    """Read runs for one event. Returns (ok, payload, detail)."""

    endpoint = f"repos/{repo}/actions/runs?event={event}&per_page={per_page}"
    if branch:
        endpoint += f"&branch={branch}"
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


def recent_runs(
    *,
    payload: dict[str, Any],
    event: str,
    window_days: int,
    branch: str | None = None,
    now: datetime | None = None,
) -> list[dict[str, Any]]:
    """Runs that count: the requested event, the requested branch, inside the window."""

    reference = now if isinstance(now, datetime) else datetime.now(timezone.utc)
    cutoff = reference - timedelta(days=int(window_days))
    runs_raw = payload.get("workflow_runs")
    runs = runs_raw if isinstance(runs_raw, list) else []
    kept: list[dict[str, Any]] = []
    for run in runs:
        if not isinstance(run, dict):
            continue
        # The API query already filters these; re-check per run so a loosened
        # query can never inflate a count with other events or branches.
        if str(run.get("event") or "") != event:
            continue
        if branch is not None and str(run.get("head_branch") or "") != branch:
            continue
        created = _parse_created_at(run.get("created_at"))
        if created is None or created < cutoff:
            continue
        kept.append(run)
    return kept


def _pr_head_sha(run: dict[str, Any]) -> str:
    """Head SHA the PR pointed at when the run was created (API `pull_requests`)."""

    pulls = run.get("pull_requests")
    if not isinstance(pulls, list) or not pulls:
        return ""
    first = pulls[0]
    if not isinstance(first, dict):
        return ""
    head = first.get("head")
    if not isinstance(head, dict):
        return ""
    return str(head.get("sha") or "").strip()


def _push_channel(
    *,
    carrier: LivenessProvider,
    repo: str,
    window_days: int,
    now: datetime | None,
    expected_sha: str | None,
    check_sha: bool,
) -> ChannelResult:
    ok, payload, detail = carrier.fetch_runs(repo=repo, event=CHANNEL_PUSH, branch=MAIN_BRANCH)
    if not ok or payload is None:
        return ChannelResult(event=CHANNEL_PUSH, status=STATUS_UNKNOWN, detail=detail)
    runs = recent_runs(payload=payload, event=CHANNEL_PUSH, window_days=window_days, branch=MAIN_BRANCH, now=now)
    total = _total_count(payload)
    if not runs:
        return ChannelResult(
            event=CHANNEL_PUSH,
            status=STATUS_DEAD,
            count_7d=0,
            detail=(
                f"0 push runs on {MAIN_BRANCH} in the last {int(window_days)}d "
                f"(api total_count={total if total is not None else 'unknown'})"
            ),
        )
    newest = _newest_run(runs) or {}
    run_sha = str(newest.get("head_sha") or "").strip()
    run_created = str(newest.get("created_at") or "").strip()
    base_sha = (expected_sha or "").strip()
    count = len(runs)
    if not check_sha:
        return ChannelResult(
            event=CHANNEL_PUSH,
            status=STATUS_OK,
            count_7d=count,
            latest_run_id=newest.get("id") if isinstance(newest.get("id"), int) else None,
            latest_run_at=run_created,
            latest_conclusion=str(newest.get("conclusion") or ""),
            head_sha=run_sha,
            base_sha=base_sha,
            detail=f"{count} push runs on {MAIN_BRANCH} in the last {int(window_days)}d (sha check off)",
        )
    sha_detail = ""
    if not base_sha:
        base_sha, sha_detail = carrier.resolve_base_sha(repo=repo)
    if not base_sha:
        return ChannelResult(
            event=CHANNEL_PUSH,
            status=STATUS_UNKNOWN,
            count_7d=count,
            latest_run_at=run_created,
            head_sha=run_sha,
            detail=(
                f"{count} push runs in the last {int(window_days)}d but the current "
                f"{MAIN_BRANCH} sha is unknown: {sha_detail or 'unresolved'}"
            ),
        )
    if not run_sha:
        return ChannelResult(
            event=CHANNEL_PUSH,
            status=STATUS_UNKNOWN,
            count_7d=count,
            latest_run_at=run_created,
            base_sha=base_sha,
            detail=f"newest push run has no head_sha; {MAIN_BRANCH} is {base_sha[:7]}",
        )
    matching = [item for item in runs if str(item.get("head_sha") or "").strip() == base_sha]
    if matching:
        # A run of main's current tip anywhere in the window is the proof; an
        # older run inside the window must not make a verified tip look stale.
        verified = _newest_run(matching) or {}
        return ChannelResult(
            event=CHANNEL_PUSH,
            status=STATUS_OK,
            count_7d=count,
            latest_run_id=verified.get("id") if isinstance(verified.get("id"), int) else None,
            latest_run_at=str(verified.get("created_at") or ""),
            latest_conclusion=str(verified.get("conclusion") or ""),
            head_sha=base_sha,
            base_sha=base_sha,
            detail=(
                f"{count} push runs on {MAIN_BRANCH} in the last {int(window_days)}d; "
                f"one of them is {base_sha[:7]}"
            ),
        )
    if run_sha != base_sha:
        return ChannelResult(
            event=CHANNEL_PUSH,
            status=STATUS_STALE,
            count_7d=count,
            latest_run_at=run_created,
            head_sha=run_sha,
            base_sha=base_sha,
            detail=(
                f"newest push run {run_sha[:7]} ({run_created or 'unknown time'}) is not "
                f"{MAIN_BRANCH} {base_sha[:7]}: main has moved past the last verified commit"
            ),
        )
    return ChannelResult(
        event=CHANNEL_PUSH,
        status=STATUS_OK,
        count_7d=count,
        latest_run_id=newest.get("id") if isinstance(newest.get("id"), int) else None,
        latest_run_at=run_created,
        latest_conclusion=str(newest.get("conclusion") or ""),
        head_sha=run_sha,
        base_sha=base_sha,
        detail=f"{count} push runs on {MAIN_BRANCH} in the last {int(window_days)}d, newest {run_sha[:7]}",
    )


# Run statuses GitHub reports before a run has a verdict. A run in one of these
# states cannot testify about itself.
IN_FLIGHT_STATUSES = ("queued", "in_progress", "waiting", "requested", "pending")


def _github_run_id() -> str:
    """The run id of the job calling us, when CI gives us one."""

    return str(os.environ.get("GITHUB_RUN_ID") or "").strip()


def _current_head_sha(runs: list[dict[str, Any]]) -> str:
    """The PR head this check is running for: CI's hint first, then the runs."""

    hinted = str(os.environ.get("GITHUB_HEAD_SHA") or "").strip()
    if hinted:
        return hinted
    if not runs:
        return ""
    return _pr_head_sha(_newest_run(runs) or {})


def _run_key(run: dict[str, Any]) -> str:
    return str(run.get("id") or "").strip()


def self_excluded_runs(
    runs: list[dict[str, Any]], *, current_head: str, github_run_id: str
) -> list[dict[str, Any]]:
    """Runs that may not testify about this gate.

    Exclusion is precise, not "stop looking at the channel": the self-reference
    is identifiable (its run id, its head), so it is named and skipped instead
    of blinding the whole channel.

    - the run executing this check (`$GITHUB_RUN_ID`) is never evidence about
      itself, whatever its status;
    - a run for the current head that has not completed yet has no verdict to
      offer, and reading its emptiness as failure makes the gate fail on the
      very run that asks the question.
    """

    excluded: list[dict[str, Any]] = []
    for item in runs:
        run_id = _run_key(item)
        head = str(item.get("head_sha") or "").strip()
        is_this_run = bool(github_run_id) and run_id == github_run_id
        is_executing_sibling = (
            bool(current_head) and head == current_head and _still_executing(item)
        )
        if is_this_run or is_executing_sibling:
            excluded.append(item)
    return excluded


def _still_executing(run: dict[str, Any]) -> bool:
    """No verdict yet: in-flight status, or no status and no conclusion."""

    status = str(run.get("status") or "").strip()
    if status in IN_FLIGHT_STATUSES:
        return True
    return not status and not str(run.get("conclusion") or "").strip()


def _pending_runs_for_current_head(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Runs that are still executing for the newest PR head we can see."""

    if not runs:
        return []
    newest = _newest_run(runs) or {}
    pr_head = _pr_head_sha(newest)
    if not pr_head:
        return []
    return [
        item
        for item in runs
        if not str(item.get("conclusion") or "").strip()
        and str(item.get("head_sha") or "").strip() == pr_head
    ]


def _pending_result(pending: list[dict[str, Any]], *, runs: list[dict[str, Any]]) -> ChannelResult:
    newest = _newest_run(pending) or {}
    run_id = newest.get("id") if isinstance(newest.get("id"), int) else None
    head_sha = str(newest.get("head_sha") or "").strip()
    return ChannelResult(
        event=CHANNEL_PULL_REQUEST,
        status=STATUS_PENDING,
        count_7d=len(runs),
        latest_run_id=run_id,
        latest_run_at=str(newest.get("created_at") or "").strip(),
        head_sha=head_sha,
        base_sha=head_sha,
        detail=f"run {run_id} for {head_sha[:7]} is still executing",
    )


def _pr_base_ref(run: dict[str, Any]) -> str:
    """The base branch the run's PR targeted, when the run object carries it."""

    pulls = run.get("pull_requests")
    if not isinstance(pulls, list) or not pulls:
        return ""
    first = pulls[0]
    if not isinstance(first, dict):
        return ""
    base = first.get("base")
    if not isinstance(base, dict):
        return ""
    return str(base.get("ref") or "").strip()


def _closed_unmerged_pr_heads(*, repo: str) -> tuple[set[str], str]:
    """Head SHAs of PRs closed without merging — the counter-evidence set."""

    code, stdout, stderr = _exec(["gh", "api", MERGED_PRS_ENDPOINT.format(repo=repo)])
    if code != 0:
        return set(), (stderr.strip() or f"gh api exited {code}")
    try:
        rows = json.loads(stdout or "[]")
    except json.JSONDecodeError:
        return set(), "cannot parse the closed pull request list"
    if not isinstance(rows, list):
        return set(), "cannot parse the closed pull request list"
    heads: set[str] = set()
    for row in rows:
        if not isinstance(row, dict):
            continue
        if str(row.get("state") or "").strip() != "closed":
            continue
        if row.get("merged_at") is not None or row.get("merged") is True:
            continue
        head = row.get("head")
        sha = ""
        if isinstance(head, dict):
            sha = str(head.get("sha") or "").strip()
        elif isinstance(head, str):
            sha = head.strip()
        if sha:
            heads.add(sha)
    return heads, ""


def _pull_request_runs_for_main(
    *, repo: str, runs: list[dict[str, Any]]
) -> list[dict[str, Any]]:
    """Runs that may speak about a PR aimed at main and that actually landed.

    Two filters, both about the subject rather than the channel:

    - a run whose PR targeted another base branch says nothing about main;
    - a red run from a PR closed *without* merging is counter-evidence about
      nothing (the merge never happened), yet it used to become "the newest
      pull_request run" and turn the whole channel FAILED while condition ② —
      anchored on the last merged PR — read OK. Only failed runs from such PRs
      are dropped; every green record and every in-flight run stays visible.
    """

    closed_unmerged, detail = _closed_unmerged_pr_heads(repo=repo)
    kept: list[dict[str, Any]] = []
    for run in runs:
        base = _pr_base_ref(run)
        if base and base != MAIN_BRANCH:
            continue
        head = str(run.get("head_sha") or "").strip()
        conclusion = str(run.get("conclusion") or "").strip()
        # Only a *finished and failed* run is counter-evidence about nothing.
        # An in-flight run (no conclusion yet) must stay visible so the channel
        # can still report it as pending — the same promise the docstring makes.
        if (
            head
            and head in closed_unmerged
            and conclusion
            and conclusion != "success"
        ):
            continue
        kept.append(run)
    if detail:
        # Conservative direction: when the counter-evidence set could not be
        # read, nothing is filtered, but the degradation must not be silent.
        degraded = f"closed-unmerged PR filter degraded: {detail}"
        for run in kept:
            marker = str(run.get("_filter_note") or "")
            run["_filter_note"] = f"{marker}; {degraded}" if marker else degraded
    return kept


def _pull_request_channel(
    *,
    carrier: LivenessProvider,
    repo: str,
    window_days: int,
    now: datetime | None,
    informational: bool = False,
) -> ChannelResult:
    """Judge the pull_request channel — minus the runs that would judge themselves.

    `informational=True` is the bootstrap reading: the same exclusion and the
    same judgement, but "no usable run" becomes NONE instead of DEAD, because
    during bootstrap this line is printed and never decides the exit code.
    """

    ok, payload, detail = carrier.fetch_runs(repo=repo, event=CHANNEL_PULL_REQUEST)
    if not ok or payload is None:
        return ChannelResult(event=CHANNEL_PULL_REQUEST, status=STATUS_UNKNOWN, detail=detail)
    runs = recent_runs(payload=payload, event=CHANNEL_PULL_REQUEST, window_days=window_days, now=now)
    # Subject filter before the self-reference filter: a run for a PR that
    # targeted another branch, or that came from a PR closed without merging, is
    # not evidence about main either way. Without this a red run on an abandoned
    # PR became "the newest pull_request run" and read as FAILED while condition
    # ② (anchored on the last merged PR) read OK.
    runs = _pull_request_runs_for_main(repo=repo, runs=runs)
    # The counter-evidence lookup can fail; when it does nothing is filtered
    # (the conservative direction), but the degradation must stay visible in the
    # diagnostic instead of silently reading as "no closed-unmerged PRs".
    filter_notes = sorted(
        {str(item.get("_filter_note") or "").strip() for item in runs} - {""}
    )
    filter_note = "；".join(filter_notes)

    def _annotated(result: ChannelResult) -> ChannelResult:
        if filter_note:
            result.detail = (
                f"{result.detail}；{filter_note}" if result.detail else filter_note
            )
        return result

    # One exclusion rule, used by both seasons: bootstrap prints the result,
    # steady judges with it. Never two copies of "which run is me".
    current_head = _current_head_sha(runs)
    excluded_ids = {
        _run_key(item)
        for item in self_excluded_runs(
            runs, current_head=current_head, github_run_id=_github_run_id()
        )
    }
    visible = [item for item in runs if _run_key(item) not in excluded_ids]
    # PENDING is still read from every run, not from `visible`: an in-progress
    # run for the current head is exactly what steady must wait for.
    pending = _pending_runs_for_current_head(runs)
    if not visible:
        if informational:
            return _annotated(
                ChannelResult(
                    event=CHANNEL_PULL_REQUEST,
                    status=STATUS_NONE,
                    count_7d=0,
                    detail=(
                        f"{len(excluded_ids)} pull_request run(s) excluded as self-reference; "
                        "no usable run left"
                    ),
                )
            )
        if pending:
            return _annotated(_pending_result(pending, runs=runs))
        detail = (
            f"{len(runs)} pull_request run(s) in the last {int(window_days)}d, none usable"
            if runs
            else f"0 pull_request runs in the last {int(window_days)}d"
        )
        return _annotated(
            ChannelResult(
                event=CHANNEL_PULL_REQUEST,
                status=STATUS_DEAD,
                count_7d=0 if not runs else len(runs),
                detail=detail,
            )
        )
    completed = [item for item in visible if str(item.get("conclusion") or "").strip()]
    if not completed:
        if pending:
            return _annotated(_pending_result(pending, runs=runs))
        return _annotated(
            ChannelResult(
                event=CHANNEL_PULL_REQUEST,
                status=STATUS_DEAD if not informational else STATUS_NONE,
                count_7d=len(visible),
                detail=(
                    f"{len(visible)} pull_request run(s) in the last {int(window_days)}d, "
                    "none completed yet"
                ),
            )
        )
    newest = _newest_run(completed) or {}
    run_id = newest.get("id") if isinstance(newest.get("id"), int) else None
    run_at = str(newest.get("created_at") or "").strip()
    conclusion = str(newest.get("conclusion") or "").strip()
    action = str(newest.get("event") or "").strip()
    # `event` on the run object is "pull_request"; the triggering action lives on
    # the run's `name`/`display_title` only for humans, so record what we can.
    for key in ("pull_request",):
        extra = newest.get(key)
        if isinstance(extra, dict):
            action = str(extra.get("action") or action).strip()
    head_sha = str(newest.get("head_sha") or "").strip()
    pr_head = _pr_head_sha(newest)
    base = {
        "event": CHANNEL_PULL_REQUEST,
        "count_7d": len(runs),
        "latest_run_id": run_id,
        "latest_run_at": run_at,
        "latest_conclusion": conclusion,
        "latest_action": action,
        "head_sha": head_sha,
    }
    if pr_head and head_sha and pr_head != head_sha and pending:
        # The PR head moved and a run for the new head is already executing: that
        # is CI being alive, not a stale verdict. Judging it here would fail the
        # gate on the very run that asks the question.
        return _annotated(_pending_result(pending, runs=runs))
    if pr_head and head_sha and pr_head != head_sha:
        return _annotated(
            ChannelResult(
                **base,
                status=STATUS_STALE,
                base_sha=pr_head,
                detail=(
                    f"newest pull_request run {run_id} covered {head_sha[:7]} but the PR head is "
                    f"{pr_head[:7]}: push another commit to re-validate"
                ),
            )
        )
    if conclusion != "success":
        return _annotated(
            ChannelResult(
                **base,
                status=STATUS_FAILED,
                detail=f"newest pull_request run {run_id} concluded {conclusion or 'unknown'}",
            )
        )
    return _annotated(
        ChannelResult(
            **base,
            status=STATUS_OK,
            detail=(
                f"newest completed pull_request run {run_id} "
                f"({run_at or 'unknown time'}) is green"
            ),
        )
    )


# --------------------------------------------------------------------------
# Liveness providers (the carrier)
# --------------------------------------------------------------------------


class LivenessProvider(Protocol):
    """Carrier interface: what remote CI, if any, can be observed.

    Splitting the carrier out keeps the check from being hard-wired to GitHub.
    A local-only gate selects `NullProvider` and gets UNVERIFIABLE (exit 4)
    instead of a crash or a silent pass; a future carrier (GitLab, Buildkite,
    a recorded run log) only has to implement these methods.
    """

    name: str
    carrier: str

    def fetch_runs(
        self, *, repo: str, event: str, branch: str | None = None, per_page: int = PER_PAGE
    ) -> tuple[bool, dict[str, Any] | None, str]: ...

    def resolve_base_sha(self, *, repo: str) -> tuple[str | None, str]: ...


@dataclass(slots=True)
class GhProvider:
    """GitHub Actions through the `gh` CLI."""

    root: Path | None = None
    name: str = "gh"
    carrier: str = CARRIER_GITHUB

    def fetch_runs(
        self, *, repo: str, event: str, branch: str | None = None, per_page: int = PER_PAGE
    ) -> tuple[bool, dict[str, Any] | None, str]:
        return fetch_runs(repo=repo, event=event, branch=branch, per_page=per_page)

    def fetch_push_runs(
        self, *, repo: str, per_page: int = PER_PAGE
    ) -> tuple[bool, dict[str, Any] | None, str]:
        return self.fetch_runs(repo=repo, event=CHANNEL_PUSH, branch=MAIN_BRANCH, per_page=per_page)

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

    def fetch_runs(
        self, *, repo: str, event: str, branch: str | None = None, per_page: int = PER_PAGE
    ) -> tuple[bool, dict[str, Any] | None, str]:
        _ = (repo, event, branch, per_page)
        return False, None, self.reason

    def resolve_base_sha(self, *, repo: str) -> tuple[str | None, str]:
        _ = repo
        return None, self.reason


def select_provider(*, name: str = "gh", root: Path | None = None) -> LivenessProvider:
    if name == "none":
        return NullProvider()
    return GhProvider(root=root)


def _local_tree(*, root: Path | None, rev: str) -> str:
    """Tree SHA of `rev`, from the local object database when it is there."""

    if root is None or not rev:
        return ""
    code, stdout, _stderr = _exec(["git", "-C", str(root), "rev-parse", "--verify", "--quiet", f"{rev}^{{tree}}"])
    return stdout.strip() if code == 0 else ""


def _commit_tree(*, root: Path | None, repo: str, sha: str) -> str:
    tree = _local_tree(root=root, rev=sha)
    if tree:
        return tree
    code, stdout, _stderr = _exec(
        ["gh", "api", f"repos/{repo}/git/commits/{sha}", "--jq", ".tree.sha"]
    )
    if code != 0:
        return ""
    return stdout.strip().splitlines()[0].strip() if stdout.strip() else ""


def _diff_patch_id(*, root: Path | None, base: str, head: str) -> tuple[str, str]:
    """(patch_id, detail) of the changes `head` introduces on top of `base`.

    Three-dot semantics: `git diff base...head` diffs from the merge base, so
    the answer is "what this branch adds" rather than "how the branch differs
    from base's tip". That is exactly the question a squash merge raises — the
    squash puts the same set of changes on main as one new commit, so main's own
    `main^..main` patch and the PR's `merge-base..pr_head` patch carry the same
    id even though the two commits have different trees.

    An empty id always means "no evidence", never "equal": the caller turns that
    into UNKNOWN and the gate stays non-zero.
    """

    if root is None:
        return "", "no worktree to diff in"
    if not base or not head:
        return "", "missing revision for diff"
    code, stdout, stderr = _exec(
        ["git", "-C", str(root), "diff", f"{base}...{head}"], timeout=120.0
    )
    if code != 0:
        return "", (stderr or f"git diff exited {code}").strip()
    if not stdout.strip():
        return "", f"empty diff between {base}...{head}"
    try:
        completed = subprocess.run(
            ["git", "patch-id", "--stable"],
            input=stdout,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
            timeout=120.0,
        )
    except (OSError, subprocess.SubprocessError) as exc:  # pragma: no cover - defensive
        return "", f"{exc.__class__.__name__}: {exc}"
    ids: list[str] = []
    for line in str(completed.stdout or "").splitlines():
        parts = line.split()
        if parts:
            candidate = parts[0].strip()
            if candidate and candidate not in ids:
                ids.append(candidate)
    if int(completed.returncode) != 0 or not ids:
        return "", "git patch-id produced no id"
    if len(ids) != 1:
        # `git patch-id` normally prints one line per commit in the diff. More
        # than one distinct id means the range is not a single change, so there
        # is no "the" patch-id to compare: that is an absence of evidence, not
        # an equality. Picking the first line would silently compare the wrong
        # patch and could turn a real mismatch into OK.
        return "", (
            f"git patch-id produced {len(ids)} distinct ids (not a single patch): "
            + ", ".join(ids)
        )
    return ids[0], ""


def _main_tip_tree(
    *, root: Path | None, carrier: LivenessProvider, repo: str, tip: str = ""
) -> tuple[str, str, str]:
    """(main_sha, main_tree, detail) — the given tip first, then local git, then the carrier."""

    if tip:
        # steady's anchors must all speak about the same commit: the tip the
        # staleness check judged on (the freshly fetched one), never a
        # remote-tracking ref that may still sit at the clone's baseline.
        tree = _local_tree(root=root, rev=tip) or _commit_tree(root=None, repo=repo, sha=tip)
        if tree:
            return tip, tree, ""
        return tip, "", f"cannot read tree of main {tip[:7]}"
    for ref in ("origin/main", "main"):
        sha = ""
        if root is not None:
            code, stdout, _stderr = _exec(["git", "-C", str(root), "rev-parse", "--verify", "--quiet", ref])
            sha = stdout.strip() if code == 0 else ""
        if not sha:
            continue
        tree = _local_tree(root=root, rev=sha) or _commit_tree(root=None, repo=repo, sha=sha)
        if tree:
            return sha, tree, ""
    main_sha, detail = carrier.resolve_base_sha(repo=repo)
    if not main_sha:
        return "", "", detail or "cannot read main sha"
    tree = _commit_tree(root=root, repo=repo, sha=main_sha)
    if not tree:
        return main_sha, "", f"cannot read tree of main {main_sha[:7]}"
    return main_sha, tree, ""


def _bootstrap_legitimacy(
    *, carrier: LivenessProvider, repo: str, root: Path | None
) -> tuple[str, str]:
    """Has main already absorbed a pull_request-verified commit/tree?

    Returns ("legit"|"not-legit"|"unknown", detail). "legit" means `phase:
    bootstrap` has outlived its reason: main's tree equals the tree of some PR
    head, or main's tip is a SHA a PR run actually carried.
    """

    main_sha, main_tree, detail = _main_tip_tree(root=root, carrier=carrier, repo=repo)
    if not main_sha:
        return "unknown", detail or "cannot read main tip"
    ok, payload, fetch_detail = carrier.fetch_runs(repo=repo, event=CHANNEL_PULL_REQUEST)
    if not ok or payload is None:
        return "unknown", fetch_detail or "cannot read pull_request runs"
    raw = payload.get("workflow_runs")
    runs = [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []
    heads: list[str] = []
    for run in runs:
        sha = str(run.get("head_sha") or "").strip()
        if sha and sha not in heads:
            heads.append(sha)
    if not heads:
        return "not-legit", "no pull_request run head recorded yet"
    if main_sha in heads:
        return "legit", f"main tip {main_sha[:7]} is a PR run head"
    if not main_tree:
        return "unknown", f"cannot read tree of main {main_sha[:7]}"
    looked = 0
    for sha in heads:
        tree = _commit_tree(root=root, repo=repo, sha=sha)
        if not tree:
            continue
        looked += 1
        if tree == main_tree:
            return "legit", f"main tree {main_tree[:7]} equals PR head {sha[:7]}"
    if not looked:
        return "unknown", "cannot read the tree of any PR head"
    return "not-legit", f"main tree {main_tree[:7]} differs from {looked} PR head tree(s)"


def _apply_bootstrap(
    result: LivenessResult,
    *,
    carrier: LivenessProvider,
    repo: str,
    root: Path | None,
) -> None:
    """Bootstrap turns blocking off — but only while the code says it is legal."""

    decision = result.carrier_decision
    result.phase = decision.phase if decision is not None else ""
    verdict, evidence = _bootstrap_legitimacy(carrier=carrier, repo=repo, root=root)
    result.bootstrap_evidence = evidence
    if verdict == "unknown":
        # Cannot prove the season is over, and cannot claim it is legitimate
        # either: unverified is the honest answer.
        result.status = STATUS_UNKNOWN
        result.ok = False
        result.bootstrap = False
        result.detail = f"cannot verify bootstrap legitimacy: {evidence}"
        return
    if verdict == "legit":
        result.status = STATUS_BOOTSTRAP_INVALID
        result.ok = False
        result.bootstrap = False
        result.bootstrap_invalid = True
        result.detail = evidence
        return
    push = result.push
    if push is not None and push.status == STATUS_DEAD:
        # The pull_request channel is still evaluated — it just does not vote.
        # Its own run is named and excluded (see `self_excluded_runs`), so the
        # gate can report "what the PR channel looks like right now" without
        # letting the run that asks the question answer it. Bootstrap only ever
        # softens "push never runs"; a live push channel makes `phase: bootstrap`
        # illegitimate above, and a STALE/FAILED push channel stays red.
        informational = _pull_request_channel(
            carrier=carrier,
            repo=repo,
            window_days=result.window_days,
            now=None,
            informational=True,
        )
        result.channels = [
            item for item in result.channels if item.event != CHANNEL_PULL_REQUEST
        ] + [informational]
        result.status = STATUS_BOOTSTRAP
        # Neither a pass nor a failure: its own bucket (exit 5). `ok` stays False
        # so no summary can ever add it to the passed count.
        result.ok = False
        result.bootstrap = True
        result.detail = f"bootstrap (phase={result.phase}): blocking disabled — {evidence}"
        return
    # Anything else on the push channel keeps its own verdict: bootstrap only
    # ever softens "push never runs", never a real red.
    result.detail = f"bootstrap not applicable (push={getattr(result.push, 'status', 'missing')}): {evidence}"


def _last_merged_pr(*, repo: str) -> tuple[int | None, str, str, str]:
    """(number, head_sha, merge_commit, detail) of the most recently merged PR.

    Condition ② is pinned to three facts about *this* PR (see
    `_pull_request_condition`): (a) its number is readable, (b) its head ran
    green on the `pull_request` channel, and (c) its merge commit *is* main's
    tip — so "the most recently merged PR" cannot be satisfied by an older,
    already-verified merge. An empty ``head_sha`` means "cannot read", and the
    caller must treat that as unknown rather than as a pass: the whole point of
    condition ② is that a merge is established from the PR channel, not inferred
    from main's tip.
    """

    code, stdout, stderr = _exec(
        [
            "gh",
            "api",
            MERGED_PRS_ENDPOINT.format(repo=repo),
            "--jq",
            '[.[] | select(.merged_at != null)'
            " | {number: .number, head: .head.sha, merged_at: .merged_at,"
            " merge_commit: .merge_commit_sha}]",
        ]
    )
    if code != 0:
        return None, "", "", (stderr.strip() or "cannot list merged pull requests")
    try:
        rows = json.loads(stdout or "[]")
    except json.JSONDecodeError:
        return None, "", "", "cannot parse the merged pull request list"
    if not isinstance(rows, list):
        return None, "", "", "cannot parse the merged pull request list"
    best: dict[str, Any] | None = None
    for row in rows:
        if not isinstance(row, dict):
            continue
        sha = str(row.get("head") or "").strip()
        merged_at = _parse_created_at(row.get("merged_at"))
        if not sha or merged_at is None:
            continue
        if best is None or merged_at > best["merged_at"]:
            best = {
                "merged_at": merged_at,
                "head": sha,
                "number": row.get("number"),
                "merge_commit": str(row.get("merge_commit") or "").strip(),
            }
    if best is None:
        return None, "", "", "main 还没有合入过任何 PR"
    number = best["number"]
    return (
        number if isinstance(number, int) else None,
        str(best["head"]),
        str(best["merge_commit"]),
        "",
    )


def _pull_request_condition(
    *,
    carrier: LivenessProvider,
    repo: str,
    main_sha: str,
    number: int | None,
    head_sha: str,
    merge_commit: str,
    lookup_detail: str,
) -> tuple[str, str]:
    """Condition ②, pinned to three sub-conditions that are reported by letter.

    (a) the number of the most recently merged PR is readable — the reverse
        lookup from main's tip;
    (b) that PR's head SHA carries a `pull_request` run that concluded success
        (the run id and head SHA are printed, not summarised);
    (c) that PR's merge commit *is* main's tip, which is what makes it "the most
        recent merge" instead of any historical merged PR that happens to be
        green.

    Missing any one of them is a hard failure that names the letter, so a red
    line always says which fact could not be established.
    """

    label = f"#{number} " if isinstance(number, int) else ""
    if not isinstance(number, int) or not head_sha:
        # (a) failed, so (b) has no subject and (c) has nothing to compare.
        return CONDITION_FAILED, (
            f"(a) 无法从 main tip {main_sha[:7] if main_sha else '?'} 反查出对应的已合入 PR："
            f"{lookup_detail or 'no merged pull request'}"
        )
    ok, payload, detail = carrier.fetch_runs(repo=repo, event=CHANNEL_PULL_REQUEST)
    if not ok or payload is None:
        return CONDITION_UNKNOWN, f"(b) cannot read pull_request runs：{detail}"
    raw = payload.get("workflow_runs")
    runs = [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []
    ours = [
        item
        for item in runs
        if str(item.get("event") or "") == CHANNEL_PULL_REQUEST
        and str(item.get("head_sha") or "").strip() == head_sha
    ]
    green = [item for item in ours if str(item.get("conclusion") or "").strip() == "success"]
    facts = [f"(a) 合入 PR {label}".rstrip()]
    failures: list[str] = []
    if green:
        facts.append(f"(b) head {head_sha[:7]} 有 OK run {green[0].get('id')}")
    elif any(_still_executing(item) for item in ours):
        facts.append(f"(b) head {head_sha[:7]} 的 run 仍在执行")
    else:
        failures.append(f"(b) 合入 PR {label}head {head_sha[:7]} 在 pull_request 通道没有 OK 记录")
    if not merge_commit:
        failures.append(f"(c) 合入 PR {label}的 merge commit 读不到，无法证明它就是 main tip")
    elif main_sha and merge_commit != main_sha:
        failures.append(
            f"(c) 合入 PR {label}的 merge commit {merge_commit[:7]} != main tip {main_sha[:7]}"
            "（main 在那之后又前进过）"
        )
    else:
        facts.append(f"(c) merge commit {merge_commit[:7]} == main tip")
    if failures:
        return CONDITION_FAILED, "；".join(facts + failures)
    if any(_still_executing(item) for item in ours) and not green:
        return CONDITION_PENDING, "；".join(facts)
    return CONDITION_OK, "；".join(facts)



def _push_condition(
    *, carrier: LivenessProvider, repo: str, main_sha: str
) -> tuple[str, str, str, str]:
    """Condition ③: the push run that carries main's current tip concluded green.

    Returns (status, detail, run_id, conclusion). The run id/conclusion are the
    anchor that condition ②'s visibility block prints: "the merge push run for
    this tip" must be nameable even when it is red or still running, otherwise a
    missing anchor would look the same as a green one.

    The criterion is deliberately *the merge that produced main*, not "there was
    a push run in the last 24h/7d": a window answers "did anything happen",
    which is a different question from "was this tip produced by a push that
    somebody saw succeed". The windowed count stays in the bootstrap evidence
    line; here the subject is one commit.

    Measured on this fork (2026-12-31): pushing `probe/x` produced 0 push runs
    while pushing `release/x` produced one immediately, so the silence is the
    `push.branches` filter doing its job, not a fork that cannot run pushes at
    all — main's own merge run 52929869240 is proof the channel exists.
    """

    ok, payload, detail = carrier.fetch_runs(repo=repo, event=CHANNEL_PUSH, branch=MAIN_BRANCH)
    if not ok or payload is None:
        return CONDITION_UNKNOWN, detail or "cannot read push runs", "", ""
    if not main_sha:
        return CONDITION_UNKNOWN, "cannot read main tip", "", ""
    raw = payload.get("workflow_runs")
    runs = [item for item in raw if isinstance(item, dict)] if isinstance(raw, list) else []
    ours = [
        item
        for item in runs
        if str(item.get("event") or "") == CHANNEL_PUSH
        and str(item.get("head_branch") or "") == MAIN_BRANCH
        and str(item.get("head_sha") or "").strip() == main_sha
    ]
    green = [item for item in ours if str(item.get("conclusion") or "").strip() == "success"]
    subject = green[0] if green else (ours[0] if ours else None)
    run_id = str(subject.get("id")) if subject is not None else ""
    conclusion = (
        str(subject.get("conclusion") or subject.get("status") or "unknown")
        if subject is not None
        else ""
    )
    if green:
        return (
            CONDITION_OK,
            f"main tip {main_sha[:7]} 的合并 push run {green[0].get('id')} 成功",
            run_id,
            conclusion,
        )
    if any(_still_executing(item) for item in ours):
        return (
            CONDITION_PENDING,
            f"main tip {main_sha[:7]} 的 push run 仍在执行",
            run_id,
            conclusion,
        )
    return (
        CONDITION_FAILED,
        f"main tip {main_sha[:7]} 没有成功的 push run：main tip 的合并对应 push run 未成功",
        run_id,
        conclusion,
    )


@dataclass(slots=True)
class SteadyConditions:
    """The three hard conditions plus the raw anchors condition ② stands on."""

    main_sha: str = ""
    main_tree: str = ""
    main_status: str = CONDITION_UNKNOWN
    main_detail: str = ""
    pull_status: str = CONDITION_UNKNOWN
    pull_detail: str = ""
    push_status: str = CONDITION_UNKNOWN
    push_detail: str = ""
    push_run_id: str = ""
    push_run_conclusion: str = ""


def _read_git_ref(root: Path | None, ref: str) -> str:
    """The sha `ref` points at in this working copy, or "" when unreadable."""

    if root is None:
        return ""
    code, stdout, _stderr = _exec(
        ["git", "-C", str(root), "rev-parse", "--verify", "--quiet", ref]
    )
    return stdout.strip() if code == 0 else ""


def _fetch_anchor_main(*, root: Path | None) -> tuple[str, str, str]:
    """(before, after, status) — the remote's main tip, fetched into a scratch ref.

    `origin/main` is a remote-tracking ref: a checkout can leave it at the
    clone's baseline, and comparing against that baseline could never detect a
    main that moved on. Fetching main first makes the comparison real; the
    caller prints both sides so the refresh is auditable instead of assumed.

    The fetch targets `ANCHOR_REF`, not `refs/remotes/origin/main`, so a
    hand-run gate never rewrites the developer's remote-tracking ref. The
    scratch ref is deleted again before this returns — the sha is all steady
    needs, and the commit object stays in the object database.

    status is "fetched" (a fetch worked), "failed" (both attempts failed: there
    is no trustworthy remote tip) or "no-worktree" (nothing to fetch into, so
    the caller falls back to the carrier's own answer).
    """

    before = _read_git_ref(root, "origin/main")
    if root is None:
        return before, "", "no-worktree"
    status = "failed"
    for refspec in (f"+refs/heads/main:{ANCHOR_REF}", f"refs/heads/main:{ANCHOR_REF}"):
        code, _stdout, _stderr = _exec(
            ["git", "-C", str(root), "fetch", "--quiet", "origin", refspec]
        )
        if code == 0:
            status = "fetched"
            break
    after = _read_git_ref(root, ANCHOR_REF) if status == "fetched" else ""
    # Clean up the scratch ref: leave no trace in the caller's repository.
    _exec(["git", "-C", str(root), "update-ref", "-d", ANCHOR_REF])
    return before, after, status


def _first_parent(*, root: Path | None, sha: str) -> str:
    """The first parent of `sha`, or "" when unreadable (root commit, shallow clone)."""

    if root is None or not sha:
        return ""
    code, stdout, _stderr = _exec(
        ["git", "-C", str(root), "rev-parse", "--verify", "--quiet", f"{sha}^"]
    )
    return stdout.strip() if code == 0 else ""


def _ensure_commit(*, root: Path | None, sha: str) -> bool:
    """Make `sha` available locally, fetching it by name when the clone lacks it."""

    if root is None or not sha:
        return False
    code, _stdout, _stderr = _exec(
        ["git", "-C", str(root), "cat-file", "-e", f"{sha}^{{commit}}"]
    )
    if code == 0:
        return True
    _exec(["git", "-C", str(root), "fetch", "--quiet", "origin", sha], timeout=120.0)
    code, _stdout, _stderr = _exec(
        ["git", "-C", str(root), "cat-file", "-e", f"{sha}^{{commit}}"]
    )
    return code == 0


def _main_tree_condition(
    *, root: Path | None, repo: str, main_sha: str, main_tree: str, pr_head: str, pr_label: str
) -> tuple[str, str]:
    """Condition ① — did main absorb the content the last merged PR carried?

    The literal question is "same tree", and that answer still comes first: an
    equal tree is proof no matter how the PR landed. It is the *only* answer
    that stops working under a squash merge — squash rewrites the PR's commits
    into one new commit on main, so main's tree is the squash's tree and can
    never equal the PR head's tree even when the content is byte-identical.
    Blocking there would make `phase: steady` unreachable for every repository
    that squashes.

    So the fallback compares the change both sides introduce, as a patch:

      * main side: `main^SQUASH..main` — what the merge added to main;
      * PR side: `main^..pr_head` — what the PR added on its own base.

    Both arms go through `git diff` with three-dot (merge-base) semantics, which
    is what makes the two comparable when the PR branched off an older main. The
    two patch ids are printed in full: the equivalence is the evidence, not a
    claim about it.

    No id on either side is UNKNOWN, never OK: missing evidence keeps the gate
    non-zero instead of quietly granting the condition.
    """

    merged_tree = _commit_tree(root=root, repo=repo, sha=pr_head)
    if not merged_tree:
        return (
            CONDITION_UNKNOWN,
            f"cannot read the tree of 合入 PR {pr_label}head {pr_head[:7]}",
        )
    if merged_tree == main_tree:
        return (
            CONDITION_OK,
            f"main tree {main_tree[:7]} == 最近合入 PR {pr_label}head {pr_head[:7]} 的 tree",
        )
    main_base = _first_parent(root=root, sha=main_sha)
    if not main_base:
        return (
            CONDITION_UNKNOWN,
            f"tree 不等（main {main_tree[:7]} != PR head {merged_tree[:7]}）且读不到 main 的父提交，"
            "无法比对 diff",
        )
    for candidate in (main_base, pr_head):
        if not _ensure_commit(root=root, sha=candidate):
            return (
                CONDITION_UNKNOWN,
                f"tree 不等（main {main_tree[:7]} != PR head {merged_tree[:7]}）且对象 "
                f"{candidate[:7]} 不在本地，无法比对 diff",
            )
    main_patch, main_patch_detail = _diff_patch_id(root=root, base=main_base, head=main_sha)
    pr_patch, pr_patch_detail = _diff_patch_id(root=root, base=main_base, head=pr_head)
    if not main_patch or not pr_patch:
        causes = "; ".join(
            item
            for item in (
                f"main: {main_patch_detail}" if main_patch_detail else "",
                f"PR head: {pr_patch_detail}" if pr_patch_detail else "",
            )
            if item
        )
        return (
            CONDITION_UNKNOWN,
            f"tree 不等（main {main_tree[:7]} != PR head {merged_tree[:7]}）且取不到两侧 "
            f"patch-id（{causes}）",
        )
    if main_patch == pr_patch:
        return (
            CONDITION_OK,
            f"tree 不等但 diff 等价（main tree {main_tree[:7]} vs PR head {merged_tree[:7]}；"
            f"patch-id {main_patch} == {pr_patch}）",
        )
    return (
        CONDITION_MISMATCH,
        f"main tree {main_tree[:7]} != 最近合入 PR {pr_label}head {pr_head[:7]} 的 tree "
        f"{merged_tree[:7]}，且 diff 不等价（patch-id {main_patch} != {pr_patch}）",
    )


def _steady_conditions(
    *, carrier: LivenessProvider, repo: str, root: Path | None, main_tip: str = ""
) -> SteadyConditions:
    """The three hard conditions of `phase: steady` as (status, detail) pairs.

    ① main tree == the tree of the most recently merged PR's head;
    ② that same PR carries an OK record on the pull_request channel;
    ③ the push run that carries main's current tip — i.e. the merge itself —
       concluded green.

    All three are anchored on the last *merged* PR or on main's tip, which is
    what keeps steady from answering about itself: an open PR's own in-flight or
    red run never decides the gate. A branch therefore cannot be red just
    because its run has not finished, and cannot turn green while the merge that
    produced main was never verified. Splitting content (①) from channel
    evidence (②) from the merge's own push run (③) also keeps the squash case
    honest: equal trees prove the content landed, ② proves the PR channel saw it
    first, ③ proves the push channel saw the merge that made it main's content.
    """

    main_sha, main_tree, main_detail = _main_tip_tree(
        root=root, carrier=carrier, repo=repo, tip=main_tip
    )
    pr_number, pr_head, pr_merge, pr_lookup_detail = _last_merged_pr(repo=repo)
    pr_label = f"#{pr_number} " if isinstance(pr_number, int) else ""
    if not main_sha:
        main_condition = (CONDITION_UNKNOWN, main_detail or "cannot read main tip")
    elif not pr_head:
        main_condition = (CONDITION_UNKNOWN, pr_lookup_detail)
    else:
        main_condition = _main_tree_condition(
            root=root,
            repo=repo,
            main_sha=main_sha,
            main_tree=main_tree,
            pr_head=pr_head,
            pr_label=pr_label,
        )

    pull_condition = _pull_request_condition(
        carrier=carrier,
        repo=repo,
        main_sha=main_sha,
        number=pr_number,
        head_sha=pr_head,
        merge_commit=pr_merge,
        lookup_detail=pr_lookup_detail,
    )
    push_status, push_detail, push_run_id, push_run_conclusion = _push_condition(
        carrier=carrier, repo=repo, main_sha=main_sha
    )
    return SteadyConditions(
        main_sha=main_sha,
        main_tree=main_tree,
        main_status=main_condition[0],
        main_detail=main_condition[1],
        pull_status=pull_condition[0],
        pull_detail=pull_condition[1],
        push_status=push_status,
        push_detail=push_detail,
        push_run_id=push_run_id,
        push_run_conclusion=push_run_conclusion,
    )


def _apply_steady(
    result: LivenessResult,
    *,
    carrier: LivenessProvider,
    repo: str,
    root: Path | None,
) -> None:
    """steady: exactly three hard conditions decide the exit code, nothing else.

    ① main tree == 已验证 PR head tree（被绿 PR run 验证过的那棵树）；
    ② pull_request 通道在最近一次合入的 PR 上有 OK 记录；
    ③ main tip 的那次合并对应的 push run 成功（"main tip 的合并 push run"，不是
       "最近 24 小时有过 run"）。

    Condition ③ exists because a green gate whose push channel was never seen
    firing proves only that the declaration parses. It is anchored on main's tip,
    so it asks the narrow question "did the merge that produced this tip get a
    green push run" — and it can answer that question in this fork, where push
    runs do fire for `main` and `release/**` (measured: main's merge run
    52929869240, release/x probe run 52935740531, probe/x none).
    """

    decision = result.carrier_decision
    result.phase = decision.phase if decision is not None else PHASE_STEADY
    result.steady = True
    pull = result.pull_request
    result.pull_request_status = pull.status if pull is not None else STATUS_DEAD
    # Fetch main into a scratch ref before anything reads it: the anchors and the
    # staleness comparison must both stand on the remote as it is *now*, not as
    # the checkout left it. The before/after pair is printed for audit, and the
    # scratch ref itself is deleted inside the fetch helper.
    pre_fetch, post_fetch, fetch_status = _fetch_anchor_main(root=root)
    conditions = _steady_conditions(carrier=carrier, repo=repo, root=root, main_tip=post_fetch)
    main_status = conditions.main_status
    main_detail = conditions.main_detail
    pull_status = conditions.pull_status
    pull_detail = conditions.pull_detail
    push_status = conditions.push_status
    push_detail = conditions.push_detail
    result.main_tree_status = main_status
    result.main_tree_detail = main_detail
    result.pull_request_condition_status = pull_status
    result.pull_request_condition_detail = pull_detail
    result.push_condition_status = push_status
    result.push_condition_detail = push_detail

    # Anchor visibility (arch 要求 (A)): condition ② stands on three facts, and
    # they are printed on every PR run so a green condition line cannot be read
    # as "the anchors were checked". A missing anchor names its letter.
    latest, latest_detail = carrier.resolve_base_sha(repo=repo)
    _ = latest_detail
    result.anchor_main_sha = conditions.main_sha
    result.anchor_main_tree = conditions.main_tree
    result.anchor_push_run_id = conditions.push_run_id
    result.anchor_push_run_conclusion = conditions.push_run_conclusion
    result.anchor_pre_fetch_sha = pre_fetch
    result.anchor_post_fetch_sha = post_fetch
    result.anchor_fetch_ok = fetch_status == "fetched"
    result.anchor_fetch_failed = fetch_status == "failed"
    # The tip this run actually judged on: the freshly fetched main when the
    # fetch worked, else whatever the anchors resolved (carrier's answer).
    observed = post_fetch or conditions.main_sha
    result.anchor_observed_sha = observed
    result.anchor_local_ref = bool(post_fetch)
    result.anchor_latest_sha = latest or ""
    # Stale means "the ref this run started from was already behind": either the
    # fetch moved origin/main, or the tip we judged on is not the remote's HEAD.
    moved = bool(pre_fetch and post_fetch and pre_fetch != post_fetch)
    behind_remote = bool(observed and latest and observed != latest)
    result.anchor_stale = moved or behind_remote
    missing: list[str] = []
    if not conditions.main_sha:
        missing.append("(i) main tip")
    if not conditions.push_run_id:
        missing.append("(ii) 合并 push run")
    if not conditions.main_tree:
        missing.append("(iii) main tree")
    result.anchor_missing = missing
    if result.anchor_fetch_failed:
        result.anchor_status = ANCHOR_UNCERTAIN
        result.anchor_stale = False
    elif missing:
        result.anchor_status = ANCHOR_MISSING
    elif result.anchor_stale:
        result.anchor_status = ANCHOR_STALE
    else:
        result.anchor_status = ANCHOR_OK

    statuses = (main_status, pull_status, push_status)
    if CONDITION_PENDING in statuses:
        # The run that would settle a condition is still executing — inside CI
        # that run is often this gate itself, so waiting must never read as red.
        result.status = STATUS_OK
        result.ok = True
        result.detail = f"steady: 等判定依赖的 run 结束再判定 — {pull_detail or push_detail or main_detail}"
        return
    if result.anchor_fetch_failed:
        # Both fetch attempts failed: there is no trustworthy remote tip, so the
        # staleness question cannot be answered at all. Say so and block instead
        # of judging steady on a tip that might already be behind.
        result.status = STATUS_DEAD
        result.ok = False
        result.detail = (
            "锚点陈旧检查：无法确定远端 main（两次 fetch 均失败），不判定 steady"
        )
        return
    failures: list[str] = []
    if main_status != CONDITION_OK:
        failures.append(f"条件 1/3 main tree={main_status.upper()}（{main_detail}）")
    if pull_status != CONDITION_OK:
        failures.append(f"条件 2/3 pull_request={pull_status.upper()}（{pull_detail}）")
    if push_status != CONDITION_OK:
        failures.append(f"条件 3/3 push={push_status.upper()}（{push_detail}）")
    if missing:
        failures.append(
            "条件 2/3 的锚点不可见：缺 " + "、".join(missing) + "（缺一项即不成立）"
        )
    if result.anchor_stale:
        failures.append(
            f"锚点陈旧：main tip {observed} 落后于 origin/main {latest}（合并可能绕过 PR）"
        )
    if failures:
        unknown = CONDITION_UNKNOWN in statuses and not missing and not result.anchor_stale
        result.status = STATUS_UNKNOWN if unknown else STATUS_DEAD
        result.ok = False
        result.detail = "steady 硬性条件未满足： " + "；".join(failures)
        return
    result.status = STATUS_OK
    result.ok = True
    result.detail = (
        f"steady: 条件 1/3 main tree OK（{main_detail}），条件 2/3 pull_request OK（{pull_detail}），"
        f"条件 3/3 push OK（{push_detail}）"
    )


def load_carrier_decision(root: Path | None = None) -> CarrierDecision:
    """Read `.github/ci-carrier.yml`: is the gate in its bootstrap season?

    The file records a season, not a permission slip. It only ever turns
    blocking off, never an unverified main tip green, and it stops being legal
    the moment main carries a verified tree — see `_bootstrap_legitimacy`.
    """

    base = Path(root) if root is not None else Path.cwd()
    return read_carrier_decision(base / CARRIER_DECISION_FILE)


def read_carrier_decision(path: Path) -> CarrierDecision:
    decision = CarrierDecision(path=str(path))
    if not path.is_file():
        return decision
    decision.exists = True
    try:
        payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError) as exc:
        decision.error = f"{exc.__class__.__name__}: {exc}"
        return decision
    if not isinstance(payload, dict):
        decision.error = "ci-carrier.yml is not a mapping"
        return decision
    unknown = sorted(str(key) for key in payload if key not in CARRIER_DECISION_KEYS)
    if unknown:
        # A key nobody reads is a typo, not a decision: accepting it would let
        # `decided-at:` spell itself into an "approved" carrier silently.
        decision.error = "unknown key(s) in ci-carrier.yml: " + ", ".join(unknown)
        return decision
    phase = str(payload.get("phase") or "").strip()
    if phase not in ALLOWED_PHASES:
        # Never silently read "bootstrap" out of a typo, and never fall back to
        # steady either: an unreadable season is a configuration error.
        decision.error = (
            f"phase must be {' or '.join(ALLOWED_PHASES)} in ci-carrier.yml "
            f"(got {phase or 'empty'})"
        )
        return decision
    decision.phase = phase
    return decision


def _overall_status(channels: list[ChannelResult], *, carrier_decision: CarrierDecision | None) -> tuple[str, bool, bool, str]:
    """Fold per-channel statuses into (status, ok, degraded, detail).

    `degraded` is kept for call compatibility and is always False: the only
    non-blocking season is `phase: bootstrap`, decided above this fold.
    """

    by_event = {item.event: item for item in channels}
    push = by_event.get(CHANNEL_PUSH)
    pull = by_event.get(CHANNEL_PULL_REQUEST)
    if any(item.status == STATUS_UNKNOWN for item in channels):
        unknown = [item for item in channels if item.status == STATUS_UNKNOWN]
        # Carry the carrier's own words: "401 Bad credentials" is the one detail
        # that tells an operator whether to log in or to look at the network.
        causes = "; ".join(f"{item.event}: {item.detail}" for item in unknown if item.detail)
        detail = f"cannot read GitHub API ({', '.join(item.event for item in unknown)})"
        return STATUS_UNKNOWN, False, False, f"{detail}: {causes}" if causes else detail
    statuses = {item.event: item.status for item in channels}
    if push is not None and push.status == STATUS_DEAD:
        # This fold is the *pre-season* verdict: with no carrier decision (or a
        # bootstrap one) a dead push channel is hard red. steady replaces it —
        # see `_apply_steady`, where the three hard conditions vote (main tree,
        # pull_request OK on the merged PR, and a successful push run for main's
        # tip). Missing/unreadable carrier stays hard red here.
        reason = (
            carrier_decision.reason()
            if carrier_decision is not None
            else f"carrier decision missing ({CARRIER_DECISION_FILE})"
        )
        pull_status = pull.status if pull is not None else "missing"
        return (
            STATUS_DEAD,
            False,
            False,
            f"push channel dead ({reason}), pull_request={pull_status}: hard red",
        )
    if all(item.status in (STATUS_OK, STATUS_PENDING) for item in channels):
        return STATUS_OK, True, False, "all channels live: " + ", ".join(
            f"{event}={status}" for event, status in sorted(statuses.items())
        )
    for candidate in (STATUS_DEAD, STATUS_STALE, STATUS_FAILED):
        if candidate in statuses.values():
            dead = [event for event, status in sorted(statuses.items()) if status == candidate]
            return candidate, False, False, f"{candidate} channel(s): {', '.join(dead)}"
    return STATUS_UNKNOWN, False, False, "no channel usable: " + ", ".join(
        f"{event}={status}" for event, status in sorted(statuses.items())
    )


def check_liveness(
    *,
    repo: str | None,
    window_days: int = DEFAULT_WINDOW_DAYS,
    now: datetime | None = None,
    provider: LivenessProvider | None = None,
    expected_sha: str | None = None,
    check_sha: bool = True,
    carrier_decision: CarrierDecision | None = None,
) -> LivenessResult:
    carrier = provider if provider is not None else GhProvider()
    window = int(window_days)
    if carrier.carrier == CARRIER_NONE:
        return LivenessResult(
            ok=False,
            status=STATUS_UNVERIFIABLE,
            detail=str(getattr(carrier, "reason", "") or "no observable remote CI"),
            repo=repo or "",
            window_days=window,
            provider=carrier.name,
            carrier=carrier.carrier,
            carrier_decision=carrier_decision,
        )
    if not repo:
        return LivenessResult(
            ok=False,
            status=STATUS_UNKNOWN,
            detail="cannot resolve owner/repo (no --repo, GITHUB_REPOSITORY or git remote)",
            window_days=window,
            provider=carrier.name,
            carrier=carrier.carrier,
            carrier_decision=carrier_decision,
        )
    channels = [
        _push_channel(
            carrier=carrier,
            repo=repo,
            window_days=window,
            now=now,
            expected_sha=expected_sha,
            check_sha=check_sha,
        ),
        _pull_request_channel(carrier=carrier, repo=repo, window_days=window, now=now),
    ]
    status, ok, degraded, detail = _overall_status(channels, carrier_decision=carrier_decision)
    result = LivenessResult(
        ok=ok,
        status=status,
        channels=channels,
        detail=detail,
        repo=repo,
        window_days=window,
        provider=carrier.name,
        carrier=carrier.carrier,
        carrier_decision=carrier_decision,
    )
    _ = degraded  # the fold still reports it; bootstrap is the only soft season
    if carrier_decision is not None and carrier_decision.is_bootstrap:
        _apply_bootstrap(result, carrier=carrier, repo=repo, root=getattr(carrier, "root", None))
    elif carrier_decision is not None and carrier_decision.is_steady:
        # steady supersedes the push-dead fold above: from here on the exit code
        # is decided by the two hard conditions only.
        _apply_steady(result, carrier=carrier, repo=repo, root=getattr(carrier, "root", None))
    return result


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
    carrier_decision: CarrierDecision | None = None,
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
    decision = carrier_decision if carrier_decision is not None else load_carrier_decision(Path(root))
    liveness = check_liveness(
        repo=resolve_repo(explicit=repo),
        window_days=window_days,
        now=now,
        provider=resolved_provider,
        expected_sha=expected_sha,
        carrier_decision=decision,
    )
    return Report(static=static, liveness=liveness, verdict=liveness.status)


def report_mode_exit_code(report: Report, *, carrier: CarrierDecision | None) -> int:
    """The report step's own verdict: it may not block, but it may not lie.

    A legitimate `phase: bootstrap` is green here on purpose (a second red step
    would make "bootstrap" and "broken" look identical). Everything that makes
    the season unreadable — no file, a typo'd phase, a bootstrap that outlived
    its reason — stays non-zero, so "blocking is off" never becomes a hole
    through which a decision-less repository slides.
    """

    if report.verdict == "static_failed":
        return STATIC_EXIT
    if report.liveness is None:
        return 0
    if report.liveness.bootstrap_invalid:
        return LIVENESS_EXIT
    if carrier is None or not carrier.exists:
        return LIVENESS_EXIT
    if report.liveness.bootstrap:
        return 0
    return 0


def write_github_output(path: Path, *, phase: str, verdict: str) -> None:
    """Append `phase` / `verdict` to `$GITHUB_OUTPUT` for the next step's `if:`."""

    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as handle:
        handle.write(f"phase={phase or 'none'}\n")
        handle.write(f"verdict={verdict}\n")


def _print_report(
    *,
    report: Report,
    json_output: bool,
    mode: str = MODE_FULL,
    carrier: CarrierDecision | None = None,
) -> None:
    if json_output:
        print(json.dumps(report.to_payload(), ensure_ascii=False))
        return
    print(static_conclusion_line(result=report.static))
    if report.static.missing:
        print("CI static missing: " + ", ".join(report.static.missing))
    if report.liveness is None:
        if report.verdict == "static_failed":
            print("CI liveness: NOT RUN — static layer failed first")
        else:
            print("CI liveness: SKIPPED — --skip-liveness")
    else:
        for line in report.liveness.conclusion_lines():
            print(line)
        if report.liveness.status != "ok" and report.liveness.detail:
            print(f"CI liveness detail: {report.liveness.detail}")
    if mode == MODE_REPORT:
        # The report step is allowed to be green during bootstrap; it is not
        # allowed to be quiet about it.
        if carrier is not None and not carrier.exists:
            print(CONCLUSION_NO_DECISION.format(path=carrier.path))
        if report.liveness is not None and report.liveness.bootstrap:
            print(CONCLUSION_NOT_VERIFIED)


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
        "--carrier-file",
        default=None,
        help=(
            "Carrier decision file (default: <root>/.github/ci-carrier.yml). "
            "It holds one key, phase: bootstrap|steady. bootstrap disables blocking "
            "only while main does not already carry a PR-verified tree."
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
    parser.add_argument(
        "--mode",
        choices=MODES,
        default=MODE_FULL,
        help=(
            "`full` (default) keeps the single-step semantics; `report` is the "
            "non-blocking report step (green on a legitimate bootstrap, non-zero "
            "when the season cannot be justified); `verdict` is the blocking step."
        ),
    )
    parser.add_argument(
        "--github-output",
        default=None,
        help=(
            "Append `phase=` and `verdict=` to this file (pass $GITHUB_OUTPUT) so "
            "the verdict step can skip itself with a readable reason."
        ),
    )
    args = parser.parse_args(argv)
    mode = str(args.mode)

    if int(args.days) <= 0:
        print(f"error: --days must be positive (got {args.days})", file=sys.stderr)
        return USAGE_EXIT

    root = Path(str(args.root)).expanduser().resolve()
    workflow_path = (
        Path(str(args.workflow)).expanduser().resolve() if args.workflow else None
    )

    decision = (
        read_carrier_decision(Path(str(args.carrier_file)))
        if args.carrier_file
        else load_carrier_decision(root)
    )
    if decision.error:
        # A season nobody can parse is not a season: refuse to guess bootstrap
        # or steady, and do not let a typo silently keep the gate soft. The
        # report step still prints its lines first — a red step has to say what
        # it saw — and then exits 2.
        print(f"error: {decision.error}", file=sys.stderr)
        if mode != MODE_REPORT:
            return USAGE_EXIT
    report = build_report(
        root=root,
        workflow_path=workflow_path,
        repo=args.repo,
        window_days=int(args.days),
        skip_liveness=bool(args.skip_liveness),
        provider=select_provider(name=str(args.provider), root=root),
        expected_sha=str(args.expect_sha) if args.expect_sha else None,
        carrier_decision=decision,
    )
    _print_report(
        report=report,
        json_output=bool(args.json_output),
        mode=mode,
        carrier=decision,
    )
    if args.github_output:
        phase = report.liveness.phase if report.liveness is not None else ""
        write_github_output(
            Path(str(args.github_output)), phase=str(phase), verdict=report.verdict
        )
    if mode == MODE_REPORT:
        if decision.error:
            return USAGE_EXIT
        return report_mode_exit_code(report, carrier=decision)
    return report.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
