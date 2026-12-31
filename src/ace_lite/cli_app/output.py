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
    parts = [f"Index refresh: {mode}"]
    if reason:
        parts.append(f"reason={reason}")
    parts.append(f"changed={changed}")
    parts.append(f"added={added}")
    parts.append(f"pruned={pruned}")
    click.echo("; ".join(parts), err=True)

    skipped = 0
    limit = 0
    if isinstance(payload, dict):
        skipped = int(payload.get("skipped_large_files") or 0)
        limit = int(payload.get("max_file_bytes") or 0)
    if skipped and limit:
        click.echo(
            f"WARNING: skipped {skipped} file(s) larger than {limit // (1024 * 1024)} MB "
            f"(ACE_LITE_INDEX_MAX_FILE_BYTES={limit}); they are not searchable. "
            "Raise or disable the ceiling if they matter.",
            err=True,
        )

    warning = cache_info.get("untracked_warning")
    if warning:
        click.echo(f"WARNING: {warning}", err=True)
        if sys.stderr.isatty():
            click.echo(
                "         Rebuild with `ace-lite index --root <dir>` from a git "
                "worktree, or track the files, if untracked coverage matters.",
                err=True,
            )


__all__ = ["echo_index_refresh_summary", "echo_json"]
