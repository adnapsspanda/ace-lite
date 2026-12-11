"""Byte-exact patch: separate strict coverage from overlap fallback.

Current behaviour: a chunk that merely touches a section with one line -- or a
chunk spanning the whole parent document -- receives the same full bonus as the
section itself, and all of it is reported as ``covered``. That makes the two
indistinguishable in a replay and lets a one-line overlap outbid the real
section.

After this patch:

* ``covered``          the section's range contains the whole chunk (unchanged,
                       full bonus).
* ``partial_overlap``  the chunk only intersects the section. The bonus is
                       scaled by the fraction of the chunk that lies inside the
                       section, so a one-line touch of an 18-line chunk earns
                       1/18 of the bonus rather than all of it.
* ``no_covering_section`` / ``no_evidence_for_path`` / ``disabled`` unchanged.

Every case still reports ``section_evidence_coverage`` so a replay can tell the
two apart without re-deriving it.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = "src/ace_lite/chunking/section_evidence.py"

COVERING_OLD = '''    covering = [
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
'''

COVERING_NEW = '''    covering = [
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
'''

BONUS_OLD = '''    rank = int(match["rank_in_path"])
    # Rank 1 -> 1.0, rank N -> 1/N. Monotone, bounded, and it never rewards a
    # section for merely existing in a document that happens to be relevant.
    normalized = 1.0 - (rank / denominator) if denominator > 0 else 0.0
    normalized = max(
        SECTION_EVIDENCE_NORMALISED_MIN,
        min(SECTION_EVIDENCE_NORMALISED_MAX, normalized),
    )
    bonus = weight_value * normalized
'''

BONUS_NEW = '''    rank = int(match["rank_in_path"])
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
'''

UPDATE_OLD = '''            "section_evidence_applied": 1.0,
            "section_evidence_reason": "covered",
'''

UPDATE_NEW = '''            "section_evidence_applied": 1.0,
            "section_evidence_reason": (
                "covered" if strictly_covered else "partial_overlap"
            ),
            "section_evidence_coverage": round(coverage, 6),
            "section_evidence_strict": 1.0 if strictly_covered else 0.0,
'''


def main() -> int:
    raw = subprocess.run(
        ["git", "cat-file", "-p", f"HEAD:{TARGET}"],
        capture_output=True,
        check=True,
        cwd=ROOT,
    ).stdout
    text = raw.decode("utf-8")

    for old, new, label in (
        (COVERING_OLD, COVERING_NEW, "covering"),
        (BONUS_OLD, BONUS_NEW, "bonus"),
        (UPDATE_OLD, UPDATE_NEW, "update"),
    ):
        applied = False
        for old_c, new_c in (
            (old, new),
            (old.replace("\n", "\r\n"), new.replace("\n", "\r\n")),
        ):
            if text.count(old_c) == 1:
                text = text.replace(old_c, new_c, 1)
                applied = True
                break
        if not applied:
            raise SystemExit(f"{label}: anchor not unique")

    (ROOT / TARGET).write_bytes(text.encode("utf-8"))
    print(f"rewrote {TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
