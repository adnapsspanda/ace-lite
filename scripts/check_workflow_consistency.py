#!/usr/bin/env python
"""Mirror-vs-source workflow consistency: are both sides running the same YAML?

Why this exists: when a gate is mirrored into a second repository (a non-fork
copy, a private mirror, a downstream fork), the mirror can be green while
running a *different* `.github/workflows/` — an older ci.yml, a probe workflow
that was never deleted, a workflow whose `on:` block was edited in one place
only. "Both green" then says nothing about the same mechanism. This script
compares the workflow directory of the declared source of truth against a
mirror, file by file, by SHA256, and also compares the file list itself (a file
missing on either side is a difference).

The source of truth is always the source side, never the mirror, and it is
printed before the verdict along with the exact commit/ref used for each side:

    source of truth: /path/to/source @ 9323676 (3 workflows)
    mirror:          owner/mirror @ main (3 workflows)
    Workflow consistency: OK — 3 files match

Without a configured mirror the check is SKIPPED (exit 3), never a silent pass:
a gate that quietly drops a check is the failure mode this script exists to
avoid. SKIPPED means "did not run", which the quality gate records as its own
status and lists in the summary.

Exit codes:
    0  every workflow file matches (same names, same bytes)
    1  mismatch: a file is missing, extra, or different
    2  cannot evaluate (bad arguments, unreadable source, unreachable mirror)
    3  SKIPPED: no mirror configured

Usage:
    python scripts/check_workflow_consistency.py --source . --mirror /tmp/mirror
    python scripts/check_workflow_consistency.py --source . --mirror owner/mirror --json
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

WORKFLOW_DIR = Path(".github/workflows")

OK_EXIT = 0
MISMATCH_EXIT = 1
ERROR_EXIT = 2
SKIPPED_EXIT = 3

STATUS_OK = "ok"
STATUS_MISMATCH = "mismatch"
STATUS_SKIPPED = "skipped"
STATUS_ERROR = "error"

_REMOTE_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


@dataclass(slots=True)
class Difference:
    file: str
    kind: str  # "missing" | "extra" | "different"
    source_sha: str = ""
    mirror_sha: str = ""

    def to_payload(self) -> dict[str, str]:
        return {
            "file": self.file,
            "kind": self.kind,
            "source_sha": self.source_sha,
            "mirror_sha": self.mirror_sha,
        }

    def line(self) -> str:
        return (
            f"  {self.kind:<9} {self.file}  "
            f"source={self.source_sha[:12] or '-'} mirror={self.mirror_sha[:12] or '-'}"
        )


@dataclass(slots=True)
class Side:
    target: str
    commit: str
    files: dict[str, str] = field(default_factory=dict)

    def to_payload(self) -> dict[str, Any]:
        return {
            "target": self.target,
            "commit": self.commit,
            "file_count": len(self.files),
            "files": dict(sorted(self.files.items())),
        }


@dataclass(slots=True)
class ConsistencyReport:
    status: str
    source: Side
    mirror: Side | None = None
    differences: list[Difference] = field(default_factory=list)
    detail: str = ""

    @property
    def ok(self) -> bool:
        return self.status == STATUS_OK

    @property
    def exit_code(self) -> int:
        return {
            STATUS_OK: OK_EXIT,
            STATUS_MISMATCH: MISMATCH_EXIT,
            STATUS_SKIPPED: SKIPPED_EXIT,
            STATUS_ERROR: ERROR_EXIT,
        }[self.status]

    def conclusion_line(self) -> str:
        if self.status == STATUS_OK and self.mirror is not None:
            return (
                f"Workflow consistency: OK — {len(self.source.files)} files match "
                f"({self.source.target} @ {self.source.commit or 'unknown'} vs "
                f"{self.mirror.target} @ {self.mirror.commit or 'unknown'})"
            )
        if self.status == STATUS_MISMATCH:
            return f"Workflow consistency: MISMATCH — {len(self.differences)} difference(s)"
        if self.status == STATUS_SKIPPED:
            return "Workflow consistency: SKIPPED — 未配置镜像仓，无法比较"  # noqa: RUF001
        return f"Workflow consistency: ERROR — {self.detail}"

    def to_payload(self) -> dict[str, Any]:
        return {
            "layer": "consistency",
            "ok": bool(self.ok),
            "status": self.status,
            "source_of_truth": self.source.target,
            "source": self.source.to_payload(),
            "mirror": self.mirror.to_payload() if self.mirror is not None else None,
            "differences": [item.to_payload() for item in self.differences],
            "detail": self.detail,
            "conclusion": self.conclusion_line(),
        }


def _exec(command: list[str], *, timeout: float = 60.0) -> tuple[int, str, str]:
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


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _git_head(*, root: Path) -> str:
    code, stdout, _stderr = _exec(["git", "-C", str(root), "rev-parse", "HEAD"])
    value = stdout.strip() if code == 0 else ""
    return value or "unknown"


def _local_inventory(*, root: Path) -> dict[str, str]:
    """relative-name -> sha256 for every file under .github/workflows."""

    directory = root / WORKFLOW_DIR
    inventory: dict[str, str] = {}
    if not directory.is_dir():
        return inventory
    for path in sorted(directory.rglob("*")):
        if not path.is_file():
            continue
        relative = path.relative_to(root).as_posix()
        inventory[relative] = _sha256_bytes(path.read_bytes())
    return inventory


def _default_branch(*, repo: str) -> tuple[str, str]:
    code, stdout, stderr = _exec(
        ["gh", "api", f"repos/{repo}", "--jq", ".default_branch"]
    )
    if code != 0:
        detail = (stderr or stdout).strip() or f"gh api exited {code}"
        return "", f"cannot read default branch of {repo}: {detail}"
    return stdout.strip() or "main", ""


def _remote_inventory(*, repo: str, ref: str) -> tuple[dict[str, str], str]:
    """relative-name -> sha256 for the mirror's workflow files, read through gh."""

    directory = WORKFLOW_DIR.as_posix()
    code, stdout, stderr = _exec(
        ["gh", "api", f"repos/{repo}/contents/{directory}?ref={ref}"]
    )
    if code != 0:
        detail = (stderr or stdout).strip() or f"gh api exited {code}"
        # A missing workflow directory is an empty side, not an infrastructure error.
        if "Not Found" in detail or "404" in detail:
            return {}, ""
        return {}, f"cannot list {directory} in {repo}@{ref}: {detail}"
    try:
        listing = json.loads(stdout)
    except json.JSONDecodeError as exc:
        return {}, f"gh api returned non-json listing for {repo}@{ref}: {exc}"
    if not isinstance(listing, list):
        return {}, f"gh api returned a non-list listing for {repo}@{ref}"

    inventory: dict[str, str] = {}
    for entry in listing:
        if not isinstance(entry, dict):
            continue
        if str(entry.get("type") or "") != "file":
            continue
        name = str(entry.get("name") or "").strip()
        if not name:
            continue
        relative = f"{directory}/{name}"
        code, raw, stderr = _exec(
            [
                "gh",
                "api",
                "-H",
                "Accept: application/vnd.github.raw",
                f"repos/{repo}/contents/{relative}?ref={ref}",
            ]
        )
        if code != 0:
            detail = (stderr or raw).strip() or f"gh api exited {code}"
            return {}, f"cannot read {relative} in {repo}@{ref}: {detail}"
        inventory[relative] = _sha256_bytes(raw.encode("utf-8"))
    return inventory, ""


def compare_inventories(
    *, source: dict[str, str], mirror: dict[str, str]
) -> list[Difference]:
    differences: list[Difference] = []
    for name in sorted(set(source) | set(mirror)):
        source_sha = source.get(name, "")
        mirror_sha = mirror.get(name, "")
        if source_sha and not mirror_sha:
            differences.append(Difference(file=name, kind="missing", source_sha=source_sha))
        elif mirror_sha and not source_sha:
            differences.append(Difference(file=name, kind="extra", mirror_sha=mirror_sha))
        elif source_sha != mirror_sha:
            differences.append(
                Difference(
                    file=name,
                    kind="different",
                    source_sha=source_sha,
                    mirror_sha=mirror_sha,
                )
            )
    return differences


def check_consistency(
    *,
    source_root: Path,
    mirror: str | None,
    mirror_ref: str | None = None,
) -> ConsistencyReport:
    source_root = Path(source_root)
    source = Side(
        target=str(source_root),
        commit=_git_head(root=source_root) if source_root.exists() else "unknown",
        files=_local_inventory(root=source_root),
    )
    if not source_root.is_dir():
        return ConsistencyReport(
            status=STATUS_ERROR,
            source=source,
            detail=f"source path is not a directory: {source_root}",
        )

    target = str(mirror or "").strip()
    if not target:
        return ConsistencyReport(
            status=STATUS_SKIPPED,
            source=source,
            detail="no mirror repository configured (--mirror)",
        )

    candidate = Path(target).expanduser()
    if candidate.is_dir():
        mirror_side = Side(
            target=str(candidate.resolve()),
            commit=_git_head(root=candidate),
            files=_local_inventory(root=candidate),
        )
    elif _REMOTE_REPO_RE.match(target):
        ref = (mirror_ref or "").strip()
        if not ref:
            ref, detail = _default_branch(repo=target)
            if not ref:
                return ConsistencyReport(status=STATUS_ERROR, source=source, detail=detail)
        files, detail = _remote_inventory(repo=target, ref=ref)
        if detail:
            return ConsistencyReport(status=STATUS_ERROR, source=source, detail=detail)
        mirror_side = Side(target=f"{target}@{ref}", commit=ref, files=files)
    else:
        return ConsistencyReport(
            status=STATUS_ERROR,
            source=source,
            detail=f"--mirror is neither an existing path nor owner/repo: {target}",
        )

    differences = compare_inventories(source=source.files, mirror=mirror_side.files)
    if differences:
        return ConsistencyReport(
            status=STATUS_MISMATCH,
            source=source,
            mirror=mirror_side,
            differences=differences,
            detail=f"{len(differences)} workflow file(s) differ",
        )
    return ConsistencyReport(status=STATUS_OK, source=source, mirror=mirror_side)


def _print_report(*, report: ConsistencyReport, json_output: bool) -> None:
    print(
        f"source of truth: {report.source.target} @ {report.source.commit} "
        f"({len(report.source.files)} workflows)"
    )
    if report.mirror is not None:
        print(
            f"mirror:          {report.mirror.target} @ {report.mirror.commit} "
            f"({len(report.mirror.files)} workflows)"
        )
    if report.status == STATUS_SKIPPED:
        print(f"SKIPPED: {report.detail}")
    for difference in report.differences:
        print(difference.line())
    print(report.conclusion_line())
    if report.status == STATUS_ERROR and report.detail:
        print(f"Workflow consistency detail: {report.detail}")
    if json_output:
        print(json.dumps(report.to_payload(), ensure_ascii=False))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Compare .github/workflows/ between a source of truth and a mirror "
            "repository (path or owner/repo), file by file, by SHA256."
        )
    )
    parser.add_argument("--source", default=".", help="Source-of-truth repository root.")
    parser.add_argument(
        "--mirror",
        default=None,
        help="Mirror repository: a local path or owner/repo. Omitted means SKIPPED.",
    )
    parser.add_argument(
        "--mirror-ref",
        default=None,
        help="Ref to read in a remote mirror (default: its default branch).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        dest="json_output",
        help="Print the machine-readable payload to stdout.",
    )
    args = parser.parse_args(argv)

    report = check_consistency(
        source_root=Path(str(args.source)).expanduser().resolve(),
        mirror=args.mirror,
        mirror_ref=args.mirror_ref,
    )
    _print_report(report=report, json_output=bool(args.json_output))
    return report.exit_code


if __name__ == "__main__":
    raise SystemExit(main())
