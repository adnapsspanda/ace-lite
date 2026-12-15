"""Regression guards for tree-sitter parser resolution.

Two independent failures motivated these tests:

1. The parser cache directory was resolved lazily from %LOCALAPPDATA% / $HOME on
   first use. Any code that rewrote ``os.environ`` in-process before that first
   use -- ``CliRunner(env={"HOME": tmp})`` is the common shape -- broke the
   lookup, and the breakage was sticky. Every file then parsed to zero symbols
   while the index still reported a healthy ``file_count``.

2. ``_resolve_parser`` cached failures permanently, so one transient error
   disabled a language for the rest of the process and nothing ever said so.

The tests below pin the behaviour, not the implementation: a stable cache dir
that survives environment rewrites, and a non-silent, non-sticky failure path.
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from ace_lite.parsers import treesitter_engine
from ace_lite.parsers.treesitter_engine import TreeSitterEngine


def test_parser_cache_dir_is_pinned_at_import_time() -> None:
    """The module resolves a cache dir eagerly, so later env rewrites cannot move it."""

    assert treesitter_engine._PINNED_PARSER_CACHE_DIR

    pinned = treesitter_engine._PINNED_PARSER_CACHE_DIR
    saved = dict(os.environ)
    try:
        os.environ["HOME"] = "/nonexistent-home-for-test"
        os.environ["USERPROFILE"] = "/nonexistent-home-for-test"
        os.environ.pop("LOCALAPPDATA", None)
        assert treesitter_engine._pin_parser_cache_dir() == pinned
    finally:
        os.environ.clear()
        os.environ.update(saved)

    assert treesitter_engine._pin_parser_cache_dir() == pinned


def test_parser_still_resolves_after_home_is_redirected() -> None:
    """Redirecting HOME must not poison parser resolution for the rest of the process.

    The engine's per-instance parser cache would otherwise hide the bug whenever a
    previous test already resolved this language, so the cache is cleared first and
    a language is used that no other test in the suite touches.
    """

    if treesitter_engine.get_parser is None:  # pragma: no cover - optional dependency
        pytest.skip("tree-sitter-language-pack is not installed")

    language = "lua"
    engine = TreeSitterEngine([language])
    engine._parsers.clear()

    # Redirect BEFORE the first resolution, mimicking CliRunner(env={"HOME": tmp}).
    saved = dict(os.environ)
    try:
        os.environ["HOME"] = "/nonexistent-home-for-test"
        os.environ["USERPROFILE"] = "/nonexistent-home-for-test"
        os.environ.pop("LOCALAPPDATA", None)
        parser = engine._resolve_parser(language)
        recorded_error = treesitter_engine.get_last_parser_error()
    finally:
        os.environ.clear()
        os.environ.update(saved)

    assert parser is not None, (
        "parser resolution broke after HOME was redirected; the cache dir must be "
        f"pinned before any environment mutation (recorded error: {recorded_error!r})"
    )


def test_parser_resolution_failure_is_recorded_not_cached(monkeypatch: pytest.MonkeyPatch) -> None:
    """A failing parser lookup must be observable and must not disable the language."""

    calls: list[str] = []
    real_parser = object()

    def flaky_get_parser(language: str) -> object:
        calls.append(language)
        if len(calls) == 1:
            raise RuntimeError("simulated transient download failure")
        return real_parser

    monkeypatch.setattr(treesitter_engine, "get_parser", flaky_get_parser)
    monkeypatch.setattr(treesitter_engine, "_LAST_PARSER_ERROR", "")

    engine = TreeSitterEngine(["python"])
    assert engine._resolve_parser("python") is None
    assert "simulated transient download failure" in treesitter_engine.get_last_parser_error()

    # Second attempt must retry rather than reuse a cached failure.
    assert engine._resolve_parser("python") is real_parser
    assert treesitter_engine.get_last_parser_error() == ""
    assert calls == ["python", "python"]


def test_index_reports_parse_errors(tmp_path: Path) -> None:
    """A parse failure must surface in the index payload instead of hiding in entries."""

    from ace_lite.indexer import build_index

    (tmp_path / "pkg").mkdir(parents=True, exist_ok=True)
    (tmp_path / "pkg" / "mod.py").write_text("class Greeter:\n    pass\n", encoding="utf-8")

    index = build_index(tmp_path, languages=["python"])

    assert "parse_error_count" in index
    assert "parse_errors" in index
    assert isinstance(index["parse_errors"], dict)
    assert index["parse_error_count"] == sum(index["parse_errors"].values())


def test_installed_language_pack_exposes_get_parser() -> None:
    """The runtime dependency must stay on the 1.x API surface.

    ``tree-sitter-language-pack`` 2.x removed ``get_parser`` (it now exposes a
    ``Pack`` interface). The engine imports ``get_parser`` and falls back to
    ``None`` when the import fails, which silently degrades every index to zero
    symbols instead of raising. An unbounded ``>=0.13.0`` requirement let CI
    install 2.2.0 while local dev stayed on 1.27.4, so the suite passed locally
    and failed 28 tests on the runner.

    This guard fails loudly if a future dependency range lets 2.x back in.
    """

    import importlib.metadata as metadata

    version = metadata.version("tree-sitter-language-pack")
    major = int(version.split(".")[0])
    assert major < 2, (
        f"tree-sitter-language-pack {version} is a 2.x release without get_parser; "
        "pin the dependency below 2.0 or port the engine to the new Pack API"
    )

    assert treesitter_engine.get_parser is not None, (
        "tree_sitter_language_pack.get_parser failed to import; the index would "
        "silently produce zero symbols for every file"
    )