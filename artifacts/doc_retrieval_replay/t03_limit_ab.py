"""A/B the FTS candidate limit by slicing the full production ranking.

The mirror backend needs a sqlite path, so patching it in isolation silently
returns nothing. Instead rank the whole pool with the production ranker and take
prefixes of the size each limit would yield -- which is exactly what the limit
does, since it only truncates the ranked list.

Reports, per case and per limit, the target's rank within the returned slice and
whether it would land in the 8-row evidence window.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

LIMITS = (96, 192, 400, 1000)
MAX_SECTIONS = 8

PROBES: tuple[dict[str, Any], ...] = (
    ("doc-crate-inventory", "what crates exist in the workspace", "2.1"),
    ("doc-dependency-direction", "which dependency directions between crates are allowed", "3. 依赖方向"),
    ("doc-lib-rs-rules", "what are the rules for lib.rs in a crate", "4.1"),
    ("doc-stage-gate", "which directory is allowed to exist at each stage of the migration", "7. 阶段门"),
    ("core-crate-naming", "why can the core crate not be named core and what package name is used instead", "1.1 `core`"),
    ("doc-session-store-naming", "why is the session-store directory name different from its package name", "1.2"),
)


def full_ranking(root: str, query: str) -> list[dict[str, Any]]:
    import ace_lite.index_stage.docs_channel as dc
    from ace_lite.index_stage.terms import extract_terms

    sections, *_ = dc._load_sections(
        root=Path(root), max_files=160, max_section_chars=2600
    )
    terms = extract_terms(query=query, memory_stage={})
    tokens = dc._build_query_tokens(query=query, terms=list(terms))
    return dc._rank_sections(
        sections=sections, query_tokens=tokens, intent_weight=1.0
    )


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: t03_limit_ab.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    report = {}
    for case_id, query, anchor in PROBES:
        rows = full_ranking(root, query)
        rank = 0
        for idx, row in enumerate(rows):
            heading = str(row.get("heading_path") or "") + " " + str(row.get("heading") or "")
            if anchor in heading:
                rank = idx + 1
                break
        report[case_id] = {
            "pool": len(rows),
            "absolute_rank": rank,
            "by_limit": {
                str(limit): {
                    "visible": 0 < rank <= limit,
                    "in_evidence_window": 0 < rank <= MAX_SECTIONS,
                }
                for limit in LIMITS
            },
        }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"{'case':32} {'pool':>5} {'rank':>5}  " + " ".join(f"{l:>8}" for l in LIMITS))
    for case_id, data in report.items():
        cells = []
        for limit in LIMITS:
            visible = data["by_limit"][str(limit)]["visible"]
            cells.append("visible" if visible else "cut")
        print(
            f"{case_id:32} {data['pool']:>5} {data['absolute_rank']:>5}  "
            + " ".join(f"{c:>8}" for c in cells)
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
