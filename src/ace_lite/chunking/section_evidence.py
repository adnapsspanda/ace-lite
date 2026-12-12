"""Section-precise evidence bonuses for prose chunks.

The docs channel already resolves *which section* of a document answers the
query, but its scores only ever reached the chunk layer as ``file_prior`` -- the
whole parent file's prior, handed to every section of that file alike.  That made
the correct section indistinguishable from its neighbours: in the tracked case
``docs/directory-conventions.md`` §1.1 scores 9.684286 while the wrong §2.2 in the
same file scores 7.823130 purely from term overlap, and the file-level prior
(6.423130) is identical for both.

This module turns the docs-channel evidence into a per-section bonus so the
section that carries the answer can outrank its siblings *without* lifting the
entire document.  Every decision below is deliberately conservative:

* The bonus is opt-in.  ``chunk_section_evidence_enabled`` defaults to False and
  the weight defaults to 0.0, so an unchanged configuration produces unchanged
  rankings.
* Only evidence whose line range actually covers the chunk is eligible, and the
  most specific (shortest) covering section wins, so a chunk is never credited
  for a section it merely brushes past.
* A section is credited at most once per chunk.
* The normalised weight is rank-based *within its own document*, not
  magnitude-based across the corpus.  Two sections of one document can score
  28.70 and 28.30 -- both look "certain" on an absolute scale -- yet only the
  better-ranked one should win.  The denominator (how many evidence rows that
  document carries) is reported alongside the bonus so the number is auditable.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

# The normalised bonus lives in [0.0, 1.0]: 1.0 for the document's top-ranked
# section, decaying linearly by rank position.  Range and denominator are both
# reported in ``score_breakdown``.
SECTION_EVIDENCE_NORMALISED_MIN = 0.0
SECTION_EVIDENCE_NORMALISED_MAX = 1.0


def build_section_evidence_index(
    docs_payload: Mapping[str, Any] | None,
) -> dict[str, list[dict[str, Any]]]:
    """Group docs-channel evidence by path, best-ranked first.

    Returns an empty mapping when the docs channel is disabled or produced no
    evidence, which keeps every downstream branch cheap.
    """
    if not isinstance(docs_payload, Mapping):
        return {}
    raw = docs_payload.get("evidence")
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)):
        return {}

    by_path: dict[str, list[dict[str, Any]]] = {}
    for row in raw:
        if not isinstance(row, Mapping):
            continue
        path = str(row.get("path") or "").strip()
        if not path:
            continue
        try:
            line_start = int(row.get("line_start") or 0)
            line_end = int(row.get("line_end") or 0)
            score = float(row.get("score") or 0.0)
        except (TypeError, ValueError):
            continue
        if line_start <= 0 or line_end < line_start:
            continue
        by_path.setdefault(path, []).append(
            {
                "heading": str(row.get("heading") or ""),
                "line_start": line_start,
                "line_end": line_end,
                "score": score,
            }
        )

    for path, rows in by_path.items():
        # Preserve the docs channel's own evidence order (insertion order).
        # The incoming list is already ranked by the fused backends; re-sorting
        # by the *display* score would reshuffle it, because after fusion that
        # score carries the reciprocal-rank weight of whichever backend's row
        # was kept first, not a comparable relevance magnitude. The rank in the
        # evidence list itself is the ranking signal this module needs.
        # Ties must not depend on dict insertion order or the bonus drifts
        # between otherwise identical runs, so the span/line tie-breaks below
        # only ever apply to rows that share an identical (path, order) key --
        # which cannot happen for distinct sections -- hence they are inert
        # safeguards rather than an active reordering.
        for rank, row in enumerate(rows):
            row["rank_in_path"] = rank
        by_path[path] = rows
    return by_path


def _covering_section(
    *,
    rows: Sequence[Mapping[str, Any]],
    lineno: int,
    end_lineno: int,
) -> Mapping[str, Any] | None:
    """Return the most specific section whose line range covers the chunk."""
    if lineno <= 0:
        return None
    effective_end = max(end_lineno, lineno)

    covering = [
        row
        for row in rows
        if int(row["line_start"]) <= lineno and effective_end <= int(row["line_end"])
    ]
    if covering:
        return min(
            covering,
            key=lambda row: (
                int(row["line_end"]) - int(row["line_start"]),
                int(row["line_start"]),
            ),
        )

    # A parent chunk that fully contains evidence rows is credited to its
    # best-ranked contained row. The alternative -- picking the tightest
    # overlap -- credits the parent with a later, weaker sub-row and scales
    # the bonus by that sub-row's tiny span, which is why parent sections
    # lost to their own children on the stage-gate cases. Coverage is still
    # overlap/chunk-span (see _coverage_ratio), so a whole-document chunk
    # containing a small section stays heavily diluted.
    contained = [
        row
        for row in rows
        if lineno <= int(row["line_start"]) and int(row["line_end"]) <= effective_end
    ]
    if contained:
        def _contained_key(row: Mapping[str, Any]) -> tuple[int, int]:
            return (int(row.get("rank_in_path", 999999)), int(row["line_start"]))

        return min(contained, key=_contained_key)

    # No section fully contains the chunk. Fall back to an overlap so a wide
    # chunk still lands on its best section, and pick the tightest one so the
    # choice stays meaningful.
    overlapping = [
        row
        for row in rows
        if int(row["line_start"]) <= effective_end and lineno <= int(row["line_end"])
    ]
    if not overlapping:
        return None
    return min(
        overlapping,
        key=lambda row: (
            int(row["line_end"]) - int(row["line_start"]),
            int(row["line_start"]),
        ),
    )


def _coverage_ratio(
    *,
    row: Mapping[str, Any],
    lineno: int,
    end_lineno: int,
) -> float:
    """Fraction of the chunk that lies inside the section's range."""
    chunk_start = max(1, int(lineno))
    chunk_end = max(chunk_start, int(end_lineno))
    overlap_start = max(chunk_start, int(row["line_start"]))
    overlap_end = min(chunk_end, int(row["line_end"]))
    if overlap_end < overlap_start:
        return 0.0
    chunk_span = chunk_end - chunk_start + 1
    if chunk_span <= 0:
        return 0.0
    return min(1.0, (overlap_end - overlap_start + 1) / chunk_span)


def resolve_section_evidence_bonus(
    *,
    path: str,
    lineno: int,
    end_lineno: int,
    section_evidence: Mapping[str, Sequence[Mapping[str, Any]]] | None,
    weight: float,
) -> dict[str, Any]:
    """Compute the additive bonus for one chunk.

    The returned mapping always carries the diagnostic fields, even when the
    bonus is zero, so a replay can tell "feature off" from "no evidence" from
    "evidence present but not covering".
    """
    weight_value = float(weight or 0.0)
    diagnostics: dict[str, Any] = {
        "section_evidence_bonus": 0.0,
        "section_evidence_applied": 0.0,
        "section_evidence_reason": "disabled",
        "section_evidence_heading": "",
        "section_evidence_line_start": 0,
        "section_evidence_line_end": 0,
        "section_evidence_rank_in_path": -1,
        "section_evidence_denominator": 0,
        "section_evidence_normalized": 0.0,
        "section_evidence_normalized_min": SECTION_EVIDENCE_NORMALISED_MIN,
        "section_evidence_normalized_max": SECTION_EVIDENCE_NORMALISED_MAX,
    }
    if weight_value <= 0.0:
        return diagnostics
    rows = (section_evidence or {}).get(str(path or "").strip())
    if not rows:
        diagnostics["section_evidence_reason"] = "no_evidence_for_path"
        return diagnostics

    match = _covering_section(rows=rows, lineno=int(lineno), end_lineno=int(end_lineno))
    if match is None:
        diagnostics["section_evidence_reason"] = "no_covering_section"
        return diagnostics

    denominator = len(rows)
    rank = int(match["rank_in_path"])
    # Rank 1 -> 1.0, rank N -> 1/N. Monotone, bounded, and it never rewards a
    # section for merely existing in a document that happens to be relevant.
    normalized = 1.0 - (rank / denominator) if denominator > 0 else 0.0
    normalized = max(
        SECTION_EVIDENCE_NORMALISED_MIN,
        min(SECTION_EVIDENCE_NORMALISED_MAX, normalized),
    )

    coverage = _coverage_ratio(
        row=match, lineno=int(lineno), end_lineno=int(end_lineno)
    )
    strictly_covered = coverage >= 1.0
    # An overlapping-but-not-contained chunk used to earn the whole bonus, so a
    # one-line touch of a long chunk could outbid the real section. Scale it by
    # how much of the chunk the section actually explains.
    bonus = weight_value * normalized * coverage

    diagnostics.update(
        {
            "section_evidence_bonus": round(bonus, 6),
            "section_evidence_applied": 1.0,
            "section_evidence_reason": (
                "covered" if strictly_covered else "partial_overlap"
            ),
            "section_evidence_coverage": round(coverage, 6),
            "section_evidence_strict": 1.0 if strictly_covered else 0.0,
            "section_evidence_heading": str(match["heading"]),
            "section_evidence_line_start": int(match["line_start"]),
            "section_evidence_line_end": int(match["line_end"]),
            "section_evidence_rank_in_path": rank,
            "section_evidence_denominator": denominator,
            "section_evidence_normalized": round(normalized, 6),
        }
    )
    return diagnostics


__all__ = [
    "SECTION_EVIDENCE_NORMALISED_MAX",
    "SECTION_EVIDENCE_NORMALISED_MIN",
    "build_section_evidence_index",
    "resolve_section_evidence_bonus",
]
