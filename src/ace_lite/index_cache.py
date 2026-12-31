"""Index cache helpers for build / refresh workflows.

The orchestration pipeline stores a distilled repository index on disk and
refreshes it incrementally when possible.
"""

from __future__ import annotations

import json
import os
import shutil
from collections import deque
from collections.abc import Iterable
from pathlib import Path, PurePosixPath
from time import monotonic
from typing import Any

from ace_lite.indexer import (
    DEFAULT_EXCLUDE_DIRS,
    build_index,
    finalize_index_payload,
    index_max_file_bytes,
    summarize_skipped_oversized,
    update_index,
)
from ace_lite.parsers.languages import normalize_languages, supported_extensions
from ace_lite.subprocess_utils import run_capture_output

_INDEX_MEMORY_CACHE: dict[
    tuple[str, str, tuple[str, ...]], tuple[int, dict[str, Any]]
] = {}

_GIT_TIMEOUT_ENV = "ACE_LITE_GIT_TIMEOUT_SECONDS"
_DEFAULT_GIT_TIMEOUT_SECONDS = 2.0
_GIT_STATUS_CACHE_TTL_ENV = "ACE_LITE_GIT_STATUS_CACHE_TTL_SECONDS"
_DEFAULT_GIT_STATUS_CACHE_TTL_SECONDS = 1.0
_REVERSE_DEP_DEPTH_ENV = "ACE_LITE_INDEX_REVERSE_DEP_DEPTH"
_DEFAULT_REVERSE_DEP_DEPTH = 1
_REVERSE_DEP_MAX_EXTRA_ENV = "ACE_LITE_INDEX_REVERSE_DEP_MAX_EXTRA"
_DEFAULT_REVERSE_DEP_MAX_EXTRA = 256
_GIT_STATUS_MEMORY_CACHE: dict[
    tuple[str, str, int, int], tuple[float, list[str]]
] = {}
# Why the latest ``git status`` could not observe untracked files, keyed by
# resolved root. Cleared on every successful detection so the refresh result can
# tell callers "this index may not include untracked files" instead of silently
# reporting a clean cache hit.
_GIT_STATUS_LAST_ISSUE: dict[str, str] = {}

NOT_A_GIT_REPOSITORY = "not_a_git_repository"
GIT_UNAVAILABLE = "git_unavailable"
GIT_STATUS_FAILED = "git_status_failed"
GIT_STATUS_TIMEOUT = "git_status_timeout"

_UNTRACKED_BLIND_MESSAGES = {
    NOT_A_GIT_REPOSITORY: "not a git worktree, so untracked files cannot be detected",
    GIT_UNAVAILABLE: "git is not available on PATH, so untracked files cannot be detected",
    GIT_STATUS_FAILED: "git status failed, so untracked files cannot be detected",
    GIT_STATUS_TIMEOUT: "git status timed out, so untracked files cannot be detected",
}


def git_status_untracked_issue(*, root_dir: str | Path) -> str | None:
    """Return why untracked changes were unobservable in the last detection."""

    try:
        resolved = str(Path(root_dir).resolve())
    except OSError:
        return None
    return _GIT_STATUS_LAST_ISSUE.get(resolved)


def untracked_visibility_warning(issue: str) -> str:
    detail = _UNTRACKED_BLIND_MESSAGES.get(issue, "untracked files cannot be detected")
    return f"index may not include untracked files: {detail}"



def _is_hex_sha(value: str) -> bool:
    text = str(value or "").strip().lower()
    return len(text) == 40 and all(ch in "0123456789abcdef" for ch in text)


def _resolve_git_dir(*, root: Path) -> Path | None:
    git_entry = root / ".git"
    if git_entry.is_dir():
        return git_entry
    if not git_entry.is_file():
        return None
    try:
        payload = git_entry.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    if not payload.lower().startswith("gitdir:"):
        return None
    candidate = Path(payload.split(":", 1)[1].strip())
    if not candidate.is_absolute():
        candidate = (root / candidate).resolve()
    return candidate if candidate.exists() else None


def _read_git_ref_sha(*, git_dir: Path, ref: str) -> str | None:
    ref_name = str(ref or "").strip()
    if not ref_name:
        return None

    ref_path = git_dir / ref_name
    if ref_path.exists() and ref_path.is_file():
        try:
            sha = ref_path.read_text(encoding="utf-8", errors="replace").strip()
        except OSError:
            sha = ""
        if _is_hex_sha(sha):
            return sha.lower()

    packed_refs = git_dir / "packed-refs"
    if not packed_refs.exists() or not packed_refs.is_file():
        return None
    try:
        lines = packed_refs.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    suffix = f" {ref_name}"
    for line in lines:
        text = str(line or "").strip()
        if not text or text.startswith("#") or text.startswith("^"):
            continue
        if not text.endswith(suffix):
            continue
        sha = text.split(" ", 1)[0].strip()
        if _is_hex_sha(sha):
            return sha.lower()
    return None


def _read_git_head_sha_fast(*, root: Path) -> str | None:
    git_dir = _resolve_git_dir(root=root)
    if git_dir is None:
        return None

    head_path = git_dir / "HEAD"
    if not head_path.exists() or not head_path.is_file():
        return None
    try:
        head_raw = head_path.read_text(encoding="utf-8", errors="replace").strip()
    except OSError:
        return None
    if not head_raw:
        return None

    if _is_hex_sha(head_raw):
        return head_raw.lower()

    if head_raw.lower().startswith("ref:"):
        ref_name = head_raw.split(":", 1)[1].strip()
        return _read_git_ref_sha(git_dir=git_dir, ref=ref_name)
    return None


def _git_timeout_seconds() -> float:
    raw = str(os.getenv(_GIT_TIMEOUT_ENV, "")).strip()
    if not raw:
        return _DEFAULT_GIT_TIMEOUT_SECONDS
    try:
        value = float(raw)
    except ValueError:
        return _DEFAULT_GIT_TIMEOUT_SECONDS
    return max(0.1, value)


def _git_status_cache_ttl_seconds() -> float:
    raw = str(os.getenv(_GIT_STATUS_CACHE_TTL_ENV, "")).strip()
    if not raw:
        return _DEFAULT_GIT_STATUS_CACHE_TTL_SECONDS
    try:
        value = float(raw)
    except ValueError:
        return _DEFAULT_GIT_STATUS_CACHE_TTL_SECONDS
    return max(0.0, value)


def _git_index_fingerprint(*, root: Path) -> tuple[int, int]:
    index_path = _resolve_git_dir(root=root)
    if index_path is None:
        return (0, 0)
    index_file = index_path / "index"
    if not index_file.exists() or not index_file.is_file():
        return (0, 0)
    try:
        stat = index_file.stat()
    except OSError:
        return (0, 0)
    return (
        int(getattr(stat, "st_mtime_ns", 0) or 0),
        int(getattr(stat, "st_size", 0) or 0),
    )


def _read_positive_int_env(name: str, default: int) -> int:
    raw = str(os.getenv(name, "")).strip()
    if not raw:
        return max(0, int(default))
    try:
        value = int(raw)
    except ValueError:
        return max(0, int(default))
    return max(0, value)


def _reverse_dep_depth() -> int:
    return _read_positive_int_env(
        _REVERSE_DEP_DEPTH_ENV, _DEFAULT_REVERSE_DEP_DEPTH
    )


def _reverse_dep_max_extra() -> int:
    return _read_positive_int_env(
        _REVERSE_DEP_MAX_EXTRA_ENV, _DEFAULT_REVERSE_DEP_MAX_EXTRA
    )


def _get_git_head_sha(*, root_dir: str | Path) -> str | None:
    root = Path(root_dir)
    if not (root / ".git").exists():
        return None

    fast = _read_git_head_sha_fast(root=root)
    if _is_hex_sha(str(fast or "")):
        return str(fast).lower()

    returncode, stdout, _stderr, timed_out = run_capture_output(
        ["git", "rev-parse", "HEAD"],
        cwd=root,
        timeout_seconds=_git_timeout_seconds(),
        env_overrides={"GIT_TERMINAL_PROMPT": "0"},
    )
    if timed_out:
        return None

    if returncode != 0:
        return None

    sha = str(stdout or "").strip().lower()
    if not _is_hex_sha(sha):
        return None
    return sha


def load_index_cache(
    *,
    cache_path: str | Path,
    root_dir: str | Path,
    languages: Iterable[str] | None,
    current_sha: str | None = None,
    allow_sha_mismatch: bool = False,
) -> dict[str, Any] | None:
    path = Path(cache_path)
    if not path.exists() or not path.is_file():
        return None

    resolved_root = str(Path(root_dir).resolve())
    expected_langs = normalize_languages(
        tuple(languages) if languages is not None else None
    )
    resolved_current_sha = (
        str(current_sha).strip().lower()
        if _is_hex_sha(str(current_sha or ""))
        else _get_git_head_sha(root_dir=root_dir)
    )
    cache_key = (str(path.resolve()), resolved_root, tuple(expected_langs))

    try:
        mtime_ns = path.stat().st_mtime_ns
    except OSError:
        return None

    cached = _INDEX_MEMORY_CACHE.get(cache_key)
    if cached is not None and cached[0] == mtime_ns:
        if resolved_current_sha is not None and not allow_sha_mismatch:
            cached_sha = cached[1].get("git_head_sha")
            if (
                isinstance(cached_sha, str)
                and cached_sha
                and cached_sha != resolved_current_sha
            ):
                _INDEX_MEMORY_CACHE.pop(cache_key, None)
                return None
        return cached[1]

    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None

    if not isinstance(payload, dict):
        return None

    payload_root = str(payload.get("root_dir", ""))
    payload_langs = tuple(str(item) for item in payload.get("configured_languages", []))
    payload_sha = payload.get("git_head_sha")

    if (
        Path(payload_root).resolve().as_posix()
        != Path(resolved_root).resolve().as_posix()
    ):
        return None
    if tuple(payload_langs) != tuple(expected_langs):
        return None
    if (
        resolved_current_sha is not None
        and not allow_sha_mismatch
        and isinstance(payload_sha, str)
        and payload_sha
        and payload_sha != resolved_current_sha
    ):
        return None

    _INDEX_MEMORY_CACHE[cache_key] = (mtime_ns, payload)
    return payload


def save_index_cache(*, payload: dict[str, Any], cache_path: str | Path) -> None:
    path = Path(cache_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")


def detect_changed_files_from_git(*, root_dir: str | Path) -> list[str]:
    root = Path(root_dir)
    resolved_root = str(root.resolve())

    def _fail_with(issue: str) -> list[str]:
        _GIT_STATUS_LAST_ISSUE[resolved_root] = issue
        return []

    if not (root / ".git").exists():
        return _fail_with(NOT_A_GIT_REPOSITORY)
    if shutil.which("git") is None:
        return _fail_with(GIT_UNAVAILABLE)

    cache_ttl_seconds = _git_status_cache_ttl_seconds()
    cache_key: tuple[str, str, int, int] | None = None
    if cache_ttl_seconds > 0.0:
        head_sha = str(_get_git_head_sha(root_dir=root) or "").strip().lower()
        index_mtime_ns, index_size = _git_index_fingerprint(root=root)
        cache_key = (resolved_root, head_sha, index_mtime_ns, index_size)
        cached = _GIT_STATUS_MEMORY_CACHE.get(cache_key)
        now = monotonic()
        if cached is not None and (now - cached[0]) <= cache_ttl_seconds:
            _GIT_STATUS_MEMORY_CACHE[cache_key] = (now, list(cached[1]))
            _GIT_STATUS_LAST_ISSUE.pop(resolved_root, None)
            return list(cached[1])

    # `--untracked-files=all` is load-bearing: without it git collapses a whole
    # new untracked directory into a single ``dir/`` row. That row carries no
    # indexable suffix, so `_filter_index_changed_files` dropped it and the
    # untracked files inside never reached the index -- while the refresh still
    # reported a clean `cache_only` status. Full builds always saw those files,
    # so the incremental path silently diverged from `build_index`.
    returncode, stdout, _stderr, timed_out = run_capture_output(
        ["git", "status", "--porcelain", "-z", "--untracked-files=all"],
        cwd=root,
        timeout_seconds=_git_timeout_seconds(),
        env_overrides={"GIT_TERMINAL_PROMPT": "0"},
    )
    if timed_out:
        return _fail_with(GIT_STATUS_TIMEOUT)

    if returncode != 0:
        return _fail_with(GIT_STATUS_FAILED)

    changed = _parse_git_status_output(str(stdout or ""))
    _GIT_STATUS_LAST_ISSUE.pop(resolved_root, None)

    normalized: list[str] = []
    seen: set[str] = set()
    for item in changed:
        path = _normalize_changed_path(item)
        if not path or path in seen:
            continue
        seen.add(path)
        normalized.append(path)

    if cache_key is not None:
        _GIT_STATUS_MEMORY_CACHE[cache_key] = (monotonic(), list(normalized))
    return normalized


def detect_changed_files_between_git_refs(
    *,
    root_dir: str | Path,
    base_sha: str,
    head_sha: str,
) -> list[str] | None:
    root = Path(root_dir)
    if _resolve_git_dir(root=root) is None:
        return None

    resolved_base_sha = str(base_sha or "").strip().lower()
    resolved_head_sha = str(head_sha or "").strip().lower()
    if not _is_hex_sha(resolved_base_sha) or not _is_hex_sha(resolved_head_sha):
        return None
    if resolved_base_sha == resolved_head_sha:
        return []

    returncode, stdout, _stderr, timed_out = run_capture_output(
        [
            "git",
            "diff",
            "--name-status",
            "--find-renames",
            "--find-copies",
            "-z",
            resolved_base_sha,
            resolved_head_sha,
            "--",
        ],
        cwd=root,
        timeout_seconds=_git_timeout_seconds(),
        env_overrides={"GIT_TERMINAL_PROMPT": "0"},
    )
    if timed_out or returncode != 0:
        return None

    changed = _parse_git_diff_name_status_output(str(stdout or ""))
    normalized: list[str] = []
    seen: set[str] = set()
    for item in changed:
        path = _normalize_changed_path(item)
        if not path or path in seen:
            continue
        seen.add(path)
        normalized.append(path)
    return normalized


def _parse_git_status_output(stdout: str) -> list[str]:
    text = str(stdout or "")
    if "\0" in text:
        return _parse_git_status_porcelain_z(text)
    return _parse_git_status_porcelain_lines(text)


def _parse_git_diff_name_status_output(stdout: str) -> list[str]:
    text = str(stdout or "")
    if "\0" in text:
        return _parse_git_diff_name_status_z(text)
    return _parse_git_diff_name_status_lines(text)


def _parse_git_diff_name_status_lines(stdout: str) -> list[str]:
    changed: list[str] = []
    for line in str(stdout or "").splitlines():
        text = str(line or "").strip()
        if not text:
            continue
        parts = text.split("\t")
        if not parts:
            continue
        status = parts[0].strip().upper()
        if status.startswith(("R", "C")) and len(parts) >= 3:
            changed.extend([parts[1].strip(), parts[2].strip()])
            continue
        if len(parts) >= 2:
            changed.append(parts[1].strip())
    return changed


def _parse_git_diff_name_status_z(stdout: str) -> list[str]:
    changed: list[str] = []
    rows = str(stdout or "").split("\0")
    cursor = 0
    total = len(rows)
    while cursor < total:
        status = str(rows[cursor] or "").strip().upper()
        cursor += 1
        if not status:
            continue
        if status.startswith(("R", "C")):
            if cursor + 1 >= total:
                break
            old_path = str(rows[cursor] or "").strip()
            new_path = str(rows[cursor + 1] or "").strip()
            cursor += 2
            if old_path:
                changed.append(old_path)
            if new_path:
                changed.append(new_path)
            continue
        if cursor >= total:
            break
        path = str(rows[cursor] or "").strip()
        cursor += 1
        if path:
            changed.append(path)
    return changed


def _parse_git_status_porcelain_lines(stdout: str) -> list[str]:
    changed: list[str] = []
    for line in str(stdout or "").splitlines():
        if not line:
            continue
        path = line[3:].strip()
        if not path:
            continue
        if "->" in path:
            old_path, new_path = path.split("->", 1)
            changed.extend([old_path.strip(), new_path.strip()])
            continue
        changed.append(path)
    return changed


def _parse_git_status_porcelain_z(stdout: str) -> list[str]:
    changed: list[str] = []
    rows = str(stdout or "").split("\0")
    cursor = 0
    total = len(rows)

    while cursor < total:
        row = rows[cursor]
        cursor += 1
        if not row:
            continue

        status = str(row[:2])
        path = str(row[3:] if len(row) >= 3 else "").strip()
        if path:
            changed.append(path)

        if ("R" in status or "C" in status) and cursor < total:
            renamed = str(rows[cursor] or "").strip()
            cursor += 1
            if renamed:
                changed.append(renamed)

    return changed


def _normalize_changed_path(value: str) -> str:
    text = str(value or "").strip().replace("\\", "/")
    while text.startswith("./"):
        text = text[2:]
    return text


def _filter_index_changed_files(
    *, changed_files: Iterable[str], languages: Iterable[str] | None
) -> list[str]:
    enabled_languages = normalize_languages(
        tuple(languages) if languages is not None else None
    )
    suffixes = supported_extensions(enabled_languages)
    filtered: list[str] = []
    seen: set[str] = set()

    for item in changed_files:
        path = _normalize_changed_path(str(item or ""))
        if not path or path in seen:
            continue
        seen.add(path)

        parts = PurePosixPath(path).parts
        if any(part in DEFAULT_EXCLUDE_DIRS for part in parts[:-1]):
            continue

        if PurePosixPath(path).suffix.lower() not in suffixes:
            continue
        filtered.append(path)

    return filtered


def _merge_changed_files(*groups: Iterable[str]) -> list[str]:
    merged: list[str] = []
    seen: set[str] = set()
    for group in groups:
        for item in group:
            path = _normalize_changed_path(str(item or ""))
            if not path or path in seen:
                continue
            seen.add(path)
            merged.append(path)
    return merged


def _file_fingerprint(*, path: Path) -> tuple[int, int] | None:
    try:
        stat_result = path.stat()
    except OSError:
        return None

    mtime_ns = getattr(stat_result, "st_mtime_ns", None)
    if not isinstance(mtime_ns, int):
        mtime_seconds = float(getattr(stat_result, "st_mtime", 0.0) or 0.0)
        mtime_ns = int(mtime_seconds * 1_000_000_000)
    size_bytes = int(getattr(stat_result, "st_size", 0) or 0)
    return max(0, int(mtime_ns)), max(0, int(size_bytes))


# Both files change what is indexed, so both must invalidate the cache. Keying only
# on `.aceignore` meant that editing `.gitignore` -- which the indexer now reads --
# silently served a stale index.
_IGNORE_STATE_FILENAMES: tuple[str, ...] = (".gitignore", ".aceignore")


def _current_aceignore_state(*, root_dir: str | Path) -> dict[str, Any]:
    """Fingerprint the ignore files that decide what gets indexed."""

    resolved_root = Path(root_dir).resolve()
    per_file: dict[str, dict[str, Any]] = {}
    for filename in _IGNORE_STATE_FILENAMES:
        fingerprint = _file_fingerprint(path=resolved_root / filename)
        if fingerprint is None:
            per_file[filename] = {"present": False, "mtime_ns": 0, "size_bytes": 0}
        else:
            per_file[filename] = {
                "present": True,
                "mtime_ns": int(fingerprint[0]),
                "size_bytes": int(fingerprint[1]),
            }

    aceignore_state = dict(per_file.get(".aceignore") or {})
    aceignore_state["files"] = per_file
    # Keep the historical top-level shape: downstream caches and reports still read
    # `present` / `mtime_ns` / `size_bytes` as the `.aceignore` summary.
    aceignore_state["combined_present"] = any(
        bool(item.get("present")) for item in per_file.values()
    )
    return aceignore_state


def _normalize_aceignore_state(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {
            "present": False,
            "mtime_ns": 0,
            "size_bytes": 0,
            "files": {},
        }

    def _coerce_int(raw: Any) -> int:
        try:
            return max(0, int(raw or 0))
        except (TypeError, ValueError):
            return 0

    files: dict[str, dict[str, Any]] = {}
    raw_files = value.get("files")
    if isinstance(raw_files, dict):
        for filename, entry in raw_files.items():
            if not isinstance(entry, dict):
                continue
            files[str(filename)] = {
                "present": bool(entry.get("present", False)),
                "mtime_ns": _coerce_int(entry.get("mtime_ns")),
                "size_bytes": _coerce_int(entry.get("size_bytes")),
            }

    return {
        "present": bool(value.get("present", False)),
        "mtime_ns": _coerce_int(value.get("mtime_ns")),
        "size_bytes": _coerce_int(value.get("size_bytes")),
        # Per-file detail is what makes a `.gitignore` edit invalidate the cache.
        # Caches written before this field existed normalize to {}, which simply
        # means the comparison falls back to the `.aceignore` summary.
        "files": files,
    }


def _ignore_files_view(value: Any) -> dict[str, dict[str, Any]]:
    """Per-file ignore fingerprint, reduced to the files that carry information.

    Two shapes have to compare equal:

    * a cache written before ``.gitignore`` was consulted, which has no per-file
      data at all (only the top-level ``.aceignore`` summary), and
    * the current state, which lists every ignore file including the ones that are
      absent.

    Files that are absent are dropped from the view, so "never recorded" and
    "recorded as absent" are indistinguishable -- which is exactly right, because
    neither affects what gets indexed.
    """

    state = _normalize_aceignore_state(value)

    def _entry(entry: dict[str, Any]) -> dict[str, Any]:
        return {
            "present": bool(entry.get("present", False)),
            "mtime_ns": int(entry.get("mtime_ns", 0) or 0),
            "size_bytes": int(entry.get("size_bytes", 0) or 0),
        }

    raw_files = state.get("files")
    if isinstance(raw_files, dict) and raw_files:
        per_file = {
            str(name): _entry(entry)
            for name, entry in raw_files.items()
            if isinstance(entry, dict)
        }
    else:
        per_file = {".aceignore": _entry(state)}

    return {name: entry for name, entry in per_file.items() if entry["present"]}


def _aceignore_state_matches(*, cache: dict[str, Any], current: dict[str, Any]) -> bool:
    cached_ignore = cache.get("aceignore")

    # A cache with no recorded ignore state cannot prove anything is unchanged, so
    # it is always treated as stale. This preserves the historical behaviour for
    # payloads written before ignore fingerprints existed.
    if not cached_ignore:
        return False

    cached_view = _ignore_files_view(cached_ignore)
    current_view = _ignore_files_view(current.get("aceignore"))

    if cached_view != current_view:
        return False
    if not cached_view and not current_view:
        return True

    cached_state = _normalize_aceignore_state(cached_ignore)
    current_state = _normalize_aceignore_state(current.get("aceignore"))
    return bool(
        cached_state["present"] == current_state["present"]
        and cached_state["mtime_ns"] == current_state["mtime_ns"]
        and cached_state["size_bytes"] == current_state["size_bytes"]
    )


def _is_ignore_state_path(path: str) -> bool:
    """True when a changed path is one of the ignore files themselves.

    Handles both a bare ``.aceignore`` and a ``./.aceignore`` prefix without using
    ``str.lstrip("./")``, which strips any leading ``.`` or ``/`` character and
    would mangle the filename.
    """

    normalized = str(path or "").strip().replace("\\", "/").lower()
    while normalized.startswith("./"):
        normalized = normalized[2:]
    return normalized in _IGNORE_STATE_FILENAMES


def _aceignore_state_changed(*, cache: dict[str, Any], root_dir: str | Path) -> bool:
    # `_aceignore_state_matches` takes whole payloads and reads the "aceignore" key,
    # so the freshly collected state has to be wrapped rather than passed directly.
    current = {"aceignore": _current_aceignore_state(root_dir=root_dir)}
    return not _aceignore_state_matches(cache=cache, current=current)


def _store_aceignore_state(*, payload: dict[str, Any], root_dir: str | Path) -> dict[str, Any]:
    payload["aceignore"] = _current_aceignore_state(root_dir=root_dir)
    return payload


def _filter_effective_index_changes(
    *,
    root_dir: Path,
    changed_files: Iterable[str],
    index_files: dict[str, Any],
) -> list[str]:
    effective: list[str] = []
    for item in changed_files:
        path = _normalize_changed_path(str(item or ""))
        if not path:
            continue

        relative = PurePosixPath(path)
        if relative.is_absolute() or any(part == ".." for part in relative.parts):
            effective.append(path)
            continue

        cached_entry = index_files.get(path)
        absolute_path = root_dir / Path(*relative.parts)
        fingerprint = _file_fingerprint(path=absolute_path)
        if fingerprint is None:
            if cached_entry is not None:
                effective.append(path)
            continue

        if not isinstance(cached_entry, dict):
            effective.append(path)
            continue

        try:
            cached_mtime_ns = int(cached_entry.get("mtime_ns", -1) or -1)
            cached_size_bytes = int(cached_entry.get("size_bytes", -1) or -1)
        except (TypeError, ValueError):
            cached_mtime_ns = -1
            cached_size_bytes = -1

        if cached_mtime_ns == fingerprint[0] and cached_size_bytes == fingerprint[1]:
            continue
        effective.append(path)
    return effective


def _prune_missing_index_entries(
    *, root_dir: Path, index_files: dict[str, Any]
) -> list[str]:
    """Drop entries whose file no longer exists in the worktree.

    Removing or renaming an *untracked* file leaves no row in ``git status``
    (git never knew the old path), so a changed-file merge alone cannot notice
    the loss: the stale entry kept matching queries long after the file was
    gone. An existence check is the only signal available for those paths.
    """

    pruned: list[str] = []
    for raw_path in list(index_files.keys()):
        path = str(raw_path or "")
        relative = PurePosixPath(path)
        if not path or relative.is_absolute() or any(part == ".." for part in relative.parts):
            continue
        if (root_dir / Path(*relative.parts)).exists():
            continue
        index_files.pop(raw_path, None)
        pruned.append(path)
    return pruned


def _attach_refresh_details(
    info: dict[str, Any],
    pruned_files: Iterable[str],
    untracked_issue: str | None = None,
) -> dict[str, Any]:
    count = len(list(pruned_files))
    if count:
        info["pruned_files"] = count
    if untracked_issue:
        info["untracked_visibility"] = "unknown"
        info["untracked_warning"] = untracked_visibility_warning(untracked_issue)
        info["untracked_issue"] = untracked_issue
    return info


def _resolve_imported_paths(
    *,
    source_path: str,
    module_name: str,
    module_to_paths: dict[str, set[str]],
    path_style_to_paths: dict[str, set[str]],
) -> set[str]:
    raw = str(module_name or "").strip()
    normalized = raw.strip().strip('"`').replace("\\", "/").lstrip(".")
    if not normalized:
        return set()

    hits: set[str] = set()

    # Solidity import paths frequently look like:
    # - "./Foo.sol"
    # - "@openzeppelin/contracts/token/ERC20/IERC20.sol"
    # - "forge-std/Test.sol" (Foundry remappings)
    def _remove_source_suffix(path: str) -> str:
        text = str(path or "").strip().replace("\\", "/")
        for suffix in (".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".sol"):
            if text.endswith(suffix):
                return text[: -len(suffix)]
        return text

    def _module_path_keys(seed_path: str, module: str) -> list[str]:
        value = str(module or "").strip().replace("\\", "/")
        if not value:
            return []
        keys: list[str] = []
        raw_key = value.lstrip("./")
        if raw_key:
            keys.append(raw_key)
            keys.append(_remove_source_suffix(raw_key))
        if value.startswith("."):
            joined = PurePosixPath(PurePosixPath(seed_path).parent / value).as_posix()
            cleaned = joined.lstrip("./")
            if cleaned:
                keys.append(cleaned)
                keys.append(_remove_source_suffix(cleaned))
        unique: list[str] = []
        for key in keys:
            candidate = str(key or "").strip().lstrip("./")
            if candidate and candidate not in unique:
                unique.append(candidate)
        return unique

    for key in _module_path_keys(source_path, normalized):
        hits.update(path_style_to_paths.get(key, set()))

    queue: deque[str] = deque([normalized])
    seen: set[str] = set()
    while queue:
        candidate = queue.popleft()
        if candidate in seen:
            continue
        seen.add(candidate)
        hits.update(module_to_paths.get(candidate, set()))
        if "." in candidate:
            queue.append(candidate.rsplit(".", 1)[0])
    return hits


def expand_changed_files_with_reverse_dependencies(
    *,
    changed_files: list[str],
    index_files: dict[str, dict[str, Any]],
    max_depth: int,
    max_extra: int,
) -> tuple[list[str], int]:
    ordered_seeds: list[str] = []
    seen_seed: set[str] = set()
    for item in changed_files:
        path = _normalize_changed_path(item)
        if not path or path in seen_seed:
            continue
        seen_seed.add(path)
        ordered_seeds.append(path)

    if not ordered_seeds or max_depth <= 0 or max_extra <= 0:
        return ordered_seeds, 0

    module_to_paths: dict[str, set[str]] = {}
    path_style_to_paths: dict[str, set[str]] = {}
    normalized_entries: dict[str, dict[str, Any]] = {}
    for raw_path, entry in index_files.items():
        if not isinstance(raw_path, str) or not isinstance(entry, dict):
            continue
        path = _normalize_changed_path(raw_path)
        if not path:
            continue
        normalized_entries[path] = entry
        module = str(entry.get("module") or "").strip().lstrip(".")
        if module:
            module_to_paths.setdefault(module, set()).add(path)

        normalized_path = str(path).strip().replace("\\", "/")

        def _remove_source_suffix(path_value: str) -> str:
            text = str(path_value or "").strip().replace("\\", "/")
            for suffix in (".py", ".ts", ".tsx", ".js", ".jsx", ".go", ".sol"):
                if text.endswith(suffix):
                    return text[: -len(suffix)]
            return text

        def add_path_keys(candidate_path: str, *, source_path: str = normalized_path) -> None:
            without = _remove_source_suffix(candidate_path)
            stem = without.rsplit("/", 1)[-1]
            for key in (without, stem, f"{without}/index"):
                normalized_key = str(key or "").strip().lstrip("./")
                if not normalized_key:
                    continue
                path_style_to_paths.setdefault(normalized_key, set()).add(source_path)

        add_path_keys(normalized_path)
        if normalized_path.startswith("node_modules/"):
            add_path_keys(normalized_path[len("node_modules/") :])
        if normalized_path.startswith("lib/"):
            without = _remove_source_suffix(normalized_path)
            parts = [part for part in without.split("/") if part]
            if len(parts) >= 3:
                pkg = parts[1]
                add_path_keys("/".join(parts[1:]))
                if len(parts) >= 4 and parts[2] in {"src", "contracts"}:
                    add_path_keys("/".join([pkg, *parts[3:]]))

    reverse_imports: dict[str, set[str]] = {}
    for source_path, entry in normalized_entries.items():
        imports = entry.get("imports", [])
        if not isinstance(imports, list):
            continue
        for item in imports:
            if not isinstance(item, dict):
                continue
            module_name = str(item.get("module") or "").strip().lstrip(".")
            if not module_name:
                continue
            for target_path in _resolve_imported_paths(
                source_path=source_path,
                module_name=module_name,
                module_to_paths=module_to_paths,
                path_style_to_paths=path_style_to_paths,
            ):
                if target_path == source_path:
                    continue
                reverse_imports.setdefault(target_path, set()).add(source_path)

    discovered: list[str] = []
    discovered_set: set[str] = set()
    frontier = {path for path in ordered_seeds if path in reverse_imports}
    for _depth in range(max_depth):
        if not frontier:
            break
        next_frontier: set[str] = set()
        for target in sorted(frontier):
            for dependent in sorted(reverse_imports.get(target, set())):
                if dependent in seen_seed or dependent in discovered_set:
                    continue
                discovered.append(dependent)
                discovered_set.add(dependent)
                next_frontier.add(dependent)
                if len(discovered) >= max_extra:
                    break
            if len(discovered) >= max_extra:
                break
        frontier = next_frontier
        if len(discovered) >= max_extra:
            break

    return [*ordered_seeds, *discovered], len(discovered)


def _sync_cache_metadata_if_needed(
    *,
    cache: dict[str, Any],
    cache_path: str | Path,
    aceignore_state: dict[str, Any],
    current_sha: str | None,
) -> dict[str, Any]:
    updated = False
    if not _aceignore_state_matches(cache=cache, current=aceignore_state):
        cache["aceignore"] = dict(aceignore_state)
        updated = True
    if (
        current_sha is not None
        and str(cache.get("git_head_sha") or "").strip().lower() != current_sha
    ):
        cache["git_head_sha"] = current_sha
        updated = True
    if updated:
        save_index_cache(payload=cache, cache_path=cache_path)
    return cache


def build_or_refresh_index(
    *,
    root_dir: str | Path,
    cache_path: str | Path,
    languages: Iterable[str] | None,
    incremental: bool,
) -> tuple[dict[str, Any], dict[str, Any]]:
    current_sha = _get_git_head_sha(root_dir=root_dir)
    aceignore_state = _current_aceignore_state(root_dir=root_dir)
    cache = load_index_cache(
        cache_path=cache_path,
        root_dir=root_dir,
        languages=languages,
        current_sha=current_sha,
    )
    stale_cache_reused = False
    changed_files_detected: list[str] | None = None
    if cache is None and incremental:
        stale_cache = load_index_cache(
            cache_path=cache_path,
            root_dir=root_dir,
            languages=languages,
            current_sha=current_sha,
            allow_sha_mismatch=True,
        )
        stale_sha = (
            str(stale_cache.get("git_head_sha") or "").strip().lower()
            if isinstance(stale_cache, dict)
            else ""
        )
        history_changed_files = (
            detect_changed_files_between_git_refs(
                root_dir=root_dir,
                base_sha=stale_sha,
                head_sha=current_sha or "",
            )
            if stale_cache is not None
            and current_sha is not None
            and _is_hex_sha(stale_sha)
            and stale_sha != current_sha
            else None
        )
        if stale_cache is not None and history_changed_files is not None:
            cache = stale_cache
            stale_cache_reused = True
            changed_files_detected = _merge_changed_files(
                history_changed_files,
                detect_changed_files_from_git(root_dir=root_dir),
            )

    if cache is None:
        payload = build_index(root_dir, languages=languages)
        payload["aceignore"] = dict(aceignore_state)
        if current_sha is not None:
            payload["git_head_sha"] = current_sha
        save_index_cache(payload=payload, cache_path=cache_path)
        return payload, {
            "cache_hit": False,
            "mode": "full_build",
            "changed_files": 0,
            "reason": "cache_missing",
        }

    if not incremental:
        return cache, {"cache_hit": True, "mode": "cache_only", "changed_files": 0}

    if changed_files_detected is None:
        changed_files_detected = detect_changed_files_from_git(root_dir=root_dir)
    # Set by the detection above: a missing git, a non-git tree, or a failing
    # `git status` means untracked changes were never observable. Say so instead
    # of returning a clean-looking cache_only result.
    untracked_issue = git_status_untracked_issue(root_dir=root_dir)

    # Removing or renaming an untracked file leaves no `git status` row at all
    # (git never versioned the old path), so a changed-file merge cannot see the
    # loss and the stale entry keeps matching queries. An existence check is the
    # only available signal, and it must run on every incremental pass of a git
    # worktree -- the same condition the changed-file detection depends on.
    index_files_existing = cache.get("files")
    # A cache written before the size ceiling existed (or a lowered ceiling)
    # still holds entries above the limit. Evict them, otherwise a refresh keeps
    # serving a file that `build_index` would refuse to parse, and the two paths
    # disagree about what the index contains.
    max_file_bytes = index_max_file_bytes()
    oversized_cached = (
        [
            key
            for key, entry in index_files_existing.items()
            if isinstance(entry, dict)
            and int(entry.get("size_bytes") or 0) > max_file_bytes
        ]
        if max_file_bytes > 0 and isinstance(index_files_existing, dict)
        else []
    )
    if oversized_cached:
        cache = update_index(cache, root_dir, oversized_cached, languages=languages)
        save_index_cache(payload=cache, cache_path=cache_path)
        return cache, _attach_refresh_details(
            {
                "cache_hit": True,
                "mode": "incremental_update",
                "changed_files": 0,
                "changed_files_detected": len(changed_files_detected),
                "reason": "oversized_files_evicted",
                "skipped_oversized": summarize_skipped_oversized(
                    (key, int((index_files_existing or {}).get(key, {}).get("size_bytes") or 0))
                    for key in oversized_cached
                ),
            },
            oversized_cached,
            untracked_issue,
        )
    pruned_files: list[str] = []
    if _resolve_git_dir(root=Path(root_dir)) is not None:
        pruned_files = _prune_missing_index_entries(
            root_dir=Path(root_dir).resolve(),
            index_files=index_files_existing
            if isinstance(index_files_existing, dict)
            else {},
        )
    if pruned_files:
        cache = finalize_index_payload(cache)
        cache["aceignore"] = dict(aceignore_state)
        if current_sha is not None:
            cache["git_head_sha"] = current_sha
        save_index_cache(payload=cache, cache_path=cache_path)

    if not changed_files_detected:
        if stale_cache_reused:
            cache = _sync_cache_metadata_if_needed(
                cache=cache,
                cache_path=cache_path,
                aceignore_state=aceignore_state,
                current_sha=current_sha,
            )
        return cache, _attach_refresh_details(
            {"cache_hit": True, "mode": "cache_only", "changed_files": 0},
            pruned_files,
            untracked_issue,
        )

    if any(_is_ignore_state_path(str(item or "")) for item in changed_files_detected):
        if _aceignore_state_changed(cache=cache, root_dir=root_dir):
            payload = build_index(root_dir, languages=languages)
            payload["aceignore"] = dict(aceignore_state)
            if current_sha is not None:
                payload["git_head_sha"] = current_sha
            save_index_cache(payload=payload, cache_path=cache_path)
            return payload, {
                "cache_hit": True,
                "mode": "full_build",
                "changed_files": 0,
                "changed_files_detected": len(changed_files_detected),
                "reason": "aceignore_changed",
            }
        changed_files_detected = [
            item
            for item in changed_files_detected
            if not _is_ignore_state_path(str(item or ""))
        ]
        if not changed_files_detected:
            cache = _sync_cache_metadata_if_needed(
                cache=cache,
                cache_path=cache_path,
                aceignore_state=aceignore_state,
                current_sha=current_sha,
            )
            return cache, _attach_refresh_details(
                {
                    "cache_hit": True,
                    "mode": "cache_only",
                    "changed_files": 0,
                    "changed_files_detected": 1,
                    "reason": "aceignore_unchanged",
                },
                pruned_files,
                untracked_issue,
            )

    changed_files_index = _filter_index_changed_files(
        changed_files=changed_files_detected, languages=languages
    )
    if not changed_files_index:
        cache = _sync_cache_metadata_if_needed(
            cache=cache,
            cache_path=cache_path,
            aceignore_state=aceignore_state,
            current_sha=current_sha,
        )
        return cache, _attach_refresh_details(
            {
                "cache_hit": True,
                "mode": "cache_only",
                "changed_files": 0,
                "changed_files_detected": len(changed_files_detected),
                "reason": "non_indexable_changes",
            },
            pruned_files,
            untracked_issue,
        )

    index_files = cache.get("files", {}) if isinstance(cache.get("files"), dict) else {}
    effective_changed_files = _filter_effective_index_changes(
        root_dir=Path(root_dir).resolve(),
        changed_files=changed_files_index,
        index_files=index_files,
    )
    if not effective_changed_files:
        cache = _sync_cache_metadata_if_needed(
            cache=cache,
            cache_path=cache_path,
            aceignore_state=aceignore_state,
            current_sha=current_sha,
        )
        return cache, _attach_refresh_details(
            {
                "cache_hit": True,
                "mode": "cache_only",
                "changed_files": 0,
                "changed_files_detected": len(changed_files_detected),
                "reason": "worktree_dirty_no_effective_changes",
            },
            pruned_files,
            untracked_issue,
        )
    expanded_changed_files, reverse_added = expand_changed_files_with_reverse_dependencies(
        changed_files=effective_changed_files,
        index_files=index_files,
        max_depth=_reverse_dep_depth(),
        max_extra=_reverse_dep_max_extra(),
    )

    pre_indexed_paths = set(index_files.keys())
    pruned_set = set(pruned_files)
    # A path can appear in the changed set for several reasons at once (a rename
    # row lists old and new, a tracked delete is reported and then pruned here).
    # Count each path at most once and never as "added" when it was just pruned.
    added_files: list[str] = []
    seen_added: set[str] = set()
    for path in expanded_changed_files:
        if path in pre_indexed_paths or path in pruned_set or path in seen_added:
            continue
        seen_added.add(path)
        added_files.append(path)

    refreshed = update_index(
        cache,
        root_dir,
        expanded_changed_files,
        languages=languages,
    )
    refreshed["aceignore"] = dict(aceignore_state)
    if current_sha is not None:
        refreshed["git_head_sha"] = current_sha
    save_index_cache(payload=refreshed, cache_path=cache_path)
    info: dict[str, Any] = {
        "cache_hit": True,
        "mode": "incremental_update",
        "changed_files": len(expanded_changed_files),
    }
    refreshed_files = refreshed.get("files")
    if isinstance(refreshed_files, dict):
        # A changed path that the size ceiling refused (or that failed to parse)
        # never lands in the index, so it must not be reported as added.
        added_files = [path for path in added_files if path in refreshed_files]
    if added_files:
        info["added_files"] = len(added_files)
    skipped_oversized = refreshed.get("skipped_oversized")
    if isinstance(skipped_oversized, dict) and int(skipped_oversized.get("count") or 0):
        # Counted next to added/pruned and printed by the CLI summary: a file the
        # ceiling refuses is a visible fact, not a silent gap.
        info["skipped_oversized"] = skipped_oversized
    if stale_cache_reused:
        info["sha_bridge"] = True
    if reverse_added > 0:
        info["changed_files_detected"] = len(changed_files_detected)
        info["reverse_dependencies_added"] = int(reverse_added)
    return refreshed, _attach_refresh_details(info, pruned_files, untracked_issue)


__all__ = [
    "build_or_refresh_index",
    "detect_changed_files_between_git_refs",
    "detect_changed_files_from_git",
    "expand_changed_files_with_reverse_dependencies",
    "git_status_untracked_issue",
    "load_index_cache",
    "save_index_cache",
    "untracked_visibility_warning",
]
