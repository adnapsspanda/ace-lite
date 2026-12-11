"""T-03 docs-channel recall probe (corrected).

The first version of this probe measured only the rows the FTS5 backend was
asked to return, so it reported a pool of 81/82 and concluded the target
"was not in the pool". That was wrong: the full section pool is 1825, and the
target sections *are* in it. The real numbers are:

* ``limit = min(len(sections), max(32, max_sections * 12))`` -- with
  ``max_sections=8`` the mirror-FTS5 backend is asked for at most 96 rows, so
  anything ranking below 96 is never seen by the evidence loop at all;
* the evidence loop then keeps ``max_sections`` (8) rows.

So there are two distinct truncations, and the card's three positions have to
be measured against the full pool rather than against the FTS5 return.

This version ranks the entire section pool with the production ranker and
reports, for each target: rank in the full pool, rank against the FTS5 limit,
rank against the 8-row evidence window, and the score gaps at both boundaries.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

TARGETS: tuple[dict[str, Any], ...] = (
    {
        "case_id": "doc-crate-inventory",
        "query": "what crates exist in the workspace",
        "path": "docs/directory-conventions.md",
        "heading_anchor": "2.1",
    },
    {
        "case_id": "doc-dependency-direction",
        "query": "which dependency directions between crates are allowed",
        "path": "docs/directory-conventions.md",
        "heading_anchor": "3. 依赖方向",
    },
    {
        "case_id": "doc-lib-rs-rules",
        "query": "what are the rules for lib.rs in a crate",
        "path": "docs/directory-conventions.md",
        "heading_anchor": "4.1",
    },
    {
        "case_id": "doc-stage-gate",
        "query": "which directory is allowed to exist at each stage of the migration",
        "path": "docs/directory-conventions.md",
        "heading_anchor": "7. 阶段门",
    },
    # Control: this one currently works, so it bounds what a ranking change must
    # not break.
    {
        "case_id": "core-crate-naming (control)",
        "query": "why can the core crate not be named core and what package name is used instead",
        "path": "docs/directory-conventions.md",
        "heading_anchor": "1.1 `core`",
    },
)

MAX_SECTIONS = 8


def _probe(root: str, target: dict[str, Any]) -> dict[str, Any]:
    import ace_lite.index_stage.docs_channel as dc
    from ace_lite.index_stage.terms import extract_terms

    sections, *_ = dc._load_sections(
        root=Path(root), max_files=160, max_section_chars=2600
    )
    terms = extract_terms(query=target["query"], memory_stage={})
    # Mirror production: the docs channel expands query terms through the
    # versioned concept map before tokenising, so a probe that skips this
    # measures a path no caller uses.
    from ace_lite.index_stage.docs_concept_map import expand_query_terms

    expanded_terms, _applied = expand_query_terms([str(t) for t in terms])
    query_tokens = dc._build_query_tokens(query=target["query"], terms=expanded_terms)

    # Rank the WHOLE pool, so the target's true position is visible.
    full = dc._rank_sections(
        sections=sections,
        query_tokens=query_tokens,
        intent_weight=1.0,
    )

    fts_limit = min(len(sections), max(32, MAX_SECTIONS * 12))

    def locate(rows: list[dict[str, Any]]) -> tuple[int, dict[str, Any] | None]:
        for idx, row in enumerate(rows):
            if str(row.get("path") or "") != target["path"]:
                continue
            heading_path = str(row.get("heading_path") or "")
            heading = str(row.get("heading") or "")
            if target["heading_anchor"] in heading_path or target["heading_anchor"] in heading:
                return idx + 1, row
        return 0, None

    rank, row = locate(full)
    fts_slice = full[:fts_limit]
    fts_rank, _ = locate(fts_slice)
    window = full[:MAX_SECTIONS]
    window_rank, _ = locate(window)

    def score_at(rows: list[dict[str, Any]], position: int) -> float | None:
        if 0 < position <= len(rows):
            return round(float(rows[position - 1].get("score") or 0.0), 6)
        return None

    return {
        "case_id": target["case_id"],
        "query": target["query"],
        "anchor": target["heading_anchor"],
        "pool_total": len(full),
        "fts_limit": fts_limit,
        "target_rank_full_pool": rank,
        "target_rank_in_fts_slice": fts_rank,
        "target_rank_in_evidence_window": window_rank,
        "target_score": round(float(row.get("score") or 0.0), 6) if row else None,
        "target_heading": str(row.get("heading") or "") if row else None,
        "target_lines": (
            f"{row.get('line_start')}-{row.get('line_end')}" if row else None
        ),
        "fts_boundary_score": score_at(full, fts_limit),
        "window_boundary_score": score_at(full, MAX_SECTIONS),
        "gap_to_fts_boundary": (
            round(float(score_at(full, fts_limit) or 0.0)
                  - float(row.get("score") or 0.0), 6)
            if row and fts_rank == 0
            else None
        ),
        "lost_at": (
            "never_ranked"
            if rank == 0
            else "fts_limit"
            if fts_rank == 0
            else "evidence_window"
            if window_rank == 0
            else "delivered"
        ),
        "top8": [
            {
                "path": str(r.get("path") or ""),
                "heading": str(r.get("heading") or "")[:44],
                "score": round(float(r.get("score") or 0.0), 4),
            }
            for r in window
        ],
    }


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(
            "usage: t03_docs_recall_probe.py <corpus-root> <output.json>",
            file=sys.stderr,
        )
        return 2
    root, out_path = argv[1], Path(argv[2])

    rows = [_probe(root, target) for target in TARGETS]
    report = {"max_sections": MAX_SECTIONS, "rows": rows}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(
        f"{'case':30} {'pool':>5} {'fts':>4} {'rank':>6} {'inFTS':>6} "
        f"{'inTop8':>7} {'lost_at':>16}  score"
    )
    for row in rows:
        print(
            f"{row['case_id']:30} {row['pool_total']:>5} {row['fts_limit']:>4} "
            f"{row['target_rank_full_pool']:>6} "
            f"{('Y' if row['target_rank_in_fts_slice'] else 'N'):>6} "
            f"{('Y' if row['target_rank_in_evidence_window'] else 'N'):>7} "
            f"{row['lost_at']:>16}  {row['target_score']}"
        )
    print()
    for row in rows:
        if row["lost_at"] != "delivered":
            print(
                f"{row['case_id']}: gap to FTS boundary = {row['gap_to_fts_boundary']}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
