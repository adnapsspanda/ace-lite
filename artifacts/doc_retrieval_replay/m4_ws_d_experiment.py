"""M4 / WS-D: single-variable experiments on docs section ranking.

Target: `doc-crate-inventory` ranks 41 in the full pool and the evidence window
is 8, so it is roughly 33 places short. The M3 tokenisation change did not move
it (41 -> 41), which means the token side is not what limits it.

Three knobs, one at a time, all measured on the real ranker:

  D1  heading weight      -- headings count 2.5x today; does raising it help a
                             table-style section whose heading is short?
  D2  heading-path weight -- the ancestor path counts 2.0x; a section under a
                             generic parent may be diluted by it.
  D3  table/body handling -- table rows tokenise poorly; check whether the
                             section's body tokens actually contain the query's
                             mapped concepts.

Nothing is merged; the point is to learn whether any of these binds before
touching production ranking.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

MAX_SECTIONS = 8

TARGETS: tuple[dict[str, Any], ...] = (
    {
        "case_id": "doc-crate-inventory",
        "path": "docs/directory-conventions.md",
        "anchor": "2.1",
        "query": "what crates exist in the workspace",
    },
    {
        "case_id": "doc-stage-gate",
        "path": "docs/directory-conventions.md",
        "anchor": "7. 阶段门",
        "query": "which directory is allowed to exist at each stage of the migration",
    },
    {
        "case_id": "core-crate-naming (control)",
        "path": "docs/directory-conventions.md",
        "anchor": "1.1 `core`",
        "query": "why can the core crate not be named core and what package name is used instead",
    },
)


def rank(
    *,
    sections: list[dict[str, Any]],
    tokens: list[str],
    path: str,
    anchor: str,
) -> tuple[int, float | None]:
    import ace_lite.index_stage.docs_channel as dc

    rows = dc._rank_sections(
        sections=sections, query_tokens=tokens, intent_weight=1.0
    )
    for idx, row in enumerate(rows):
        if str(row.get("path") or "") != path:
            continue
        heading = str(row.get("heading_path") or "") + " " + str(row.get("heading") or "")
        if anchor in heading:
            return idx + 1, float(row.get("score") or 0.0)
    return 0, None


def with_weights(
    sections: list[dict[str, Any]], *, heading_scale: float, path_scale: float
) -> list[dict[str, Any]]:
    """Reweight the token maps: heading/path influence relative to body."""
    out: list[dict[str, Any]] = []
    for section in sections:
        clone = dict(section)
        heading_tokens: dict[str, int] = {}
        for token, count in (section.get("heading_tokens") or {}).items():
            heading_tokens[str(token)] = max(
                1, round(float(count) * heading_scale)
            )
        path_tokens: dict[str, int] = {}
        for token, count in (section.get("heading_path_tokens") or {}).items():
            path_tokens[str(token)] = max(1, round(float(count) * path_scale))
        clone["heading_tokens"] = heading_tokens
        clone["heading_path_tokens"] = path_tokens
        out.append(clone)
    return out


def body_coverage(
    *, sections: list[dict[str, Any]], tokens: list[str], path: str, anchor: str
) -> dict[str, Any]:
    import ace_lite.index_stage.docs_channel as dc

    for section in sections:
        if str(section.get("path") or "") != path:
            continue
        heading = str(section.get("heading_path") or "") + " " + str(
            section.get("heading") or ""
        )
        if anchor not in heading:
            continue
        body = section.get("body_tokens") or {}
        head = section.get("heading_tokens") or {}
        in_body = sorted(t for t in tokens if t in body)
        in_head = sorted(t for t in tokens if t in head)
        return {
            "n_body_tokens": len(body),
            "n_heading_tokens": len(head),
            "matched_in_body": in_body,
            "matched_in_heading": in_head,
            "body_chars": len(str(section.get("body") or "")),
        }
    return {}


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: m4_ws_d_experiment.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    import ace_lite.index_stage.docs_channel as dc
    from ace_lite.index_stage.docs_concept_map import expand_query_terms
    from ace_lite.index_stage.terms import extract_terms

    sections, *_ = dc._load_sections(
        root=Path(root), max_files=160, max_section_chars=2600
    )

    rows = []
    for target in TARGETS:
        terms = [str(t) for t in extract_terms(query=target["query"], memory_stage={})]
        expanded, _applied = expand_query_terms(terms)
        tokens = dc._build_query_tokens(query=target["query"], terms=expanded)

        base_rank, base_score = rank(
            sections=sections,
            tokens=tokens,
            path=target["path"],
            anchor=target["anchor"],
        )
        # D1: heading 2.5x -> 4x
        d1_rank, _ = rank(
            sections=with_weights(sections, heading_scale=1.6, path_scale=1.0),
            tokens=tokens,
            path=target["path"],
            anchor=target["anchor"],
        )
        # D2: heading path 2.0x -> 1x (down-weight the ancestor path)
        d2_rank, _ = rank(
            sections=with_weights(sections, heading_scale=1.0, path_scale=0.5),
            tokens=tokens,
            path=target["path"],
            anchor=target["anchor"],
        )
        coverage = body_coverage(
            sections=sections,
            tokens=tokens,
            path=target["path"],
            anchor=target["anchor"],
        )
        rows.append(
            {
                "case_id": target["case_id"],
                "anchor": target["anchor"],
                "tokens": tokens,
                "rank_baseline": base_rank,
                "score_baseline": base_score,
                "rank_heading_boost": d1_rank,
                "rank_path_downweight": d2_rank,
                "coverage": coverage,
            }
        )

    report = {"rows": rows}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"{'case':30} {'base':>6} {'D1_head':>8} {'D2_path':>8}")
    for row in rows:
        print(
            f"{row['case_id']:30} {row['rank_baseline'] or 'absent':>6} "
            f"{row['rank_heading_boost'] or 'absent':>8} "
            f"{row['rank_path_downweight'] or 'absent':>8}"
        )
    print()
    for row in rows:
        cov = row["coverage"]
        if not cov:
            print(f"{row['case_id']}: section not found")
            continue
        print(f"{row['case_id']}:")
        print(f"   body tokens={cov['n_body_tokens']} heading tokens={cov['n_heading_tokens']}")
        print(f"   matched in body={cov['matched_in_body']}")
        print(f"   matched in heading={cov['matched_in_heading']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
