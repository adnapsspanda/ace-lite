"""Console-safe output helpers for CLI commands."""

from __future__ import annotations

import json
import sys
from typing import Any

import click


def echo_json(payload: Any, *, indent: int | None = None) -> None:
    """Echo JSON to stdout while avoiding Windows console encoding crashes.

    Primary path preserves unicode characters (`ensure_ascii=False`). If the
    current stdout encoding cannot represent some characters (common on Windows
    consoles using legacy code pages like GBK), fall back to ASCII-escaped JSON.
    """

    try:
        click.echo(json.dumps(payload, ensure_ascii=False, indent=indent))
    except UnicodeEncodeError:
        click.echo(json.dumps(payload, ensure_ascii=True, indent=indent))


def echo_index_refresh_summary(cache_info: Any, payload: Any = None) -> None:
    """Print the human-readable index-refresh outcome to stderr.

    The JSON envelope already carries ``index_cache`` as machine-readable data,
    but the added/pruned counts and the "untracked files may be missing" warning
    must be visible to a person reading the terminal, not only to a caller that
    parses the object. stderr keeps the JSON on stdout a single clean document.
    """

    if not isinstance(cache_info, dict):
        return
    mode = str(cache_info.get("mode") or "unknown")
    added = int(cache_info.get("added_files") or 0)
    pruned = int(cache_info.get("pruned_files") or 0)
    changed = int(cache_info.get("changed_files") or 0)
    reason = cache_info.get("reason")

    skip_summary: dict[str, Any] = {}
    limit = 0
    if isinstance(payload, dict):
        summary = payload.get("skipped_oversized")
        if isinstance(summary, dict):
            skip_summary = summary
        limit = int(payload.get("max_file_bytes") or 0)
    skipped = int(skip_summary.get("count") or 0)
    skipped_bytes = int(skip_summary.get("bytes") or 0)

    parts = [f"Index refresh: {mode}"]
    if reason:
        parts.append(f"reason={reason}")
    parts.append(f"changed={changed}")
    parts.append(f"added={added}")
    parts.append(f"pruned={pruned}")
    # Same rank as added/pruned: a file the size ceiling refused is a fact the
    # reader gets here, not something only an object attribute knows.
    parts.append(
        f"skipped_oversized={skipped}"
        + (f" ({_format_bytes(skipped_bytes)})" if skipped else "")
    )
    click.echo("; ".join(parts), err=True)

    if skipped:
        ceiling = _format_bytes(limit) if limit else "configured"
        click.echo(
            f"WARNING: skipped {skipped} file(s) / {_format_bytes(skipped_bytes)} "
            f"above the {ceiling} size ceiling "
            f"(ACE_LITE_INDEX_MAX_FILE_BYTES={limit}; 0 disables it); "
            "they are not searchable.",
            err=True,
        )
        sample = [str(item) for item in skip_summary.get("paths") or [] if str(item)]
        if sample:
            shown = ", ".join(sample)
            if skip_summary.get("paths_truncated"):
                shown += f" (+{skipped - len(sample)} more)"
            click.echo(f"         refused: {shown}", err=True)

    warning = cache_info.get("untracked_warning")
    if warning:
        click.echo(f"WARNING: {warning}", err=True)
        if sys.stderr.isatty():
            click.echo(
                "         Rebuild with `ace-lite index --root <dir>` from a git "
                "worktree, or track the files, if untracked coverage matters.",
                err=True,
            )


def _format_bytes(value: int) -> str:
    amount = float(max(int(value or 0), 0))
    for unit in ("B", "KB", "MB", "GB"):
        if amount < 1024 or unit == "GB":
            if unit == "B":
                return f"{int(amount)} B"
            return f"{amount:.1f} {unit}"
        amount /= 1024.0
    return f"{amount:.1f} GB"


__all__ = ["echo_index_refresh_summary", "echo_json"]
