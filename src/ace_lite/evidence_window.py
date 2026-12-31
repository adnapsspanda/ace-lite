"""Query-anchored, byte-budgeted evidence windows.

The previous evidence contract treated the first ten lines of a file as
"evidence".  That is cheap, but it is also wrong for any implementation detail
that lives below the imports: the window starts at the file header and the
2 KiB / 4 KiB budgets are never spent because only three such headers fit.

This module keeps the public shape used by the read-only retrieval layer but
changes the two decisions that caused the blind-test failure:

* a window is centred on the question's identifiers (and, when the question has
  no code-shaped names, on the lines that carry its strongest terms), with
  call/declaration sites ranked above import or comment mentions;
* the block is packed until the byte budget is exhausted, first one anchored
  window per candidate, then extra anchored sections, then neighbouring
  implementation context.

The module is deliberately dependency-free so it can sit on the 17ec5bf
baseline without pulling the rest of the P1 retrieval switch.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

DEFAULT_MAX_BLOCK_BYTES = 1600
# Keep the p1-retrieval-evidence default (3 files) for drop-in compatibility.
# Callers that want the byte budget to span the full ranking pass max_files=0.
DEFAULT_MAX_FILES = 3
DEFAULT_MAX_LINES = 48
DEFAULT_WINDOW = 24
DEFAULT_MAX_ANCHORS = 16
DEFAULT_RESERVE_BYTES = 256
DEFAULT_RESERVE_RANKED_FILES = 3

_IDENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_BACKTICK = re.compile(r"`([^`]+)`")
_CJK = re.compile(r"[\u3400-\u9fff]{2,12}")
_CODE_HEADING = re.compile(
    r"^\s*(?://!|///|/\*\*|--\s|"
    r"(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:unsafe\s+)?"
    r"(?:def|class|struct|enum|trait|impl|fn|func|function|interface|type|const|static|"
    r"module|export)\b)"
)
_MD_HEADING = re.compile(r"^\s*(?:#{1,6}\s|//!|///|/\*\*|--\s)")
_DECL = re.compile(
    r"\b(?:def|class|struct|enum|trait|impl|fn|func|function|interface|type|const|"
    r"static|module|let|var|val)\b"
)
_IMPORT = re.compile(
    r"^\s*(?:use|import|from|extern|#include|require|include|using|package)\b"
)
_COMMENT = re.compile(r"^\s*(?://|#|/\*|\*|--|<!--)")
_SECTION_HEAD = re.compile(r"^\s*(?:#|//!|///|/\*\*|--)")

_LANGUAGE_BY_SUFFIX = {
    ".py": "python",
    ".pyi": "python",
    ".rs": "rust",
    ".go": "go",
    ".js": "javascript",
    ".jsx": "javascript",
    ".ts": "typescript",
    ".tsx": "typescript",
    ".java": "java",
    ".kt": "kotlin",
    ".c": "c",
    ".h": "c",
    ".cc": "cpp",
    ".cpp": "cpp",
    ".hpp": "cpp",
    ".md": "markdown",
    ".markdown": "markdown",
    ".yaml": "yaml",
    ".yml": "yaml",
    ".toml": "toml",
    ".json": "json",
}

_STOP = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "at",
    "be",
    "by",
    "can",
    "do",
    "does",
    "for",
    "from",
    "how",
    "in",
    "into",
    "is",
    "it",
    "its",
    "of",
    "on",
    "or",
    "that",
    "the",
    "then",
    "this",
    "to",
    "using",
    "what",
    "when",
    "where",
    "which",
    "who",
    "why",
    "with",
    "work",
    "works",
    "handle",
    "handled",
    "implement",
    "implemented",
    "implementation",
    "code",
    "file",
    "function",
    "class",
    "method",
    "module",
    "there",
    "their",
    "about",
    "期间",
    "如何",
    "怎么",
    "什么",
    "哪里",
    "实现",
    "处理",
    "工作",
    "文件",
    "函数",
    "方法",
    "模块",
}

_TEST_RE = re.compile(
    r"(?:#\[cfg\(test\)\]|#\[test\]|^\s*mod\s+tests\b|^\s*(?:async\s+)?def\s+test_|"
    r"^\s*class\s+Test|^\s*(?:describe|it)\s*\(|@Test\b)"
)


@dataclass(frozen=True, slots=True)
class EvidenceWindow:
    path: str
    start_line: int
    end_line: int
    total_lines: int
    text: str
    anchor: str
    anchor_line: int
    section: str
    truncated: bool
    score: float = 0.0
    section_start: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "start_line": self.start_line,
            "end_line": self.end_line,
            "total_lines": self.total_lines,
            "text": self.text,
            "truncated": self.truncated,
            "anchor": self.anchor,
            "anchor_line": self.anchor_line,
            "section": self.section,
            "section_start": self.section_start,
            "score": self.score,
        }


def _is_distinctive(token: str) -> bool:
    return (
        "_" in token
        or any(ch.isupper() for ch in token[1:])
        or any(ch.isdigit() for ch in token)
    )


def _language_for(rel: str) -> str:
    return _LANGUAGE_BY_SUFFIX.get(Path(str(rel)).suffix.lower(), "")


def extract_anchors_with_weights(
    question: str, *, max_anchors: int = DEFAULT_MAX_ANCHORS
) -> list[tuple[str, float]]:
    """Code-shaped identifiers with confidence weights, original order kept.

    Backticked names win over bare names, and distinctive identifiers
    (``snake_case`` / ``camelCase`` / ``ALLCAPS``) win over prose-like words.
    The returned names are lowercased because source matching is
    case-insensitive but the stable order comes from the question.
    """

    text = str(question or "")
    weighted: dict[str, float] = {}
    order: list[str] = []

    def _add(token: str, weight: float) -> None:
        lowered = token.lower()
        if len(lowered) < 3 or lowered in _STOP:
            return
        if not _is_distinctive(token) and len(lowered) < 5:
            return
        if lowered not in weighted:
            order.append(lowered)
            weighted[lowered] = weight
        else:
            weighted[lowered] = max(weighted[lowered], weight)

    for span in _BACKTICK.findall(text):
        for token in _IDENT.findall(span):
            _add(token, 3.0 if _is_distinctive(token) else 1.6)
    for token in _IDENT.findall(text):
        if len(token) >= 4 and _is_distinctive(token):
            _add(token, 2.0)
    ordered = sorted(order, key=lambda name: (-weighted[name], order.index(name)))
    return [(name, weighted[name]) for name in ordered[: max(1, int(max_anchors))]]


def extract_anchors(
    question: str, *, max_anchors: int = DEFAULT_MAX_ANCHORS
) -> list[str]:
    return [name for name, _ in extract_anchors_with_weights(question, max_anchors=max_anchors)]


def extract_terms(question: str, *, max_terms: int = 18) -> list[tuple[str, float]]:
    """Prose fallback terms for questions with no code-shaped identifiers.

    English words and CJK runs carry lower weight than identifiers.  Keeping
    them separate avoids pretending that "index" is a symbol while still
    letting a natural-language question reach the section that discusses it.
    """

    text = _BACKTICK.sub(" ", str(question or ""))
    weighted: dict[str, float] = {}
    order: list[str] = []

    def _add(term: str, weight: float) -> None:
        term = term.lower()
        if len(term) < 2 or term in _STOP or term.isdigit():
            return
        if term not in weighted:
            order.append(term)
            weighted[term] = weight
        else:
            weighted[term] = max(weighted[term], weight)

    for word in re.findall(r"[A-Za-z][A-Za-z0-9_]{3,}", text):
        _add(word, 0.6)
    for run in _CJK.findall(text):
        _add(run, 0.35)
        if len(run) > 2:
            for size in (2, 3):
                for index in range(0, len(run) - size + 1):
                    _add(run[index : index + size], 0.2)
    ordered = sorted(order, key=lambda item: (-weighted[item], order.index(item)))
    return [(name, weighted[name]) for name in ordered[: max(1, int(max_terms))]]


def identifier_tokens(name: str) -> set[str]:
    out: set[str] = set()
    for chunk in re.findall(r"[A-Za-z0-9]+", str(name or "")):
        for piece in re.findall(r"[A-Z]+(?![a-z])|[A-Z]?[a-z0-9]+", chunk):
            if len(piece) >= 3:
                out.add(piece.lower())
    for piece in re.split(r"[^a-z0-9]+", str(name or "").lower()):
        if len(piece) >= 3:
            out.add(piece)
    return out


def _file_sections(rel: str, lines: Sequence[str]) -> list[tuple[int, int]]:
    """Line spans for declarations/headings, 0-based inclusive."""

    if not lines:
        return []
    heading = _MD_HEADING if _language_for(rel) in {"markdown", "yaml"} else _CODE_HEADING
    starts = [0]
    for index, line in enumerate(lines):
        if index == 0:
            continue
        if heading.match(line):
            # A heading immediately after another heading is a title block, not
            # a new section; keep the first one instead of creating 1-line spans.
            if starts and index - starts[-1] <= 1 and heading.match(lines[starts[-1]]):
                continue
            starts.append(index)
    starts = sorted(set(starts))
    spans: list[tuple[int, int]] = []
    for index, start in enumerate(starts):
        end = (starts[index + 1] - 1) if index + 1 < len(starts) else len(lines) - 1
        if end >= start:
            spans.append((start, end))
    if not spans:
        spans = [(0, len(lines) - 1)]
    return spans


def test_region_start(rel: str, lines: Sequence[str]) -> int:
    """0-based first test line, or ``len(lines)`` when the file has no tests."""

    for index, line in enumerate(lines):
        if _TEST_RE.search(line):
            return index
    return len(lines)


def _test_start_line(lines: Sequence[str], language: str, rel: str) -> int:
    del language
    lowered = str(rel).lower()
    if "/test" in lowered or lowered.startswith("test") or "_test." in lowered:
        return len(lines)
    return test_region_start(rel, lines)


def _is_test_path(rel: str) -> bool:
    lowered = str(rel).lower()
    return (
        "/test" in lowered
        or lowered.startswith("test")
        or "_test." in lowered
        or lowered.endswith("_test.py")
    )


def _section_for(spans: Sequence[tuple[int, int]], index: int) -> tuple[int, int]:
    for start, end in spans:
        if start <= index <= end:
            return start, end
    return index, index


def _section_title(lines: Sequence[str], start: int, end: int) -> str:
    for index in range(start, min(end + 1, start + 3)):
        stripped = lines[index].strip()
        if stripped:
            return stripped[:140]
    return ""


def _line_hits(
    line: str,
    weights: Mapping[str, float],
    terms: Mapping[str, float],
    *,
    rel: str,
    line_number: int = 0,
) -> tuple[float, list[str], list[str]]:
    lowered = line.lower()
    stripped = line.strip()
    is_import = bool(_IMPORT.match(line))
    is_comment = bool(_COMMENT.match(line))
    if not stripped:
        return 0.0, [], []

    score = 0.0
    anchor_hits: list[str] = []
    term_hits: list[str] = []
    for anchor, weight in weights.items():
        if anchor not in lowered:
            continue
        pattern = re.compile(rf"(?<![A-Za-z0-9_]){re.escape(anchor)}(?![A-Za-z0-9_])")
        if not pattern.search(lowered):
            continue
        anchor_hits.append(anchor)
        local = weight
        if _DECL.search(lowered) and pattern.search(lowered):
            local += 2.5
        if re.search(rf"{re.escape(anchor)}\s*\(", lowered):
            local += 2.0
        elif re.search(rf"(?:::|\.|->)\s*{re.escape(anchor)}\b", lowered):
            local += 1.5
        elif re.search(rf"\b{re.escape(anchor)}\s*(?:=|:)\s*", lowered):
            local += 0.75
        if is_import:
            local *= 0.15
        elif is_comment:
            local *= 0.4 if _language_for(rel) != "markdown" else 1.0
        score += local

    if not is_import:
        term_score = 0.0
        for term, weight in terms.items():
            count = lowered.count(term)
            if count:
                term_hits.append(term)
                term_score += min(count, 4) * weight
        # A term that appears in a declaration (``def build_plan_quick``) is
        # much stronger evidence than the same term in a module docstring.
        if term_hits and _DECL.search(lowered):
            term_score += 1.2 * min(3, len(term_hits))
        score += term_score

    if _SECTION_HEAD.match(line):
        score += 0.4
    # The first few lines are a module docstring/import banner in most source
    # files.  They were the blind-test failure point: keep them for an explicit
    # anchor hit, but do not let a generic prose term win the window.
    if (
        not anchor_hits
        and line_number <= 3
        and _language_for(rel) not in {"markdown", "yaml", "toml", "json"}
    ):
        score *= 0.35
    if stripped.startswith(("```", "~~~")):
        score -= 0.3
    return score, anchor_hits, term_hits


def _merge_ranges(ranges: list[tuple[int, int]]) -> list[tuple[int, int]]:
    if not ranges:
        return []
    ranges = sorted(ranges)
    merged = [ranges[0]]
    for start, end in ranges[1:]:
        last_start, last_end = merged[-1]
        if start <= last_end + 1:
            merged[-1] = (last_start, max(last_end, end))
        else:
            merged.append((start, end))
    return merged


def _window_for_cluster(
    *,
    lines: Sequence[str],
    hit_indices: Sequence[int],
    center: int,
    spans: Sequence[tuple[int, int]],
    max_lines: int,
    window: int,
) -> tuple[int, int]:
    total = len(lines)
    section_start, section_end = _section_for(spans, center)
    section_len = section_end - section_start + 1

    first_hit = min(hit_indices)
    last_hit = max(hit_indices)
    span_len = last_hit - first_hit + 1
    desired = max(int(window), min(int(max_lines), span_len + 8))
    desired = max(4, min(int(max_lines), desired))

    if section_len <= int(max_lines) and span_len <= int(max_lines):
        # The whole declaration/section fits: return it exactly instead of
        # padding with unrelated lines that happen to sit above it.  This is
        # the difference between evidence at line 51 and "the file header".
        start = min(section_start, first_hit)
        end = max(section_end, last_hit)
    else:
        start = max(0, center - desired // 2)
        end = min(total - 1, start + desired - 1)
        start = max(0, end - desired + 1)
        # Include every cluster hit unless the cluster itself exceeds the cap.
        if span_len <= int(max_lines):
            start = min(start, first_hit)
            end = max(end, last_hit)

    while start < end and not lines[start].strip():
        start += 1
    while end > start and not lines[end].strip():
        end -= 1
    return start, end


def select_windows(
    *,
    root: Path,
    rel: str,
    anchors: Sequence[str],
    anchor_weights: Mapping[str, float] | None = None,
    max_lines: int = DEFAULT_MAX_LINES,
    window: int = DEFAULT_WINDOW,
    limit: int = 1,
    terms: Sequence[str] | None = None,
    allow_header_fallback: bool = False,
) -> list[EvidenceWindow]:
    """Best query-anchored windows for one file, strongest first.

    ``anchors`` are the exact identifiers from the question; ``terms`` is the
    prose fallback.  A window is chosen from a cluster of hit lines, so a
    symbol's declaration/call site wins over an import that merely mentions it.
    """

    if not str(rel or "").strip():
        return []
    root_path = Path(root).resolve()
    try:
        resolved = (root_path / rel).resolve(strict=True)
        if not resolved.is_relative_to(root_path):
            return []
        lines = resolved.read_text(encoding="utf-8", errors="replace").splitlines()
    except (OSError, ValueError, RuntimeError):
        return []
    if not lines:
        return []

    weights = {
        str(name).lower(): float(value)
        for name, value in (anchor_weights or {}).items()
    }
    for name in anchors:
        weights.setdefault(str(name).lower(), 1.0)
    weights = {name: value for name, value in weights.items() if name}
    term_weights = {str(name).lower(): 1.0 for name in (terms or [])}
    if not weights and not term_weights:
        return []

    spans = _file_sections(rel, lines)
    language = _language_for(rel)
    prose_file = language in {"markdown", "yaml", "toml", "json"}
    first_decl = len(lines)
    if not prose_file:
        for index, line in enumerate(lines):
            if _CODE_HEADING.match(line) or _DECL.match(line):
                first_decl = index
                break
    test_start = _test_start_line(lines, language, rel)
    scored: list[dict[str, Any]] = []
    for index, line in enumerate(lines):
        if index >= test_start and not _is_test_path(rel):
            continue
        # With no literal anchor, the module docstring/import banner is not
        # evidence just because it repeats the question's nouns.
        if not weights and not prose_file and index < first_decl:
            continue
        score, anchor_hits, term_hits = _line_hits(
            line, weights, term_weights, rel=rel, line_number=index
        )
        if score > 0 and (anchor_hits or term_hits):
            scored.append(
                {
                    "index": index,
                    "score": score,
                    "anchors": anchor_hits,
                    "terms": term_hits,
                }
            )

    if not scored:
        if allow_header_fallback:
            fallback = _fallback_window(root_path, rel, window)
            return [fallback] if fallback is not None else []
        return []

    # Cluster nearby hit lines; distant hits are different evidence regions.
    # Term-only questions need tighter clusters: otherwise a class declaration
    # and a method twenty lines below merge and the window can lose the class.
    gap = max(6, min(14, int(window) // 2)) if weights else max(3, min(8, int(window) // 4))
    clusters: list[list[dict[str, Any]]] = []
    for hit in scored:
        if clusters and hit["index"] - clusters[-1][-1]["index"] <= gap:
            clusters[-1].append(hit)
        else:
            clusters.append([hit])

    windows: list[tuple[float, EvidenceWindow]] = []
    for cluster in clusters:
        best = max(cluster, key=lambda item: (item["score"], -item["index"]))
        indices = [item["index"] for item in cluster]
        start, end = _window_for_cluster(
            lines=lines,
            hit_indices=indices,
            center=best["index"],
            spans=spans,
            max_lines=max(4, int(max_lines)),
            window=max(4, int(window)),
        )
        distinct_anchors = sorted({anchor for item in cluster for anchor in item["anchors"]})
        cluster_score = sum(item["score"] for item in cluster)
        cluster_score += 2.0 * max(0, len(distinct_anchors) - 1)
        cluster_score += 1.2 * len({term for item in cluster for term in item["terms"]})
        # An import/comment-only mention is not evidence.  It used to be enough
        # to make the window land on line 1-10 of the file; require a real
        # declaration/call hit when the question named symbols.
        floor = 0.8 if distinct_anchors else 0.3
        if max(item["score"] for item in cluster) < floor:
            continue
        # Non-test implementation regions are more valuable than test fixtures.
        if _is_test_path(rel):
            cluster_score *= 0.8
        anchor_name = distinct_anchors[0] if distinct_anchors else ""
        section_start, _ = _section_for(spans, best["index"])
        window_record = EvidenceWindow(
            path=str(rel),
            start_line=start + 1,
            end_line=end + 1,
            total_lines=len(lines),
            text="\n".join(lines[start : end + 1]),
            anchor=anchor_name,
            anchor_line=best["index"] + 1,
            section=_section_title(lines, *_section_for(spans, best["index"])),
            truncated=False,
            score=float(cluster_score),
            section_start=section_start + 1,
        )
        windows.append((cluster_score, window_record))

    windows.sort(key=lambda item: (-item[0], item[1].start_line))
    non_overlapping: list[EvidenceWindow] = []
    for _, item in windows:
        if any(
            item.start_line <= kept.end_line and kept.start_line <= item.end_line
            for kept in non_overlapping
        ):
            continue
        non_overlapping.append(item)
        if len(non_overlapping) >= max(1, int(limit)):
            break
    return non_overlapping


def select_window(
    *,
    root: Path,
    rel: str,
    anchors: Sequence[str],
    max_lines: int = DEFAULT_MAX_LINES,
    window: int = DEFAULT_WINDOW,
) -> EvidenceWindow | None:
    found = select_windows(
        root=root,
        rel=rel,
        anchors=anchors,
        max_lines=max_lines,
        window=window,
        limit=1,
    )
    return found[0] if found else None


def select_context_windows(
    *,
    root: Path,
    rel: str,
    around_start: int,
    around_end: int,
    max_lines: int = DEFAULT_MAX_LINES,
    window: int = DEFAULT_WINDOW,
    limit: int = 1,
) -> list[EvidenceWindow]:
    """Neighbouring sections around an already selected window.

    Context is only used to spend leftover budget on an implementation file
    that already earned a place through its anchors; it never introduces a new
    candidate.  Test regions are excluded for non-test files.
    """

    if not str(rel or "").strip() or int(limit) <= 0:
        return []
    root_path = Path(root).resolve()
    try:
        resolved = (root_path / rel).resolve(strict=True)
        if not resolved.is_relative_to(root_path):
            return []
        lines = resolved.read_text(encoding="utf-8", errors="replace").splitlines()
    except (OSError, ValueError, RuntimeError):
        return []
    if not lines:
        return []

    spans = _file_sections(rel, lines)
    test_start = _test_start_line(lines, _language_for(rel), rel)
    current = _section_for(spans, max(0, min(len(lines) - 1, around_start - 1)))
    candidates: list[tuple[int, int]] = []
    before: list[tuple[int, int]] = []
    after: list[tuple[int, int]] = []
    for start, end in spans:
        if end < current[0] - 1:
            before.append((start, end))
        elif start > current[1] + 1:
            after.append((start, end))
    # Closest neighbours first, alternating, so both sides of the window grow.
    for _offset in range(max(len(before), len(after))):
        if before:
            candidates.append(before.pop())
        if after:
            candidates.append(after.pop(0))

    out: list[EvidenceWindow] = []
    for start, end in candidates:
        if start >= test_start and not _is_test_path(rel):
            continue
        # A leading module/import block is the old header bug in disguise;
        # never spend the context budget on it when an anchored section exists.
        if start == 0 and current[0] > 1:
            continue
        if end - start + 1 > int(max_lines):
            end = start + int(max_lines) - 1
        text = "\n".join(lines[start : end + 1])
        if not text.strip():
            continue
        out.append(
            EvidenceWindow(
                path=str(rel),
                start_line=start + 1,
                end_line=end + 1,
                total_lines=len(lines),
                text=text,
                anchor="",
                anchor_line=0,
                section=_section_title(lines, start, end),
                truncated=False,
            )
        )
        if len(out) >= int(limit):
            break
    return out


def trim_to_bytes(text: str, limit: int) -> tuple[str, bool]:
    limit = max(1, int(limit))
    encoded = text.encode("utf-8")
    if len(encoded) <= limit:
        return text, False
    return encoded[:limit].decode("utf-8", errors="ignore"), True


def _trim_window_to_bytes(
    item: EvidenceWindow, root: Path, limit: int
) -> tuple[str, bool, int]:
    """Trim a window to the budget while keeping its anchor visible.

    A long section can start dozens of lines before the anchor line. Trimming
    only the tail would then spend the whole budget on preamble and drop the
    function/class the question asked about. When the anchor is not near the
    window start, restart the slice shortly before it.
    """

    encoded = item.text.encode("utf-8")
    if len(encoded) <= limit:
        return item.text, False, item.start_line
    # For term-only windows the best term hit can sit inside a function whose
    # declaration is outside the selected window. If the enclosing section is
    # itself a declaration, start the slice at that declaration instead of
    # cutting it out of a reserve snippet.
    focus = item.anchor_line if item.anchor else item.start_line
    if not item.anchor and item.section_start and _DECL.match(item.section):
        focus = min(focus, item.section_start)
    if focus != item.start_line:
        start = max(1, focus - 10 if item.anchor else focus)
        starts_at_declaration = False
        if (
            item.anchor
            and item.section_start
            and _DECL.match(item.section)
            and item.anchor_line - item.section_start > 20
            and item.anchor_line >= item.end_line - 5
        ):
            # A body anchor forty lines into a function is less useful than
            # the declaration itself. Start at the declaration; a larger
            # budget can grow forward to reach the anchor later.
            start = item.section_start
            starts_at_declaration = True
        if start != item.start_line:
            try:
                lines = (root / item.path).read_text(
                    encoding="utf-8", errors="replace"
                ).splitlines()
            except OSError:
                lines = []
            text = "\n".join(lines[start - 1 : item.end_line])
            if text:
                body, cut = trim_to_bytes(text, limit)
                if (
                    item.anchor
                    and not starts_at_declaration
                    and not _body_has_anchor(
                        body, start, item.anchor_line, item.anchor
                    )
                ):
                    body, cut = _slice_anchor_line(item, root, limit)
                    start = item.anchor_line
                return body, cut, start
    body, cut = trim_to_bytes(item.text, limit)
    if item.anchor and not _body_has_anchor(
        body, item.start_line, item.anchor_line, item.anchor
    ):
        body, cut = _slice_anchor_line(item, root, limit)
        return body, cut, item.anchor_line
    return body, cut, item.start_line


def _body_has_anchor(body: str, start: int, anchor_line: int, anchor: str) -> bool:
    if anchor_line < start:
        return False
    end = start + max(1, len(body.splitlines())) - 1
    return anchor_line <= end and anchor.lower() in body.lower()


def _slice_anchor_line(item: EvidenceWindow, root: Path, limit: int) -> tuple[str, bool]:
    """Fallback slice that starts at the anchor instead of a preamble."""

    try:
        lines = (root / item.path).read_text(
            encoding="utf-8", errors="replace"
        ).splitlines()
    except OSError:
        return "", True
    start = max(item.start_line, min(item.anchor_line, item.end_line))
    text = "\n".join(lines[start - 1 : item.end_line])
    if not text:
        return "", True
    return trim_to_bytes(text, limit)


def _fit_block(
    item: EvidenceWindow, root: Path, max_total_bytes: int
) -> tuple[str, str, int, bool] | None:
    """Render one block within ``max_total_bytes`` including its header."""

    if max_total_bytes <= 8:
        return None
    header = f"{item.path}:{item.start_line}"
    body_limit = max_total_bytes - len(header.encode("utf-8")) - 1
    if body_limit <= 0:
        return None
    body, cut, body_start = _trim_window_to_bytes(item, root, body_limit)
    if not body.strip():
        return None
    if body_start != item.start_line:
        header = f"{item.path}:{body_start}"
        body, cut = trim_to_bytes(body, max_total_bytes - len(header.encode("utf-8")) - 1)
    block = f"{header}\n{body}"
    if len(block.encode("utf-8")) > max_total_bytes:
        return None
    return block, body, body_start, cut


def _fallback_window(root: Path, rel: str, window: int) -> EvidenceWindow | None:
    try:
        lines = (root / rel).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return None
    if not lines:
        return None
    start = 0
    # Do not call the import header "evidence" when the file has code below it.
    while start < len(lines) - 1 and (
        not lines[start].strip() or _IMPORT.match(lines[start])
    ):
        start += 1
    end = min(len(lines), start + max(1, int(window)))
    return EvidenceWindow(
        path=rel,
        start_line=start + 1,
        end_line=end,
        total_lines=len(lines),
        text="\n".join(lines[start:end]),
        anchor="",
        anchor_line=0,
        section="",
        truncated=False,
    )


def _histogram(rows: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    buckets = {"1-10": 0, "11-50": 0, "51-200": 0, ">200": 0, "no-anchor": 0}
    for row in rows:
        anchor_line = int(row.get("anchor_line") or 0)
        if anchor_line <= 0:
            buckets["no-anchor"] += 1
        elif anchor_line <= 10:
            buckets["1-10"] += 1
        elif anchor_line <= 50:
            buckets["11-50"] += 1
        elif anchor_line <= 200:
            buckets["51-200"] += 1
        else:
            buckets[">200"] += 1
    return buckets


def _append_unique(
    ordered: list[EvidenceWindow],
    seen: set[tuple[str, int, int]],
    item: EvidenceWindow,
) -> None:
    key = (item.path, item.start_line, item.end_line)
    if key in seen:
        return
    if any(
        item.path == other.path
        and item.start_line <= other.end_line
        and other.start_line <= item.end_line
        for other in ordered
    ):
        return
    seen.add(key)
    ordered.append(item)


def build_evidence_block(
    *,
    root: Path,
    candidate_files: Iterable[str],
    question: str,
    max_block_bytes: int = DEFAULT_MAX_BLOCK_BYTES,
    max_files: int = DEFAULT_MAX_FILES,
    max_lines: int = DEFAULT_MAX_LINES,
    window: int = DEFAULT_WINDOW,
    windows_per_file: int = 6,
    context_windows_per_file: int = 8,
    reserve_bytes: int = DEFAULT_RESERVE_BYTES,
    reserve_ranked_files: int = DEFAULT_RESERVE_RANKED_FILES,
) -> dict[str, Any]:
    """Pack anchored evidence for candidates until the byte budget is used.

    Ordering is deliberate: the strongest window of every candidate first (so
    a low-ranked file is not hidden by an earlier file's extras), then extra
    anchored windows round-robin, then implementation context, then windows
    for files that had no literal anchor hit.  The final block never exceeds
    ``max_block_bytes`` and keeps packing partial windows until the budget is
    exhausted, which is what makes 4 KiB materially larger than 2 KiB.
    """

    weighted = extract_anchors_with_weights(question)
    anchors = [name for name, _ in weighted]
    weights = {name: value for name, value in weighted}
    terms = [name for name, _ in extract_terms(question)]
    root_path = Path(root)
    limit = max(1, int(max_block_bytes))
    keep = None if int(max_files) <= 0 else max(1, int(max_files))
    per_file = 8 if int(windows_per_file) <= 0 else max(1, min(8, int(windows_per_file)))
    context_limit = max(0, int(context_windows_per_file))

    candidates: list[str] = []
    seen_candidates: set[str] = set()
    for rel in candidate_files:
        rel_text = str(rel or "")
        if rel_text and rel_text not in seen_candidates:
            seen_candidates.add(rel_text)
            candidates.append(rel_text)
    if keep is not None:
        candidates = candidates[:keep]

    primary: list[EvidenceWindow] = []
    extras_by_path: dict[str, list[EvidenceWindow]] = {}
    missing: list[EvidenceWindow] = []
    for rel in candidates:
        found = select_windows(
            root=root_path,
            rel=rel,
            anchors=anchors,
            anchor_weights=weights,
            max_lines=max_lines,
            window=window,
            limit=per_file,
            terms=terms,
        )
        if found:
            primary.append(found[0])
            if len(found) > 1:
                extras_by_path[rel] = found[1:]
        else:
            fallback = _fallback_window(root_path, rel, window)
            if fallback is not None:
                missing.append(fallback)

    ordered: list[EvidenceWindow] = []
    packed: set[tuple[str, int, int]] = set()
    # Spend the first slice of the budget on the windows with the strongest
    # literal anchor matches, not blindly on ranking order.  A doc or script
    # that shares question words must not crowd out the source file that
    # actually declares the named symbol just because it ranked first.
    def primary_key(window: EvidenceWindow) -> tuple[int, float, int]:
        anchored = bool(window.anchor)
        declared = bool(anchored and window.anchor in window.section)
        return (0 if anchored else 1, -window.score, 0 if declared else 1)

    for item in sorted(primary, key=primary_key):
        _append_unique(ordered, packed, item)

    # Extra anchored windows, one per file per round, so breadth beats depth.
    queues = {path: list(items) for path, items in extras_by_path.items()}
    while queues:
        progressed = False
        for path in list(queues):
            queue = queues[path]
            if not queue:
                del queues[path]
                continue
            _append_unique(ordered, packed, queue.pop(0))
            progressed = True
        if not progressed:
            break

    # Neighbouring implementation context on files that already earned a seat.
    if context_limit:
        context_queues: dict[str, list[EvidenceWindow]] = {}
        for item in list(primary):
            if not item.anchor or _is_test_path(item.path):
                continue
            context_queues[item.path] = select_context_windows(
                root=root_path,
                rel=item.path,
                around_start=item.start_line,
                around_end=item.end_line,
                max_lines=max_lines,
                window=window,
                limit=context_limit,
            )
        while context_queues:
            progressed = False
            for path in list(context_queues):
                queue = context_queues[path]
                if not queue:
                    del context_queues[path]
                    continue
                _append_unique(ordered, packed, queue.pop(0))
                progressed = True
            if not progressed:
                break

    # Literal anchors were absent: add term/header windows only after anchored
    # evidence, and order them by the same candidate ranking.
    for item in missing:
        _append_unique(ordered, packed, item)

    # Do not let early expansion evict the files that carry the answer. Reserve
    # one minimum snippet for every high-relevance candidate first: literal
    # declarations/call sites plus the highest-ranked candidates. Only then
    # spend what is left growing windows, and only from unallocated bytes.
    primary_by_path = {item.path: item for item in primary}

    def add_necessary(item: EvidenceWindow, target: list[EvidenceWindow], seen: set[str]) -> None:
        if item.path in seen:
            return
        seen.add(item.path)
        target.append(item)

    necessary: list[EvidenceWindow] = []
    necessary_seen: set[str] = set()
    for item in sorted(primary, key=primary_key):
        if not item.anchor:
            continue
        declared = item.anchor in item.section
        source_file = not item.path.startswith(("docs/", "benchmark/"))
        if declared or source_file:
            add_necessary(item, necessary, necessary_seen)
    ranked_limit = max(0, int(reserve_ranked_files))
    for rel in candidates[:ranked_limit]:
        ranked_item = primary_by_path.get(rel)
        if ranked_item is not None:
            add_necessary(ranked_item, necessary, necessary_seen)

    # A tiny budget cannot reserve more snippets than it has headers for.
    max_slots = max(1, limit // max(64, int(reserve_bytes)))
    necessary = necessary[:max_slots]
    reserve_size = (
        max(64, min(int(reserve_bytes), limit // max(1, len(necessary))))
        if necessary
        else 0
    )

    entries: list[dict[str, Any]] = []
    reserved_keys: set[tuple[str, int, int]] = set()
    used = 0

    def entry_key(item: EvidenceWindow) -> tuple[str, int, int]:
        return (item.path, item.start_line, item.end_line)

    for item in necessary:
        key = entry_key(item)
        if key in reserved_keys:
            continue
        separator = 1 if entries else 0
        remaining = limit - used - separator
        if remaining <= 8:
            break
        fitted = _fit_block(item, root_path, min(reserve_size, remaining))
        if fitted is None:
            continue
        block, body, body_start, cut = fitted
        entries.append(
            {
                "item": item,
                "block": block,
                "body": body,
                "start": body_start,
                "cut": cut,
            }
        )
        reserved_keys.add(key)
        used += len(block.encode("utf-8")) + separator

    # Grow the reserved snippets from the remaining budget. Reserved blocks are
    # already counted in ``used``, so this cannot push a later necessary file
    # out of the block.
    for entry in entries:
        old_bytes = len(entry["block"].encode("utf-8"))
        spare = limit - used
        if spare <= 0:
            break
        fitted = _fit_block(entry["item"], root_path, old_bytes + spare)
        if fitted is None:
            continue
        block, body, body_start, cut = fitted
        new_bytes = len(block.encode("utf-8"))
        if new_bytes <= old_bytes:
            continue
        used += new_bytes - old_bytes
        entry.update(block=block, body=body, start=body_start, cut=cut)

    for item in ordered:
        if entry_key(item) in reserved_keys:
            continue
        separator = 1 if entries else 0
        remaining = limit - used - separator
        if remaining <= 8:
            continue
        fitted = _fit_block(item, root_path, remaining)
        if fitted is None:
            continue
        block, body, body_start, cut = fitted
        entries.append(
            {
                "item": item,
                "block": block,
                "body": body,
                "start": body_start,
                "cut": cut,
            }
        )
        used += len(block.encode("utf-8")) + separator

    rows: list[dict[str, Any]] = []
    for entry in entries:
        item = entry["item"]
        row = item.as_dict()
        body = entry["body"]
        start = int(entry["start"])
        end = start + max(1, len(body.splitlines())) - 1
        anchor = item.anchor
        anchor_line = item.anchor_line
        if not anchor or not _body_has_anchor(body, start, anchor_line, anchor):
            # Term-only windows may carry the best term line in anchor_line.
            # They are fallback, not anchor evidence, so both fields stay 0/""
            # and never enter a real-anchor histogram bucket.
            anchor = ""
            anchor_line = 0
        row["text"] = body
        row["start_line"] = start
        row["end_line"] = end
        row["anchor"] = anchor
        row["anchor_line"] = anchor_line
        row["truncated"] = bool(
            item.truncated
            or entry["cut"]
            or start != item.start_line
            or end != item.end_line
        )
        rows.append(row)

    block_text = "\n".join(entry["block"] for entry in entries)
    bytes_used = len(block_text.encode("utf-8"))
    true_anchor_rows = [row for row in rows if row["anchor"]]
    fallback_rows = [row for row in rows if not row["anchor"]]
    return {
        "anchors": anchors,
        "terms": terms,
        "files": rows,
        "windows": rows,
        "block": block_text,
        "bytes_used": bytes_used,
        "budget_bytes": limit,
        "truncated": bytes_used >= limit,
        "used_ratio": round(bytes_used / limit, 4) if limit else 0.0,
        "candidate_count": len(candidates),
        "necessary_paths": [item.path for item in necessary],
        "reserved_bytes": reserve_size,
        "window_count": len(rows),
        "true_anchor_windows": len(true_anchor_rows),
        "term_fallback_windows": len(fallback_rows),
        "true_anchor_bytes": sum(
            len(row["text"].encode("utf-8")) for row in true_anchor_rows
        ),
        "term_fallback_bytes": sum(
            len(row["text"].encode("utf-8")) for row in fallback_rows
        ),
        "anchor_line_histogram": _histogram(rows),
        "header_fallback_files": [row["path"] for row in rows if not row["anchor_line"]],
    }


__all__ = [
    "DEFAULT_MAX_ANCHORS",
    "DEFAULT_MAX_BLOCK_BYTES",
    "DEFAULT_MAX_FILES",
    "DEFAULT_MAX_LINES",
    "DEFAULT_WINDOW",
    "EvidenceWindow",
    "build_evidence_block",
    "extract_anchors",
    "extract_anchors_with_weights",
    "extract_terms",
    "identifier_tokens",
    "select_context_windows",
    "select_window",
    "select_windows",
    "test_region_start",
    "trim_to_bytes",
]
