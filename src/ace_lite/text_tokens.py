from __future__ import annotations

import re

_TOKEN_SPLIT_RE = re.compile(r"[^a-zA-Z0-9_]+")
_CAMEL_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z]|[0-9]|$)|[A-Z]?[a-z]+|[0-9]+")
_CJK_RUN_RE = re.compile(r"[一-鿿]+")


def cjk_bigrams(text: str) -> list[str]:
    """Character bigrams of each CJK run (same segmentation as the docs index)."""
    terms: list[str] = []
    for run in _CJK_RUN_RE.findall(str(text or "")):
        if len(run) >= 2:
            terms.extend(run[index : index + 2] for index in range(len(run) - 1))
        elif run:
            terms.append(run)
    return terms


def expand_cjk_for_fts(text: str) -> str:
    """Append space-separated CJK bigrams so FTS5 unicode61 can match them.

    FTS5's default tokenizer keeps a run of Han characters as one token, so a
    query bigram such as "文档" never matches the indexed token
    "文档通道如何加载章节". Keeping the original text preserves whole-run
    matches; the appended bigrams make the bigram queries matchable.
    """
    raw = str(text or "")
    bigrams = cjk_bigrams(raw)
    if not bigrams:
        return raw
    return raw + " " + " ".join(bigrams)


def code_tokens(
    text: str,
    *,
    min_len: int = 2,
    max_tokens: int = 64,
) -> list[str]:
    """Return a stable, code-aware list of lowercase tokens.

    Examples:
    - "getUserById" -> ["getuserbyid", "get", "user", "by", "id"]
    - "get_user_by_id" -> ["get_user_by_id", "get", "user", "by", "id"]
    - "internal/app/api" -> ["internal", "app", "api"]
    """
    normalized = str(text or "").strip()
    if not normalized:
        return []

    threshold = max(1, int(min_len))
    limit = max(1, int(max_tokens))

    parts = [part for part in _TOKEN_SPLIT_RE.split(normalized) if part]
    tokens: list[str] = []
    seen: set[str] = set()

    def add(value: str) -> None:
        candidate = str(value or "").strip().lower()
        if not candidate or len(candidate) < threshold:
            return
        if candidate in seen:
            return
        seen.add(candidate)
        tokens.append(candidate)

    for part in parts:
        add(part)
        for frag in _CAMEL_RE.findall(part):
            add(frag)
        if len(tokens) >= limit:
            break

    return tokens[:limit]


def code_token_set(
    text: str,
    *,
    min_len: int = 2,
    max_tokens: int = 64,
) -> set[str]:
    return set(code_tokens(text, min_len=min_len, max_tokens=max_tokens))


__all__ = [
    "cjk_bigrams",
    "code_token_set",
    "code_tokens",
    "expand_cjk_for_fts",
]

