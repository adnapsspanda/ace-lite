from __future__ import annotations

import os
from collections.abc import Iterable
from datetime import datetime, timezone
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath
from typing import Any

from ace_lite.chunk_cache_contract import build_chunk_cache_contract
from ace_lite.parsers.languages import (
    detect_language,
    normalize_languages,
    supported_extensions,
)
from ace_lite.parsers.treesitter_engine import TreeSitterEngine

DEFAULT_EXCLUDE_DIRS: set[str] = {
    ".git",
    ".hg",
    ".svn",
    ".venv",
    "venv",
    "__pycache__",
    ".mypy_cache",
    ".pytest_cache",
    "build",
    "dist",
    ".idea",
    ".vscode",
    "node_modules",
    "artifacts",
}

ACEIGNORE_FILENAME = ".aceignore"

# Parsing cost grows worse than linearly with file size: one 14.6 MB generated
# .py file pushed a refresh to 16.7 s and 1.41 GB peak RSS (97x amplification),
# which would OOM a normal machine on a 50 MB file. A 5 MB ceiling keeps every
# realistic hand-written or generated source file while refusing the pathological
# ones; `ACE_LITE_INDEX_MAX_FILE_BYTES=0` restores the old unlimited behaviour.
INDEX_MAX_FILE_BYTES_ENV = "ACE_LITE_INDEX_MAX_FILE_BYTES"
DEFAULT_INDEX_MAX_FILE_BYTES = 5 * 1024 * 1024
# How many refused paths the payload keeps verbatim; the rest are only counted so
# a repository full of generated files cannot inflate the index payload.
SKIPPED_OVERSIZED_SAMPLE_LIMIT = 10

# Ignore files consulted in order, lowest priority first. `.aceignore` deliberately
# wins over `.gitignore`: the repository-specific file is the escape hatch, so it
# must be able to re-include something git ignores (`!path/`) without the user
# having to duplicate the entire `.gitignore`.
IGNORE_FILENAMES: tuple[str, ...] = (".gitignore", ACEIGNORE_FILENAME)


def classify_tier(*, path: str, language: str) -> str:
    """Classify a source file as first-party or dependency."""
    normalized = str(path or "").strip().replace("\\", "/").lstrip("./")
    if normalized.startswith("node_modules/"):
        return "dependency"
    if (
        str(language or "").strip().lower() == "solidity"
        and normalized.startswith("lib/")
    ):
        return "dependency"
    return "first_party"


def _default_exclude_dirs(*, enabled_languages: tuple[str, ...]) -> set[str]:
    excluded = set(DEFAULT_EXCLUDE_DIRS)
    # Solidity projects commonly vendor dependency contracts under node_modules/.
    # We keep dependency code available for deep repo analysis, but later gate
    # collection inside node_modules to `.sol` only (see `_iter_source_files`).
    if "solidity" in set(enabled_languages):
        excluded.discard("node_modules")
    return excluded


def discover_source_files(
    root_dir: str | Path,
    *,
    include_globs: Iterable[str] | None = None,
    exclude_dirs: Iterable[str] | None = None,
    languages: Iterable[str] | None = None,
) -> tuple[Path, tuple[str, ...], list[Path]]:
    """Discover indexable source files under ``root_dir`` deterministically.

    Returns:
        (root_path, enabled_languages, files)

    The returned file list is sorted by repo-relative POSIX path so that callers
    can safely checkpoint/resume work while preserving deterministic ordering.
    """

    root_path = _validate_root_dir(root_dir)
    enabled_languages = normalize_languages(
        tuple(languages) if languages is not None else None
    )
    suffixes = supported_extensions(enabled_languages)
    aceignore_patterns = _load_ignore_patterns(root_path=root_path)

    excluded = _default_exclude_dirs(enabled_languages=enabled_languages)
    if exclude_dirs:
        excluded.update(str(item) for item in exclude_dirs)

    files = _iter_source_files(
        root_path=root_path,
        include_globs=include_globs,
        excluded_dirs=excluded,
        suffixes=suffixes,
        aceignore_patterns=aceignore_patterns,
    )
    return root_path, enabled_languages, files


def index_max_file_bytes() -> int:
    """Per-file indexing ceiling in bytes (0 disables the ceiling)."""

    raw = str(os.environ.get(INDEX_MAX_FILE_BYTES_ENV, "") or "").strip()
    if not raw:
        return DEFAULT_INDEX_MAX_FILE_BYTES
    try:
        value = int(float(raw))
    except ValueError:
        return DEFAULT_INDEX_MAX_FILE_BYTES
    return value if value > 0 else 0


def summarize_skipped_oversized(entries: Iterable[tuple[str, int]]) -> dict[str, Any]:
    """Turn refused (path, size) pairs into a bounded, machine-readable summary."""

    count = 0
    total_bytes = 0
    paths: list[str] = []
    for path, size_bytes in entries:
        count += 1
        total_bytes += max(int(size_bytes or 0), 0)
        if len(paths) < SKIPPED_OVERSIZED_SAMPLE_LIMIT:
            paths.append(str(path))
    return {
        "count": count,
        "bytes": total_bytes,
        "paths": paths,
        "paths_truncated": count > len(paths),
    }


def _oversized_source_file_size(*, path: Path, max_bytes: int) -> int | None:
    """Return the file size when the ceiling refuses it, else ``None``."""

    if max_bytes <= 0:
        return None
    try:
        size_bytes = int(path.stat().st_size)
    except OSError:
        return None
    return size_bytes if size_bytes > max_bytes else None


def build_index(
    root_dir: str | Path,
    include_globs: Iterable[str] | None = None,
    exclude_dirs: Iterable[str] | None = None,
    languages: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Build a full source index for supported languages under ``root_dir``."""
    root_path, enabled_languages, file_paths = discover_source_files(
        root_dir,
        include_globs=include_globs,
        exclude_dirs=exclude_dirs,
        languages=languages,
    )
    engine = TreeSitterEngine(enabled_languages)
    files: dict[str, dict[str, Any]] = {}
    max_file_bytes = index_max_file_bytes()
    refused: list[tuple[str, int]] = []

    for file_path in file_paths:
        oversized = _oversized_source_file_size(
            path=Path(file_path), max_bytes=max_file_bytes
        )
        if oversized is not None:
            refused.append((Path(file_path).relative_to(root_path).as_posix(), oversized))
            continue
        entry = engine.parse_file(file_path, root_path)
        if entry is None:
            continue
        entry["tier"] = classify_tier(
            path=str(entry.get("path") or ""),
            language=str(entry.get("language") or ""),
        )
        files[entry["path"]] = entry

    return finalize_index_payload(
        {
            "root_dir": str(root_path),
            "files": files,
            "parser": {
                "engine": "tree-sitter",
                "version": engine.parser_version,
            },
            "configured_languages": list(enabled_languages),
            "max_file_bytes": max_file_bytes,
            "skipped_oversized": summarize_skipped_oversized(refused),
        }
    )


def update_index(
    existing_index: dict[str, Any],
    root_dir: str | Path,
    changed_files: Iterable[str | Path],
    languages: Iterable[str] | None = None,
) -> dict[str, Any]:
    """Apply incremental updates for changed files."""
    root_path = _validate_root_dir(root_dir)
    enabled_languages = normalize_languages(
        tuple(languages) if languages is not None else None
    )
    excluded_dirs = _default_exclude_dirs(enabled_languages=enabled_languages)
    suffixes = supported_extensions(enabled_languages)
    aceignore_patterns = _load_ignore_patterns(root_path=root_path)
    max_file_bytes = index_max_file_bytes()
    refused: list[tuple[str, int]] = []

    engine = TreeSitterEngine(enabled_languages)
    # Shallow copy: top-level dict + "files" dict are new objects.
    # Individual file entries are shared references with existing_index,
    # which is safe because update_index only replaces entries at the key
    # level (never mutates an existing entry in-place).
    index = dict(existing_index or {})
    index["files"] = dict(index.get("files") or {})
    index["root_dir"] = str(root_path)
    index["parser"] = {
        "engine": "tree-sitter",
        "version": engine.parser_version,
    }
    index["configured_languages"] = list(enabled_languages)

    files = index.get("files")
    if not isinstance(files, dict):
        files = {}
        index["files"] = files

    for changed_file in changed_files:
        relative_path = _normalize_changed_path(changed_file, root_path)
        if relative_path is None:
            continue

        if any(part in excluded_dirs for part in relative_path.parts[:-1]):
            files.pop(relative_path.as_posix(), None)
            continue

        key = relative_path.as_posix()
        if aceignore_patterns and _is_aceignored(
            relative_posix_path=key,
            patterns=aceignore_patterns,
        ):
            files.pop(key, None)
            continue
        absolute_path = root_path / relative_path
        language = detect_language(relative_path)
        in_node_modules = "node_modules" in relative_path.parts[:-1]
        effective_suffixes = {".sol"} if in_node_modules and ".sol" in suffixes else suffixes

        if (
            not absolute_path.exists()
            or not absolute_path.is_file()
            or absolute_path.suffix.lower() not in effective_suffixes
            or language is None
        ):
            files.pop(key, None)
            continue

        oversized = _oversized_source_file_size(
            path=absolute_path, max_bytes=max_file_bytes
        )
        if oversized is not None:
            # Same ceiling as the full build, so a refresh cannot slip a file in
            # that `build_index` would refuse.
            files.pop(key, None)
            refused.append((key, oversized))
            continue

        fingerprint = _file_fingerprint(path=absolute_path)
        cached_entry = files.get(key)
        if fingerprint is not None and isinstance(cached_entry, dict):
            try:
                cached_mtime_ns = int(cached_entry.get("mtime_ns", -1) or -1)
                cached_size_bytes = int(cached_entry.get("size_bytes", -1) or -1)
            except (TypeError, ValueError):
                cached_mtime_ns = -1
                cached_size_bytes = -1
            if cached_mtime_ns == fingerprint[0] and cached_size_bytes == fingerprint[1]:
                continue

        entry = engine.parse_file(absolute_path, root_path)
        if entry is None:
            files.pop(key, None)
            continue

        entry["tier"] = classify_tier(
            path=key,
            language=str(entry.get("language") or ""),
        )
        files[key] = entry

    index["max_file_bytes"] = max_file_bytes
    index["skipped_oversized"] = summarize_skipped_oversized(refused)
    return finalize_index_payload(index)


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


def _validate_root_dir(root_dir: str | Path) -> Path:
    root_path = Path(root_dir).resolve()
    if not root_path.exists() or not root_path.is_dir():
        raise ValueError(f"root_dir must be an existing directory: {root_dir}")
    return root_path


def _iter_source_files(
    *,
    root_path: Path,
    include_globs: Iterable[str] | None,
    excluded_dirs: set[str],
    suffixes: set[str],
    aceignore_patterns: list[str],
) -> list[Path]:
    if include_globs:
        candidates: set[Path] = set()
        for pattern in include_globs:
            for path in root_path.glob(pattern):
                candidates.add(path)

        collected: list[Path] = []
        for path in candidates:
            if not path.is_file():
                continue
            if path.suffix.lower() not in suffixes:
                continue

            resolved = path.resolve()
            try:
                parent_parts = resolved.relative_to(root_path).parts[:-1]
            except ValueError:
                continue

            if any(part in excluded_dirs for part in parent_parts):
                continue

            relative = resolved.relative_to(root_path).as_posix()
            if aceignore_patterns and _is_aceignored(
                relative_posix_path=relative,
                patterns=aceignore_patterns,
            ):
                continue
            collected.append(resolved)

        collected.sort(key=lambda value: value.relative_to(root_path).as_posix())
        return collected

    collected = []
    for current_root, dir_names, file_names in os.walk(root_path, topdown=True):
        dir_names[:] = [name for name in dir_names if name not in excluded_dirs]
        base_path = Path(current_root)
        try:
            rel_parts = base_path.relative_to(root_path).parts
        except ValueError:
            rel_parts = ()
        in_node_modules = "node_modules" in rel_parts
        effective_suffixes = {".sol"} if in_node_modules and ".sol" in suffixes else suffixes

        for file_name in file_names:
            candidate = base_path / file_name
            if candidate.suffix.lower() not in effective_suffixes:
                continue

            resolved = candidate.resolve()
            try:
                relative = resolved.relative_to(root_path).as_posix()
            except ValueError:
                continue

            if aceignore_patterns and _is_aceignored(
                relative_posix_path=relative,
                patterns=aceignore_patterns,
            ):
                continue
            collected.append(resolved)

    collected.sort(key=lambda value: value.relative_to(root_path).as_posix())
    return collected


def _load_ignore_patterns(*, root_path: Path) -> list[str]:
    """Collect ignore patterns from ``.gitignore`` and ``.aceignore``.

    Reading ``.gitignore`` is what almost every comparable tool does, and it stops
    the user from copying paths they already declared for git into a second file
    just to keep generated output out of the index. ``.aceignore`` is applied last
    so it can re-include paths with ``!``.
    """

    patterns: list[str] = []
    for filename in IGNORE_FILENAMES:
        path = root_path / filename
        if not path.exists() or not path.is_file():
            continue

        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue

        for line in text.splitlines():
            raw = str(line or "").strip()
            if not raw or raw.startswith("#"):
                continue
            normalized = raw.replace("\\", "/")
            if normalized and normalized not in patterns:
                patterns.append(normalized)
    return patterns


# Backwards-compatible alias: callers and tests still refer to the old name.
_load_aceignore_patterns = _load_ignore_patterns


def _aceignore_match(*, relative_posix_path: str, pattern: str) -> bool:
    normalized_path = str(relative_posix_path or "").strip().replace("\\", "/")
    while normalized_path.startswith("./"):
        normalized_path = normalized_path[2:]
    if not normalized_path:
        return False

    normalized_pattern = str(pattern or "").strip().replace("\\", "/")
    while normalized_pattern.startswith("./"):
        normalized_pattern = normalized_pattern[2:]
    while normalized_pattern.startswith("/"):
        normalized_pattern = normalized_pattern[1:]
    if not normalized_pattern:
        return False

    if normalized_pattern.endswith("/"):
        prefix = normalized_pattern.rstrip("/")
        if not prefix:
            return False
        return normalized_path == prefix or normalized_path.startswith(prefix + "/")

    if "/" in normalized_pattern:
        return fnmatchcase(normalized_path, normalized_pattern)

    name = PurePosixPath(normalized_path).name
    return fnmatchcase(name, normalized_pattern)


def _is_aceignored(*, relative_posix_path: str, patterns: list[str]) -> bool:
    ignored = False
    for raw in patterns:
        candidate = str(raw or "").strip()
        if not candidate or candidate.startswith("#"):
            continue
        negated = candidate.startswith("!")
        if negated:
            candidate = candidate[1:].strip()
        if not candidate:
            continue
        if _aceignore_match(relative_posix_path=relative_posix_path, pattern=candidate):
            ignored = not negated
    return ignored


def _normalize_changed_path(changed_file: str | Path, root_path: Path) -> Path | None:
    candidate = Path(changed_file)
    if not candidate.is_absolute():
        candidate = root_path / candidate

    try:
        return candidate.resolve().relative_to(root_path)
    except (OSError, ValueError):
        return None


def _finalize_index(index: dict[str, Any]) -> dict[str, Any]:
    files = index.get("files")
    if not isinstance(files, dict):
        files = {}
        index["files"] = files

    for entry in files.values():
        if not isinstance(entry, dict):
            continue
        references = entry.get("references")
        if not isinstance(references, list):
            entry["references"] = []

    languages: set[str] = set()
    for entry in files.values():
        if not isinstance(entry, dict):
            continue
        language = entry.get("language")
        if isinstance(language, str) and language:
            languages.add(language)
    languages_covered = sorted(languages)

    index["file_count"] = len(files)
    index["languages_covered"] = languages_covered
    index["chunk_cache_contract"] = build_chunk_cache_contract(files)
    index["indexed_at"] = datetime.now(timezone.utc).isoformat()

    # A file whose parser failed keeps an entry (so retrieval can still match on
    # path/module) but carries no symbols. That used to be invisible: the index
    # reported a healthy file_count while every symbol list was empty. Aggregate
    # the failures so a silently degraded parse surface is observable.
    parse_errors: dict[str, int] = {}
    for entry in files.values():
        if not isinstance(entry, dict):
            continue
        reason = str(entry.get("parse_error") or "").strip()
        if reason:
            parse_errors[reason] = parse_errors.get(reason, 0) + 1
    index["parse_error_count"] = sum(parse_errors.values())
    index["parse_errors"] = dict(sorted(parse_errors.items(), key=lambda kv: (-kv[1], kv[0])))
    return index


def finalize_index_payload(index: dict[str, Any]) -> dict[str, Any]:
    """Finalize a distilled index payload with derived metadata fields."""

    return _finalize_index(index)


__all__ = [
    "build_index",
    "discover_source_files",
    "finalize_index_payload",
    "index_max_file_bytes",
    "summarize_skipped_oversized",
    "update_index",
]
