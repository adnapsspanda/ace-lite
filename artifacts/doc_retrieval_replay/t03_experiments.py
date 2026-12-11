"""Single-variable experiments for T-03.

Each experiment changes exactly one knob and reports whether the target section
moves into the 8-row evidence window. Nothing here is merged; the point is to
find out which knob actually binds before touching production code.

E1  evidence window size (max_sections 8 -> 24)
    Tests "the 8-row window is the truncation" for doc-crate-inventory, whose
    target ranks 50 in the full pool.

E2  FTS candidate limit (96 -> 400)
    Tests "the 96-row FTS slice is the truncation" for
    doc-dependency-direction, whose target ranks 322.

E3  file promotion
    For doc-lib-rs-rules the section already reaches the window; this checks
    whether the parent file then fails to enter the top-k file list.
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
        "anchor": "2.1",
        "path": "docs/directory-conventions.md",
    },
    {
        "case_id": "doc-dependency-direction",
        "query": "which dependency directions between crates are allowed",
        "anchor": "3. 依赖方向",
        "path": "docs/directory-conventions.md",
    },
    {
        "case_id": "doc-lib-rs-rules",
        "query": "what are the rules for lib.rs in a crate",
        "anchor": "4.1",
        "path": "docs/directory-conventions.md",
    },
)


def _rank_and_locate(
    *,
    root: str,
    target: dict[str, Any],
) -> tuple[list[dict[str, Any]], int, float | None]:
    import ace_lite.index_stage.docs_channel as dc
    from ace_lite.index_stage.terms import extract_terms

    sections, *_ = dc._load_sections(
        root=Path(root), max_files=160, max_section_chars=2600
    )
    terms = extract_terms(query=target["query"], memory_stage={})
    tokens = dc._build_query_tokens(query=target["query"], terms=list(terms))
    rows = dc._rank_sections(
        sections=sections, query_tokens=tokens, intent_weight=1.0
    )
    rank = 0
    score = None
    for idx, row in enumerate(rows):
        if str(row.get("path") or "") != target["path"]:
            continue
        heading = str(row.get("heading_path") or "") + " " + str(row.get("heading") or "")
        if target["anchor"] in heading:
            rank = idx + 1
            score = float(row.get("score") or 0.0)
            break
    return rows, rank, score


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: t03_experiments.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    experiments: dict[str, Any] = {}

    # E1: evidence window 8 -> 24.
    e1 = []
    for target in TARGETS:
        rows, rank, score = _rank_and_locate(root=root, target=target)
        in8 = 0 < rank <= 8
        in24 = 0 < rank <= 24
        e1.append(
            {
                "case_id": target["case_id"],
                "rank": rank,
                "score": score,
                "in_window_8": in8,
                "in_window_24": in24,
                "window_change_helps": (not in8) and in24,
            }
        )
    experiments["E1_evidence_window_8_to_24"] = e1

    # E2: FTS slice 96 -> 400. Only matters when rank is between the two.
    e2 = []
    for target in TARGETS:
        rows, rank, score = _rank_and_locate(root=root, target=target)
        e2.append(
            {
                "case_id": target["case_id"],
                "rank": rank,
                "in_fts_96": 0 < rank <= 96,
                "in_fts_400": 0 < rank <= 400,
                "fts_change_helps": (not (0 < rank <= 96)) and (0 < rank <= 400),
            }
        )
    experiments["E2_fts_slice_96_to_400"] = e2

    # E3: does the section that already ranks in-window get its file promoted?
    from ace_lite.cli_app.orchestrator_factory import run_plan

    e3 = []
    for target in TARGETS:
        index = run_plan(
            root=root,
            repo="dsh-rust",
            skills_dir=str(Path(root) / "skills"),
            top_k_files=8,
            chunk_disclosure="refs",
            retrieval_policy="doc_intent",
            query=target["query"],
        )["index"]
        files = [str(r.get("path") or "") for r in index.get("candidate_files", [])]
        evidence = (index.get("docs") or {}).get("evidence") or []
        ev_has = any(
            str(r.get("path") or "") == target["path"]
            and target["anchor"] in str(r.get("heading_path") or "")
            for r in evidence
        )
        e3.append(
            {
                "case_id": target["case_id"],
                "policy": "doc_intent (forced)",
                "truth_file_in_top8": target["path"] in files,
                "truth_file_rank": (
                    files.index(target["path"]) + 1 if target["path"] in files else 0
                ),
                "section_in_evidence": ev_has,
                "top8_files": files,
                "lost_at": (
                    "file_promotion"
                    if ev_has and target["path"] not in files
                    else "section_recall"
                    if not ev_has
                    else "delivered"
                ),
            }
        )
    experiments["E3_file_promotion_with_doc_intent_forced"] = e3

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(experiments, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print("E1  evidence window 8 -> 24")
    for row in e1:
        print(
            f"   {row['case_id']:30} rank={row['rank']:>4} "
            f"in8={row['in_window_8']!s:5} in24={row['in_window_24']!s:5} "
            f"helps={row['window_change_helps']}"
        )
    print("\nE2  FTS slice 96 -> 400")
    for row in e2:
        print(
            f"   {row['case_id']:30} rank={row['rank']:>4} "
            f"in96={row['in_fts_96']!s:5} in400={row['in_fts_400']!s:5} "
            f"helps={row['fts_change_helps']}"
        )
    print("\nE3  file promotion (doc_intent forced)")
    for row in e3:
        print(
            f"   {row['case_id']:30} file_in_top8={row['truth_file_in_top8']!s:5} "
            f"rank={row['truth_file_rank']} section_evi={row['section_in_evidence']!s:5} "
            f"-> {row['lost_at']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
