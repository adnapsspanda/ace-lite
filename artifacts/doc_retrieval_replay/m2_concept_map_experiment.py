"""M2: measure the concept-map experiment against the full-pool ranking.

Mechanism (a) from the plan: expand query tokens with a versioned en->zh concept
map, then re-rank the whole docs section pool. Nothing is merged; the numbers
decide whether WS-B has a candidate at all.

Reported per case: target rank before and after, whether it enters the 8-row
evidence window, and -- crucially -- whether the code-question guard rail moves.
A mechanism that lifts the docs cases by also lifting unrelated code questions
is not a docs mechanism.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from concept_map import MAPPING_VERSION, expand_terms  # noqa: E402

MAX_SECTIONS = 8

# The two WS-B questions plus the control that currently works.
DOC_CASES: tuple[tuple[str, str, str, str], ...] = (
    (
        "doc-stage-gate",
        "docs/directory-conventions.md",
        "7. 阶段门",
        "which directory is allowed to exist at each stage of the migration",
    ),
    (
        "doc-dependency-direction",
        "docs/directory-conventions.md",
        "3. 依赖方向",
        "which dependency directions between crates are allowed",
    ),
    (
        "doc-crate-inventory",
        "docs/directory-conventions.md",
        "2.1",
        "what crates exist in the workspace",
    ),
    (
        "core-crate-naming (control)",
        "docs/directory-conventions.md",
        "1.1 `core`",
        "why can the core crate not be named core and what package name is used instead",
    ),
    (
        "v2-reuse-grade-b (v2)",
        "docs/dsh-reuse-policy.md",
        "2.2 B 档",
        "what counts as grade B reuse",
    ),
    (
        "v2-web-auth (v2)",
        "docs/c01-web-contract.md",
        "2. 认证方式",
        "how is the web api authenticated",
    ),
)

# Guard rail: a documentation mechanism must not drag these into the docs pool.
CODE_CASES: tuple[tuple[str, str], ...] = (
    ("subagent-delegation-digest", "which function builds the digest that binds a subagent delegation to its summary and workspace"),
    ("mcp-child-reaping", "how is the mcp child process killed and reaped when the server shuts down"),
    ("approval-digest-enforced", "what rejects an approval response whose argument digest changed after the request was raised"),
)


def rank_target(
    *,
    root: str,
    query: str,
    path: str,
    anchor: str,
    expanded_terms: list[str] | None,
) -> tuple[int, float | None, int]:
    import ace_lite.index_stage.docs_channel as dc
    from ace_lite.index_stage.terms import extract_terms

    sections, *_ = dc._load_sections(
        root=Path(root), max_files=160, max_section_chars=2600
    )
    terms = extract_terms(query=query, memory_stage={})
    if expanded_terms is not None:
        # Keep the extraction as-is, then add the mapped concepts -- that is
        # what "inject into the query token stream" means.
        merged = list(dict.fromkeys([*expanded_terms, *[str(t) for t in terms]]))
        tokens = dc._build_query_tokens(query=query, terms=merged)
    else:
        tokens = dc._build_query_tokens(query=query, terms=list(terms))

    rows = dc._rank_sections(
        sections=sections, query_tokens=tokens, intent_weight=1.0
    )
    for idx, row in enumerate(rows):
        if str(row.get("path") or "") != path:
            continue
        heading = str(row.get("heading_path") or "") + " " + str(row.get("heading") or "")
        if anchor in heading:
            return idx + 1, float(row.get("score") or 0.0), len(rows)
    return 0, None, len(rows)


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: m2_concept_map_experiment.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    rows: list[dict[str, Any]] = []
    for case_id, path, anchor, query in DOC_CASES:
        from ace_lite.index_stage.terms import extract_terms

        base_terms = [str(t) for t in extract_terms(query=query, memory_stage={})]
        _expanded, applied = expand_terms(base_terms, extra_per_term=1)
        injected = [t for targets in applied.values() for t in targets]

        before_rank, before_score, pool_b = rank_target(
            root=root, query=query, path=path, anchor=anchor, expanded_terms=None
        )
        after_rank, after_score, pool_a = rank_target(
            root=root,
            query=query,
            path=path,
            anchor=anchor,
            expanded_terms=injected,
        )
        rows.append(
            {
                "case_id": case_id,
                "query": query,
                "applied_expansions": {k: list(v) for k, v in applied.items()},
                "injected": injected,
                "pool": pool_a,
                "rank_before": before_rank,
                "rank_after": after_rank,
                "score_before": before_score,
                "score_after": after_score,
                "in_window_before": 0 < before_rank <= MAX_SECTIONS,
                "in_window_after": 0 < after_rank <= MAX_SECTIONS,
                "improved": (
                    (before_rank == 0 and after_rank > 0)
                    or (after_rank > 0 and after_rank < before_rank)
                ),
            }
        )

    guard: list[dict[str, Any]] = []
    for case_id, query in CODE_CASES:
        from ace_lite.index_stage.terms import extract_terms

        base_terms = [str(t) for t in extract_terms(query=query, memory_stage={})]
        _expanded, applied = expand_terms(base_terms, extra_per_term=1)
        guard.append(
            {
                "case_id": case_id,
                "expansions_that_would_fire": {k: list(v) for k, v in applied.items()},
                "n_expansions": len(applied),
            }
        )

    report = {
        "mapping_version": MAPPING_VERSION,
        "doc_cases": rows,
        "code_guard": guard,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"mapping {MAPPING_VERSION}")
    print(f"{'case':32} {'before':>10} {'after':>10} window")
    for row in rows:
        b = row["rank_before"] if row["rank_before"] else "absent"
        a = row["rank_after"] if row["rank_after"] else "absent"
        win = "Y" if row["in_window_after"] else "N"
        print(
            f"{row['case_id']:32} {str(b):>10} {str(a):>10}   {win}"
            + ("  <- improved" if row["improved"] else "")
        )
    print("\ncode guard (expansions that would fire):")
    for item in guard:
        print(f"  {item['case_id']:30} n={item['n_expansions']} {item['expansions_that_would_fire']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
