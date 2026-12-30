"""Phase B2: tree-sitter string literal extraction.

``precision_at_k`` exists in summaries.py only as a dict-key string literal.
The index now carries ``literals`` so the content channel can see it without
pulling whole function bodies into the index.
"""

from __future__ import annotations

from pathlib import Path

from ace_lite.parsers.treesitter_engine import TreeSitterEngine


def _parse_python(tmp_path: Path) -> dict:
    source = tmp_path / "sample.py"
    source.write_text(
        "\n".join(
            [
                '"""Module docs are comments, not literals."""',
                "def summary(case):",
                '    return {"precision_at_k": case.get("precision_at_k", 0.0)}',
                "",
                "def meta():",
                '    return {"noise_rate": 0.1, "empty": "", "short": "ab", "num": "123"}',
                "",
                "def repeated():",
                '    return ["precision_at_k", "precision_at_k", "x" * 3]',
            ]
        ),
        encoding="utf-8",
    )
    engine = TreeSitterEngine(["python"])
    entry = engine.parse_file(source, tmp_path)
    assert entry is not None
    return entry


def test_python_literals_are_indexed(tmp_path: Path) -> None:
    entry = _parse_python(tmp_path)
    literals = entry.get("literals") or []
    assert "precision_at_k" in literals
    assert "noise_rate" in literals


def test_literals_skip_short_pure_numeric_and_empty(tmp_path: Path) -> None:
    literals = set(_parse_python(tmp_path).get("literals") or [])
    assert "ab" not in literals
    assert "123" not in literals
    assert "" not in literals


def test_literals_are_deduped(tmp_path: Path) -> None:
    literals = _parse_python(tmp_path).get("literals") or []
    assert literals.count("precision_at_k") == 1
