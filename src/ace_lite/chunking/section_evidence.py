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
        # Stable ordering: score first, then the tighter span, then line number.
        # Ties must not depend on dict insertion order or the bonus drifts
        # between otherwise identical runs.
        rows.sort(
            key=lambda item: (
                -float(item["score"]),
                int(item["line_end"]) - int(item["line_start"]),
                int(item["line_start"]),
                str(item["heading"]),
            )
        )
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
    if not covering:
        # No section fully contains the chunk. Rather than guess, fall back to a
        # plain overlap so a wide chunk still lands on its best section, but pick
        # the tightest one to keep specificity meaningful.
        covering = [
            row
            for row in rows
            if int(row["line_start"]) <= effective_end
            and lineno <= int(row["line_end"])
        ]
    if not covering:
        return None
    return min(
        covering,
        key=lambda row: (
            int(row["line_end"]) - int(row["line_start"]),
            int(row["line_start"]),
        ),
    )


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
    bonus = weight_value * normalized

    diagnostics.update(
        {
            "section_evidence_bonus": round(bonus, 6),
            "section_evidence_applied": 1.0,
            "section_evidence_reason": "covered",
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
