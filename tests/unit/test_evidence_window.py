"""Regression tests for query-anchored evidence windows.

Blind-rev8 showed two independent defects in the retrieval proxy evidence:
the window was anchored to the file header (lines 1-10) even when the question
named a symbol declared much lower in the file, and the 2 KiB / 4 KiB budgets
produced nearly identical byte counts because only three fixed windows were
ever selected.  These tests pin both fixes so they cannot silently regress.
"""

from __future__ import annotations

from pathlib import Path

from ace_lite.evidence_window import (
    DEFAULT_MAX_FILES,
    build_evidence_block,
    extract_anchors,
    extract_terms,
    select_windows,
    trim_to_bytes,
)


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _header_bait_project(tmp_path: Path) -> Path:
    """Target symbol sits far below an import that also mentions it."""

    root = tmp_path / "snapshot"
    lines = [
        '"""Authentication helpers."""',
        "import os",
        "from auth.shared import validate_token",  # decoy import at the head
        "",
    ]
    lines.extend(f"# filler line {index}" for index in range(86))
    lines.extend(
        [
            "def validate_token(raw: str) -> bool:",
            '    """Validate a token and return its status."""',
            "    if not raw:",
            "        return False",
            "    return raw.startswith('tk_')",
            "",
            "",
            "def unrelated_helper() -> int:",
            "    return 1",
        ]
    )
    _write(root / "src" / "auth.py", "\n".join(lines))
    _write(
        root / "src" / "store.py",
        "# storage\n" + "\n".join(f"def store_{index}(): return {index}" for index in range(30)),
    )
    _write(
        root / "src" / "other.py",
        "# other\n" + "\n".join(f"def other_{index}(): return {index}" for index in range(30)),
    )
    return root


def _budget_project(tmp_path: Path) -> tuple[Path, list[str]]:
    root = tmp_path / "budget"
    _write(
        root / "src" / "auth.py",
        '"""auth"""\n'
        + "\n".join(f"# filler {index}" for index in range(100))
        + "\ndef validate_token(raw):\n    return bool(raw)\n",
    )
    candidates = ["src/auth.py"]
    for file_index in range(14):
        rel = f"src/module_{file_index}.py"
        candidates.append(rel)
        body = [f'"""module {file_index}"""']
        for function_index in range(50):
            body.append(f"def function_{file_index}_{function_index}(value):")
            body.append(f"    return value + {function_index}")
            body.append("")
        _write(root / rel, "\n".join(body))
    return root, candidates


def test_anchor_lands_on_declaration_not_file_header(tmp_path: Path) -> None:
    root = _header_bait_project(tmp_path)
    question = "where does `validate_token` validate a token"
    result = build_evidence_block(
        root=root,
        candidate_files=["src/auth.py", "src/store.py", "src/other.py"],
        question=question,
        max_block_bytes=2048,
    )

    first = result["files"][0]
    assert first["path"] == "src/auth.py"
    assert first["anchor"] == "validate_token"
    assert first["start_line"] > 80, "the evidence window must not be the header"
    assert first["anchor_line"] > 80
    assert first["start_line"] <= first["anchor_line"] <= first["end_line"]
    assert "def validate_token" in first["text"]
    assert "from auth.shared import validate_token" not in first["text"]
    # The decoy import must not become an "anchored" second window either.
    assert all(
        row["path"] != "src/auth.py" or row["anchor_line"] > 80
        for row in result["files"]
    )


def test_byte_budget_scales_2k_to_4k(tmp_path: Path) -> None:
    root, candidates = _budget_project(tmp_path)
    question = "where does `validate_token` validate a token"
    blocks = {
        budget: build_evidence_block(
            root=root,
            candidate_files=candidates,
            question=question,
            max_block_bytes=budget,
            max_files=0,
        )
        for budget in (2048, 4096)
    }

    small, large = blocks[2048], blocks[4096]
    assert small["bytes_used"] <= 2048
    assert large["bytes_used"] <= 4096
    assert small["used_ratio"] > 0.9
    assert large["used_ratio"] > 0.9
    assert large["bytes_used"] > small["bytes_used"] * 1.7
    assert large["window_count"] > small["window_count"]
    assert small["files"][0]["anchor_line"] > 80
    assert large["files"][0]["anchor_line"] > 80


def test_crowded_budget_keeps_necessary_files(tmp_path: Path) -> None:
    root = tmp_path
    noise = ["# index cache incremental refresh notes"]
    noise += ["index cache incremental refresh repeats here"] * 300
    _write(root / "docs" / "noise.md", "\n".join(noise))
    for symbol in ("alpha_symbol", "beta_symbol"):
        lines = ["# filler"] * 80
        lines += [f"def {symbol}() -> None:", "    return None"]
        lines += [f"    value_{index} = {index}" for index in range(120)]
        _write(root / "src" / f"{symbol}.py", "\n".join(lines))

    result = build_evidence_block(
        root=root,
        candidate_files=[
            "docs/noise.md",
            "src/alpha_symbol.py",
            "src/beta_symbol.py",
        ],
        question="where are `alpha_symbol` and `beta_symbol` defined",
        max_block_bytes=900,
        max_files=0,
        windows_per_file=4,
        context_windows_per_file=0,
        reserve_bytes=140,
        reserve_ranked_files=0,
    )

    assert result["bytes_used"] <= 900
    assert "def alpha_symbol" in result["block"]
    assert "def beta_symbol" in result["block"]
    paths = {row["path"] for row in result["files"]}
    assert {"src/alpha_symbol.py", "src/beta_symbol.py"} <= paths


def test_prose_question_uses_terms_not_line_one(tmp_path: Path) -> None:
    root = tmp_path / "terms"
    lines = ["# filler"] * 60
    lines.extend(
        [
            "",
            "## Index cache incremental refresh",
            "",
            "The index cache stores a content hash and refreshes only changed files.",
            "An incremental refresh reuses the previous index snapshot.",
            "",
        ]
    )
    _write(root / "docs" / "index-cache.md", "\n".join(lines))
    question = "how does the index cache incremental refresh work"
    terms = [name for name, _ in extract_terms(question)]
    assert {"index", "cache", "incremental"} <= set(terms)

    windows = select_windows(
        root=root,
        rel="docs/index-cache.md",
        anchors=extract_anchors(question),
        terms=terms,
        limit=1,
    )
    assert windows
    assert windows[0].start_line > 40
    assert "Index cache incremental refresh" in windows[0].text


def test_budget_trim_keeps_anchor_in_long_section(tmp_path: Path) -> None:
    root = tmp_path
    lines = ["# filler header"] * 120
    lines += ["", "def target_symbol() -> None:", '    """Anchor sits here."""']
    lines += [f"    value_{index} = {index}" for index in range(300)]
    _write(root / "src" / "module.py", "\n".join(lines))

    result = build_evidence_block(
        root=root,
        candidate_files=["src/module.py"],
        question="where is `target_symbol` defined",
        max_block_bytes=600,
        max_files=0,
    )
    assert result["files"]
    assert "target_symbol" in result["block"]
    assert result["files"][0]["start_line"] <= 122 <= result["files"][0]["end_line"]


def test_row_metadata_matches_trimmed_output(tmp_path: Path) -> None:
    root = tmp_path
    lines = ["# filler header"] * 140
    lines += ["", "def target_symbol() -> None:", "    return None"]
    lines += [f"    value_{index} = {index}" for index in range(200)]
    _write(root / "src" / "module.py", "\n".join(lines))
    for index in range(4):
        _write(
            root / "src" / f"noise_{index}.py",
            "\n".join(f"def noise_{index}_{line}(): return {line}" for line in range(80)),
        )

    result = build_evidence_block(
        root=root,
        candidate_files=["src/module.py"] + [f"src/noise_{index}.py" for index in range(4)],
        question="where is `target_symbol` defined",
        max_block_bytes=360,
        max_files=0,
        reserve_bytes=80,
        reserve_ranked_files=0,
        windows_per_file=2,
        context_windows_per_file=0,
    )
    target = next(row for row in result["files"] if row["path"] == "src/module.py")
    output_lines = len(target["text"].splitlines())
    assert target["end_line"] == target["start_line"] + output_lines - 1
    if target["anchor_line"]:
        assert target["start_line"] <= target["anchor_line"] <= target["end_line"]
        assert target["anchor"].lower() in target["text"].lower()
    else:
        assert target["anchor"] == ""
    assert target["truncated"] is True


def test_fallback_rows_never_fill_anchor_buckets(tmp_path: Path) -> None:
    root = tmp_path
    doc_lines = ["# filler"] * 60
    doc_lines.extend(
        [
            "",
            "## Index cache incremental refresh",
            "",
            "The index cache stores a content hash and refreshes only changed files.",
            "An incremental refresh reuses the previous index snapshot.",
        ]
    )
    _write(root / "docs" / "index-cache.md", "\n".join(doc_lines))
    code_lines = ["# filler"] * 80
    code_lines.extend(["def refresh_index() -> None:", "    return None"])
    _write(root / "src" / "cache.py", "\n".join(code_lines))

    result = build_evidence_block(
        root=root,
        candidate_files=["docs/index-cache.md", "src/cache.py"],
        question="how does index cache incremental refresh work where is `refresh_index` defined",
        max_block_bytes=2048,
        max_files=0,
        windows_per_file=4,
        context_windows_per_file=0,
    )

    fallback = [row for row in result["files"] if not row["anchor"]]
    assert fallback, "fixture must produce at least one term-only window"
    for row in fallback:
        assert row["anchor_line"] == 0

    for row in result["files"]:
        anchor_line = int(row["anchor_line"])
        if anchor_line:
            assert row["start_line"] <= anchor_line <= row["end_line"]
            assert row["anchor"].lower() in row["text"].lower()

    histogram = result["anchor_line_histogram"]
    assert sum(histogram.values()) == result["window_count"]
    assert histogram["1-10"] == sum(
        1
        for row in result["files"]
        if 0 < int(row["anchor_line"]) <= 10
    )


def test_default_max_files_stays_p1_compatible(tmp_path: Path) -> None:
    root = tmp_path
    candidates = []
    for index in range(6):
        rel = f"src/module_{index}.py"
        candidates.append(rel)
        _write(
            root / rel,
            "\n".join(f"def helper_{index}_{line}(): return {line}" for line in range(60)),
        )

    assert DEFAULT_MAX_FILES == 3
    capped = build_evidence_block(
        root=root,
        candidate_files=candidates,
        question="where does `helper_0_0` run",
        max_block_bytes=4096,
        windows_per_file=2,
        context_windows_per_file=0,
    )
    uncapped = build_evidence_block(
        root=root,
        candidate_files=candidates,
        question="where does `helper_0_0` run",
        max_block_bytes=4096,
        max_files=0,
        windows_per_file=2,
        context_windows_per_file=0,
    )
    assert len({row["path"] for row in capped["files"]}) == 3
    assert len({row["path"] for row in uncapped["files"]}) > 3


def test_trim_to_bytes_is_utf8_safe() -> None:
    text = "缓存缓存"
    trimmed, cut = trim_to_bytes(text, 7)
    assert cut is True
    assert len(trimmed.encode("utf-8")) <= 7
    assert text.startswith(trimmed)


def test_window_start_bucket_is_separate_from_anchor_bucket(tmp_path: Path) -> None:
    """A term-only window can start in 1-10 while no real anchor is there.

    The two 1-10 statistics are independent: clearing anchor_line on fallback
    rows zeroes the anchor bucket but must not be read as zeroing the
    window-start bucket.
    """
    root = tmp_path
    lines = ["index refresh work happens here"] + ["filler"] * 40
    _write(root / "docs" / "notes.md", "\n".join(lines))

    result = build_evidence_block(
        root=root,
        candidate_files=["docs/notes.md"],
        question="how does index refresh work",
        max_block_bytes=2048,
        max_files=0,
        windows_per_file=4,
        context_windows_per_file=0,
    )

    rows = result["files"]
    assert rows, "fixture must produce a term-only window"
    fallback = [row for row in rows if not row["anchor"]]
    assert fallback, "fixture must produce at least one fallback row"
    for row in fallback:
        assert row["anchor_line"] == 0

    anchor_bucket = sum(
        1 for row in rows if row["anchor"] and 1 <= int(row["anchor_line"]) <= 10
    )
    start_bucket = sum(1 for row in rows if 1 <= int(row["start_line"]) <= 10)
    assert anchor_bucket == 0
    assert start_bucket >= 1

    assert sum(
        1 for row in rows if not row["anchor"] and int(row["anchor_line"]) != 0
    ) == 0
    assert sum(
        1
        for row in rows
        if row["anchor"]
        and not int(row["start_line"]) <= int(row["anchor_line"]) <= int(row["end_line"])
    ) == 0

    histogram = result["anchor_line_histogram"]
    assert sum(histogram.values()) == result["window_count"]
    assert histogram["1-10"] == anchor_bucket
