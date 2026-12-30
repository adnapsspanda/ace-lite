"""Lexical content signal for ``plan-quick`` candidate selection.

The hybrid ranker already reads file symbols when it builds its BM25 document,
but its score is only used to produce the shortlist.  ``build_plan_quick`` then
truncates that shortlist to the pool (24 by default) and re-scores the survivors
with ``score_plan_quick_rows``, whose lexical channel is disabled on the default
path (``lexical_boost_per_hit=0.0``).  A file that merely *mentions* the right
symbol in a docstring therefore never reaches the final ranking.

This module adds one narrow channel: code-shaped query terms (``snake_case``,
``camelCase``, ``PascalCase``) and repo symbol names that occur in a file's
symbols, imports, references, comments, or string literals receive a bounded
bonus.  The bonus is applied ONCE, to the candidate score before the pool
truncation, so the final ranking keeps the contribution without counting it a
second time.

The channel is off by default.  Switch it on with
``ACE_LITE_PLAN_QUICK_CONTENT_BOOST=1`` or ``--content-boost``.
"""

from __future__ import annotations

import os
import re
from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import Any

from ace_lite.index_stage.priors import _is_test_path
from ace_lite.text_tokens import code_tokens

ENV_SWITCH = "ACE_LITE_PLAN_QUICK_CONTENT_BOOST"
ENV_PER_TERM = "ACE_LITE_PLAN_QUICK_CONTENT_BOOST_PER_TERM"
ENV_PER_SUBTERM = "ACE_LITE_PLAN_QUICK_CONTENT_BOOST_PER_SUBTERM"
ENV_PER_LITERAL = "ACE_LITE_PLAN_QUICK_CONTENT_BOOST_PER_LITERAL"
ENV_LITERAL_PAIR_BONUS = "ACE_LITE_PLAN_QUICK_CONTENT_BOOST_LITERAL_PAIR_BONUS"
ENV_CAP = "ACE_LITE_PLAN_QUICK_CONTENT_BOOST_CAP"
ENV_DF_CAP = "ACE_LITE_PLAN_QUICK_CONTENT_BOOST_DF_CAP"
ENV_MIN_TERM_LEN = "ACE_LITE_PLAN_QUICK_CONTENT_BOOST_MIN_TERM_LEN"
ENV_REACH_FACTOR = "ACE_LITE_PLAN_QUICK_CONTENT_BOOST_REACH_FACTOR"

_QUERY_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_TRUE_VALUES = frozenset({"1", "true", "yes", "on"})
_MAX_TERMS = 16


@dataclass(frozen=True, slots=True)
class ContentBoostSettings:
    """Tunables for the content channel.  Defaults are the design values."""

    enabled: bool = False
    per_term: float = 2.0
    per_subterm: float = 0.5
    per_literal: float = 2.0
    literal_pair_bonus: float = 0.5
    cap: float = 6.0
    min_term_len: int = 4
    df_cap: float = 0.10
    reach_factor: int = 4

    def normalized(self) -> ContentBoostSettings:
        return ContentBoostSettings(
            enabled=bool(self.enabled),
            per_term=max(0.0, float(self.per_term)),
            per_subterm=max(0.0, float(self.per_subterm)),
            per_literal=max(0.0, float(self.per_literal)),
            literal_pair_bonus=max(0.0, float(self.literal_pair_bonus)),
            cap=max(0.0, float(self.cap)),
            min_term_len=max(1, int(self.min_term_len)),
            df_cap=min(1.0, max(0.0, float(self.df_cap))),
            reach_factor=max(1, int(self.reach_factor)),
        )


@dataclass(frozen=True, slots=True)
class ContentTerm:
    """One query term, keeping both the surface form and its code-aware parts."""

    surface: str
    tokens: tuple[str, ...]
    code_shaped: bool

    @property
    def display(self) -> str:
        return self.surface


@dataclass(frozen=True, slots=True)
class RepoContentVocabulary:
    """Per-file token sets plus document frequencies over the whole index."""

    file_terms: dict[str, frozenset[str]] = field(default_factory=dict)
    file_literals: dict[str, frozenset[str]] = field(default_factory=dict)
    document_frequency: dict[str, int] = field(default_factory=dict)
    file_count: int = 0
    symbol_vocab: frozenset[str] = frozenset()

    def df_ratio(self, token: str) -> float:
        if self.file_count <= 0:
            return 0.0
        return float(self.document_frequency.get(token, 0)) / float(self.file_count)


def _env_float(name: str, default: float) -> float:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return float(str(raw).strip())
    except ValueError:
        return default


def _env_int(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None or not str(raw).strip():
        return default
    try:
        return int(float(str(raw).strip()))
    except ValueError:
        return default


def content_boost_requested(explicit: bool | None = None) -> bool:
    """Resolve the switch: explicit argument wins, otherwise the env var."""

    if explicit is not None:
        return bool(explicit)
    raw = str(os.environ.get(ENV_SWITCH, "") or "").strip().lower()
    return raw in _TRUE_VALUES


def settings_from_env(explicit: bool | None = None) -> ContentBoostSettings:
    return ContentBoostSettings(
        enabled=content_boost_requested(explicit),
        per_term=_env_float(ENV_PER_TERM, 2.0),
        per_subterm=_env_float(ENV_PER_SUBTERM, 0.5),
        per_literal=_env_float(ENV_PER_LITERAL, 2.0),
        literal_pair_bonus=_env_float(ENV_LITERAL_PAIR_BONUS, 0.5),
        cap=_env_float(ENV_CAP, 6.0),
        min_term_len=_env_int(ENV_MIN_TERM_LEN, 4),
        df_cap=_env_float(ENV_DF_CAP, 0.10),
        reach_factor=_env_int(ENV_REACH_FACTOR, 4),
    ).normalized()


def _is_code_shaped(raw: str) -> bool:
    if "_" in raw:
        return True
    if any(ch.isdigit() for ch in raw):
        return True
    return any(ch.isupper() for ch in raw[1:])


def _iter_entry_dicts(value: Any) -> Iterable[dict[str, Any]]:
    if not isinstance(value, list):
        return
    for item in value:
        if isinstance(item, dict):
            yield item


def _iter_literal_strings(entry: dict[str, Any]) -> Iterable[str]:
    raw = entry.get("literals")
    if not isinstance(raw, list):
        return
    for item in raw:
        if isinstance(item, str) and item.strip():
            yield item


def _add_tokens(target: set[str], text: Any, *, min_len: int) -> None:
    if not isinstance(text, str) or not text.strip():
        return
    target.update(code_tokens(text, min_len=min_len, max_tokens=32))


def _build_file_terms(entry: dict[str, Any], *, min_len: int) -> set[str]:
    tokens: set[str] = set()

    path = entry.get("path")
    module = entry.get("module")
    _add_tokens(tokens, path, min_len=min_len)
    _add_tokens(tokens, module, min_len=min_len)

    for symbol in _iter_entry_dicts(entry.get("symbols")):
        _add_tokens(tokens, symbol.get("name"), min_len=min_len)
        _add_tokens(tokens, symbol.get("qualified_name"), min_len=min_len)
    for item in _iter_entry_dicts(entry.get("imports")):
        _add_tokens(tokens, item.get("module"), min_len=min_len)
        _add_tokens(tokens, item.get("name"), min_len=min_len)
    for item in _iter_entry_dicts(entry.get("references")):
        _add_tokens(tokens, item.get("name"), min_len=min_len)
        _add_tokens(tokens, item.get("qualified_name"), min_len=min_len)
    for item in _iter_entry_dicts(entry.get("comments")):
        _add_tokens(tokens, item.get("text"), min_len=min_len)
    return tokens


def _build_file_literals(entry: dict[str, Any], *, min_len: int) -> set[str]:
    tokens: set[str] = set()
    for literal in _iter_literal_strings(entry):
        normalized = " ".join(literal.split())
        if not normalized:
            continue
        lowered = normalized.lower()
        # Keep the whole literal so a query naming "precision_at_k" matches the
        # literal even when tokenisation would split it.
        if 3 <= len(lowered) <= 64 and not any(ch.isspace() for ch in lowered):
            tokens.add(lowered)
        tokens.update(code_tokens(lowered, min_len=min_len, max_tokens=24))
    return tokens


def _build_symbol_vocab(files_map: dict[str, Any], *, min_len: int) -> frozenset[str]:
    vocab: set[str] = set()
    for entry in files_map.values():
        if not isinstance(entry, dict):
            continue
        for symbol in _iter_entry_dicts(entry.get("symbols")):
            for key in ("name", "qualified_name"):
                value = symbol.get(key)
                if not isinstance(value, str) or not value.strip():
                    continue
                lowered = value.strip().lower()
                if len(lowered) >= min_len:
                    vocab.add(lowered)
                vocab.update(code_tokens(lowered, min_len=min_len, max_tokens=16))
    return frozenset(vocab)


def build_repo_content_vocabulary(
    files_map: dict[str, Any],
    *,
    min_term_len: int = 4,
) -> RepoContentVocabulary:
    """Collect token sets and document frequencies for the current index."""

    min_len = max(1, int(min_term_len))
    file_terms: dict[str, frozenset[str]] = {}
    file_literals: dict[str, frozenset[str]] = {}
    df: dict[str, int] = {}
    for path, entry in files_map.items():
        if not isinstance(entry, dict):
            continue
        terms = _build_file_terms(entry, min_len=min_len)
        literals = _build_file_literals(entry, min_len=min_len)
        file_terms[path] = frozenset(terms)
        file_literals[path] = frozenset(literals)
        for token in terms | literals:
            df[token] = df.get(token, 0) + 1
    return RepoContentVocabulary(
        file_terms=file_terms,
        file_literals=file_literals,
        document_frequency=df,
        file_count=len(file_terms),
        symbol_vocab=_build_symbol_vocab(files_map, min_len=min_len),
    )


def extract_content_terms(
    query: str,
    *,
    symbol_vocab: frozenset[str],
    document_frequency: dict[str, int] | None = None,
    file_count: int = 0,
    settings: ContentBoostSettings | None = None,
) -> list[ContentTerm]:
    """Extract query terms worth checking against the content index.

    Plain lowercase words are admitted only when the repository actually uses
    them as a symbol, and only when they are not so common that matching them
    says nothing (``plan``, ``index``).  Code-shaped tokens are always admitted.
    """

    cfg = (settings or ContentBoostSettings()).normalized()
    terms: list[ContentTerm] = []
    seen: set[str] = set()
    for match in _QUERY_TOKEN_RE.finditer(str(query or "")):
        raw = match.group(0)
        if len(raw) < cfg.min_term_len:
            continue
        surface = raw.lower()
        if surface in seen:
            continue
        code_shaped = _is_code_shaped(raw)
        if not code_shaped:
            if surface not in symbol_vocab:
                continue
            if document_frequency is not None and file_count > 0:
                ratio = float(document_frequency.get(surface, 0)) / float(file_count)
                if ratio > cfg.df_cap:
                    continue
        tokens = tuple(code_tokens(raw, min_len=cfg.min_term_len, max_tokens=_MAX_TERMS))
        if not tokens:
            continue
        seen.add(surface)
        terms.append(ContentTerm(surface=surface, tokens=tokens, code_shaped=code_shaped))
        if len(terms) >= _MAX_TERMS:
            break
    return terms


def score_file_content(
    *,
    path: str,
    terms: list[ContentTerm],
    vocabulary: RepoContentVocabulary,
    settings: ContentBoostSettings | None = None,
) -> tuple[float, tuple[str, ...]]:
    """Return the bounded bonus for one file and the terms that produced it."""

    cfg = (settings or ContentBoostSettings()).normalized()
    if not cfg.enabled or not terms:
        return 0.0, ()
    if _is_test_path(path):
        # Content evidence must not drag test files back over the path penalty.
        return 0.0, ()
    file_terms = vocabulary.file_terms.get(path, frozenset())
    file_literals = vocabulary.file_literals.get(path, frozenset())
    if not file_terms and not file_literals:
        return 0.0, ()

    raw = 0.0
    literal_hits = 0
    matched: list[str] = []
    for term in terms:
        if term.surface in file_terms:
            raw += cfg.per_term
            matched.append(term.surface)
            continue
        if term.surface in file_literals:
            raw += cfg.per_literal
            literal_hits += 1
            matched.append(term.surface)
            continue
        for token in term.tokens:
            if token == term.surface or len(token) < cfg.min_term_len:
                continue
            if token not in file_terms and token not in file_literals:
                continue
            if vocabulary.df_ratio(token) > cfg.df_cap:
                continue
            raw += cfg.per_subterm
            matched.append(term.surface)
            break
    if literal_hits >= 2:
        # Two independent exact string anchors are stronger evidence than one;
        # the pair bonus is bounded by the same cap as the rest of the channel.
        raw += cfg.literal_pair_bonus
    if raw <= 0.0:
        return 0.0, ()
    return min(cfg.cap, raw), tuple(matched)


def apply_content_boost(
    *,
    candidates: list[dict[str, Any]],
    files_map: dict[str, Any],
    terms: list[ContentTerm],
    vocabulary: RepoContentVocabulary,
    settings: ContentBoostSettings,
) -> list[dict[str, Any]]:
    """Return candidates re-scored and re-sorted with the content bonus applied.

    The bonus is written into ``score`` exactly once; the separate
    ``content_boost`` key is observability only and is never added again.
    """

    cfg = settings.normalized()
    boosted: list[dict[str, Any]] = []
    if not cfg.enabled:
        return list(candidates)
    for item in candidates:
        if not isinstance(item, dict):
            continue
        path = str(item.get("path", "") or "")
        if not path:
            continue
        boost, matched = score_file_content(
            path=path,
            terms=terms,
            vocabulary=vocabulary,
            settings=cfg,
        )
        row = dict(item)
        row["score"] = float(item.get("score", 0.0) or 0.0) + float(boost)
        row["content_boost"] = float(boost)
        row["content_terms"] = list(matched)
        boosted.append(row)
    boosted.sort(key=lambda row: (-float(row.get("score", 0.0) or 0.0), str(row.get("path", ""))))
    return boosted


__all__ = [
    "ENV_SWITCH",
    "ContentBoostSettings",
    "ContentTerm",
    "RepoContentVocabulary",
    "apply_content_boost",
    "build_repo_content_vocabulary",
    "content_boost_requested",
    "extract_content_terms",
    "score_file_content",
    "settings_from_env",
]
