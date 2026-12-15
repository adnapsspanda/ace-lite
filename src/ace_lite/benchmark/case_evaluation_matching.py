"""Tokenization and hit-matching helpers for benchmark case evaluation."""

from __future__ import annotations

from typing import Any


def tokenize(text: str) -> set[str]:
    tokens = [
        item.strip().lower()
        for item in text.replace("/", " ").replace(".", " ").split()
    ]
    result = {token for token in tokens if token}
    # '_' and '-' are word boundaries in file names just like '/' and '.':
    # an expectation declared as a word root ("cache", "index") must be able
    # to match "docs_channel_cache" / "index_stage". Keep the raw compound
    # token too, so compound expectations ("docs_channel") still match.
    for token in list(result):
        for part in token.replace("-", "_").split("_"):
            if part:
                result.add(part)
    return result


def _expected_parts(value: str) -> set[str]:
    """Constituent word parts an expected key requires a candidate to contain.

    ``tokenize`` keeps a raw compound (``validate_token``) alongside its
    parts (``validate``, ``token``) so a word-root expectation ("cache") can
    match ``docs_channel_cache``. Matching must then require *every* part of
    a compound expectation: ``token.py`` alone satisfies "token" but not
    "validate_token". Single-word expectations are unaffected.
    """
    parts: set[str] = set()
    for token in str(value or "").lower().replace("/", " ").replace(".", " ").split():
        for part in token.replace("-", "_").split("_"):
            if part:
                parts.add(part)
    return parts


def _raw_tokens(text: str) -> set[str]:
    """Legacy tokenization: split on '/' and '.' only, keep '_' compounds intact."""
    return {
        item.strip().lower()
        for item in text.replace("/", " ").replace(".", " ").split()
        if item.strip()
    }


def _expected_matches(key: str, *, raw_tokens: set[str], split_tokens: set[str]) -> bool:
    """Whether one expected key is satisfied by a candidate's tokens.

    Path-like expectations (containing '/' or '.') keep the legacy
    any-token-overlap semantics that existing matrix thresholds and
    baselines were calibrated against. Word expectations (concept roots
    and symbol names) require every constituent part to be present in the
    split token set, so "cache" matches ``docs_channel_cache`` while
    "validate_token" is not satisfied by ``token.py`` alone.
    """
    normalized = str(key or "").strip().lower()
    if not normalized:
        return False
    if "/" in normalized or "." in normalized:
        return bool(_raw_tokens(normalized) & raw_tokens)
    parts = _expected_parts(normalized)
    return bool(parts) and parts.issubset(split_tokens)


def collect_candidate_match_details(
    *,
    top_candidates: list[Any],
    expected: list[str],
    top_k: int,
) -> dict[str, Any]:
    candidate_text = " ".join(
        str(item.get("path", "")) + " " + str(item.get("module", ""))
        for item in top_candidates
        if isinstance(item, dict)
    )
    candidate_tokens = tokenize(candidate_text)
    candidate_raw_tokens = _raw_tokens(candidate_text)

    expected_hits = [
        key
        for key in expected
        if _expected_matches(
            key, raw_tokens=candidate_raw_tokens, split_tokens=candidate_tokens
        )
    ]
    recall_hit = 1.0 if expected and expected_hits else 0.0
    # AE@k ("all evidence at k"): recall_hit above is 1.0 as soon as ANY expected
    # key appears, so it saturates at 1.0 on this project's case set and cannot
    # detect regressions. AE@k requires every expected key to appear inside the
    # same top-k window, which restores a usable margin. Kept alongside
    # recall_hit rather than replacing it so historical reports stay comparable.
    ae_at_k = (
        1.0
        if expected and len(expected_hits) == len(expected)
        else 0.0
    )
    missing_expected_keys = [
        key for key in expected if key not in set(expected_hits)
    ]

    relevant_candidates = 0
    first_hit_rank: int | None = None
    relevant_candidate_paths: list[str] = []
    noise_candidate_paths: list[str] = []
    candidate_matches: list[dict[str, Any]] = []
    for idx, item in enumerate(top_candidates):
        if not isinstance(item, dict):
            continue
        path = str(item.get("path", "") or "")
        text = f"{path} {item.get('module', '')}"
        token_set = tokenize(text)
        raw_token_set = _raw_tokens(text)
        matched = [
            key
            for key in expected
            if _expected_matches(
                key, raw_tokens=raw_token_set, split_tokens=token_set
            )
        ]
        if matched:
            relevant_candidates += 1
            relevant_candidate_paths.append(path)
            if first_hit_rank is None:
                first_hit_rank = idx + 1
        else:
            noise_candidate_paths.append(path)
        candidate_matches.append({"path": path, "matched_expected_keys": matched})

    denominator = max(1, min(top_k, len(top_candidates)) if top_candidates else top_k)
    precision = relevant_candidates / denominator
    noise = max(0.0, 1.0 - precision)
    hit_at_1 = 1.0 if first_hit_rank == 1 else 0.0
    reciprocal_rank = (1.0 / float(first_hit_rank)) if first_hit_rank else 0.0
    return {
        "expected_hits": expected_hits,
        "missing_expected_keys": missing_expected_keys,
        "recall_hit": recall_hit,
        "ae_at_k": ae_at_k,
        "relevant_candidates": relevant_candidates,
        "first_hit_rank": first_hit_rank,
        "relevant_candidate_paths": relevant_candidate_paths,
        "noise_candidate_paths": noise_candidate_paths,
        "candidate_matches": candidate_matches,
        "precision": precision,
        "utility": recall_hit,
        "noise": noise,
        "hit_at_1": hit_at_1,
        "reciprocal_rank": reciprocal_rank,
    }


def collect_chunk_match_details(
    *,
    top_chunks: list[Any],
    expected: list[str],
) -> dict[str, Any]:
    chunk_text = " ".join(
        f"{item.get('path', '')} {item.get('qualified_name', '')} {item.get('signature', '')}"
        for item in top_chunks
        if isinstance(item, dict)
    )
    chunk_tokens = tokenize(chunk_text)
    chunk_raw_tokens = _raw_tokens(chunk_text)
    chunk_hits = [
        key
        for key in expected
        if _expected_matches(
            key, raw_tokens=chunk_raw_tokens, split_tokens=chunk_tokens
        )
    ]
    return {
        "chunk_hits": chunk_hits,
        "chunk_hit_at_k": 1.0 if expected and chunk_hits else 0.0,
    }


__all__ = [
    "collect_candidate_match_details",
    "collect_chunk_match_details",
    "tokenize",
]
