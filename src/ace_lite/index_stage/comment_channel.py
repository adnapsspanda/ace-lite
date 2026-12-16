"""Comment retrieval channel: search source comments as first-class evidence.

Why a separate channel: a Chinese question ("会话状态机在哪里实现") has no
lexical overlap with the ASCII symbol names (`TurnState`), but the file's
module comment says "Turn 状态机" verbatim. If the index carries comments and
nothing searches them, the Chinese concept still cannot be matched.

Design (keeps the concepts-not-answers constraint):
  * Language-agnostic: reads `entry["comments"]` produced by the parser, no
    knowledge of any repository's symbols.
  * A hit scores by (a) direct substring of the query's CJK runs and (b) term
    overlap, so a Chinese comment fragment can win without any zh->en mapping.
  * Results are (path, score) rows only; whether they join the candidate list
    is decided by the caller (keeps this pure and testable).
  * Comments are capped by count and length at index time, so no single prose
    block can dominate: the channel returns a bounded, ranked list.
"""

from __future__ import annotations

from typing import Any

# Minimum CJK run length that counts as a searchable fragment. A 2-char run
# ("状态") appears in too many comments to be a signal; 3+ chars does not.
MIN_CJK_FRAGMENT = 2


def _is_cjk(char: str) -> bool:
    return "\u4e00" <= char <= "\u9fff"


def extract_cjk_fragments(text: str, min_len: int = MIN_CJK_FRAGMENT) -> list[str]:
    """Return CJK runs from `text` (kept whole, plus sliding n-grams).

    Whole runs are what users actually type ("状态机"); n-grams let a longer
    query ("会话状态机在哪里实现") match a shorter comment ("Turn 状态机").
    """

    raw = str(text or "")
    runs: list[str] = []
    current: list[str] = []
    for char in raw:
        if _is_cjk(char):
            current.append(char)
        elif current:
            runs.append("".join(current))
            current = []
    if current:
        runs.append("".join(current))

    fragments: list[str] = []
    for run in runs:
        if len(run) >= min_len:
            fragments.append(run)
        # sliding n-grams (n = max(min_len, 2)) for partial matches
        n = max(min_len, 2)
        if len(run) > n:
            for start in range(0, len(run) - n + 1):
                gram = run[start : start + n]
                if gram not in fragments:
                    fragments.append(gram)
    return fragments


def _entry_comments(entry: dict[str, Any]) -> list[dict[str, Any]]:
    comments = entry.get("comments")
    if not isinstance(comments, list):
        return []
    return [item for item in comments if isinstance(item, dict)]


def _comment_text(comment: dict[str, Any]) -> str:
    return str(comment.get("text") or "")


def score_comments(
    *,
    query: str,
    files_map: dict[str, dict[str, Any]],
    terms: list[str] | None = None,
    max_files: int = 8,
) -> list[dict[str, Any]]:
    """Rank files that have a comment matching the query.

    Scoring (deliberately simple and deterministic):
      * an exact CJK fragment match in one comment: 2.0
      * a term (>= 3 chars) substring in one comment: 1.0
      * module-scoped comment counts 1.25x (language-level orientation is a
        stronger signal than a random inline note)
      * symbol-scoped comment counts 1.1x (it describes a real declaration)

    The best comment per file is used; repeated comments do not accumulate so
    a file full of notes cannot outrank a file whose comment is the answer.
    """

    fragments = extract_cjk_fragments(query)
    normalized_terms = [
        str(term).strip().lower()
        for term in (terms or [])
        if str(term).strip() and len(str(term).strip()) >= 3
    ]
    lowered_query = str(query or "").lower()

    rows: list[dict[str, Any]] = []
    for path, entry in files_map.items():
        if not isinstance(entry, dict):
            continue
        best_comment: dict[str, Any] | None = None
        best_score = 0.0
        for comment in _entry_comments(entry):
            text = _comment_text(comment).lower()
            if not text:
                continue
            score = 0.0
            if fragments and any(fragment in text for fragment in fragments):
                score = max(score, 2.0)
            for term in normalized_terms:
                if term in text:
                    score = max(score, 1.0)
            if lowered_query and lowered_query in text:
                score = max(score, 2.5)
            if score <= 0.0:
                continue
            scope = str(comment.get("scope") or "").lower()
            if scope == "module":
                score *= 1.25
            elif scope == "symbol":
                score *= 1.1
            if score > best_score:
                best_score = score
                best_comment = comment
        if best_comment is None or best_score <= 0.0:
            continue
        rows.append(
            {
                "path": path,
                "score": round(best_score, 4),
                "comment_text": _comment_text(best_comment)[:240],
                "comment_scope": str(best_comment.get("scope") or ""),
                "comment_owner": best_comment.get("owner_symbol"),
                "comment_lineno": int(best_comment.get("lineno") or 0),
            }
        )

    rows.sort(key=lambda row: (-float(row["score"]), str(row["path"])))
    return rows[: max(0, int(max_files))]


__all__ = ["extract_cjk_fragments", "score_comments"]
