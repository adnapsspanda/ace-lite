"""Section-delivery diagnosis for the remaining docs misses.

Read-only over a cold corpus. Reports, per case and disclosure mode, where
the target section sits in (a) docs evidence and (b) candidate chunks, plus
the chunk fields the gate actually evaluates. Direct-call section ranking is
reported separately and only for relative/all-file context.
"""
from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "src"))

from cases_frozen import DOCS_CASES, MIXED_CASES, VERDICT_QUERIES  # noqa: E402
from known_ceilings import prepare  # noqa: E402

CASE_IDS = (
    "doc-crate-inventory",
    "doc-dependency-direction",
    "doc-stage-gate",
    "mixed-layout-gate-and-script",
)


def main() -> int:
    from ace_lite.cli_app.orchestrator_factory import run_plan
    from ace_lite.index_stage import docs_channel as dc
    from ace_lite.index_stage.docs_concept_map import expand_query_terms
    from ace_lite.index_stage.terms import extract_terms

    truths = {c.case_id: c for c in (*DOCS_CASES, *MIXED_CASES)}
    report: dict[str, object] = {}
    with tempfile.TemporaryDirectory(prefix="secdel-") as td:
        root = prepare(Path(td))
        sections, *_ = dc._load_sections(
            root=root, max_files=160, max_section_chars=2600
        )
        print(f"section pool={len(sections)}")
        for case_id in CASE_IDS:
            truth = truths[case_id]
            query = VERDICT_QUERIES[case_id]
            spec = truth.sections[0]
            terms = [str(t) for t in extract_terms(query=query, memory_stage={})]
            expanded, applied = expand_query_terms(terms)
            tokens = dc._build_query_tokens(query=query, terms=expanded)
            rows = dc._rank_sections(
                sections=sections, query_tokens=tokens, intent_weight=1.35
            )
            full_rank = 0
            full_row = None
            for idx, row in enumerate(rows):
                heading = (
                    str(row.get("heading_path") or "")
                    + " "
                    + str(row.get("heading") or "")
                )
                if str(row.get("path") or "") == spec.path and spec.heading_anchor in heading:
                    full_rank = idx + 1
                    full_row = {
                        "score": round(float(row.get("score") or 0), 4),
                        "matched_terms": row.get("matched_terms"),
                        "line_start": row.get("line_start"),
                        "line_end": row.get("line_end"),
                        "heading": row.get("heading"),
                    }
                    break
            print(f"\n=== {case_id}: {query}")
            print(f"  truth={spec.path} anchor={spec.heading_anchor!r} lines={spec.line_start}-{spec.line_end}")
            print(f"  terms={terms}")
            print(f"  expanded={expanded} applied={applied}")
            print(f"  tokens={tokens}")
            print(f"  direct full-pool rank={full_rank} row={full_row}")
            case_report: dict[str, object] = {
                "query": query,
                "truth": {
                    "files": list(truth.files),
                    "anchor": spec.heading_anchor,
                    "line_start": spec.line_start,
                    "line_end": spec.line_end,
                },
                "terms": terms,
                "expanded": expanded,
                "applied": applied,
                "tokens": tokens,
                "direct_full_pool_rank": full_rank,
                "direct_row": full_row,
                "modes": {},
            }
            for mode in ("refs", "snippet"):
                idx = run_plan(
                    root=str(root),
                    repo="dsh-rust",
                    skills_dir=str(root / "skills"),
                    top_k_files=8,
                    chunk_disclosure=mode,
                    query=query,
                )["index"]
                docs = idx.get("docs") or {}
                evidence = docs.get("evidence") or []
                chunks = idx.get("candidate_chunks") or []
                files = [str(r.get("path") or "") for r in idx.get("candidate_files", [])]
                ev_rows = [
                    {
                        "rank": i + 1,
                        "path": e.get("path"),
                        "heading": e.get("heading"),
                        "line_start": e.get("line_start"),
                        "line_end": e.get("line_end"),
                        "score": e.get("score"),
                        "matched_terms": e.get("matched_terms"),
                    }
                    for i, e in enumerate(evidence)
                ]
                ev_rank = 0
                for row in ev_rows:
                    if (
                        row["path"] == spec.path
                        and spec.heading_anchor in str(row["heading"] or "")
                    ):
                        ev_rank = int(row["rank"])
                        break
                chunk_rows = []
                chunk_rank = 0
                for i, c in enumerate(chunks):
                    row = {
                        "rank": i + 1,
                        "path": c.get("path"),
                        "qualified_name": c.get("qualified_name"),
                        "kind": c.get("kind"),
                        "lineno": c.get("lineno"),
                        "end_lineno": c.get("end_lineno"),
                        "score": c.get("score"),
                        "symbol": c.get("symbol") or c.get("name"),
                    }
                    chunk_rows.append(row)
                    if chunk_rank == 0 and row["path"] == spec.path:
                        name = str(row["qualified_name"] or "")
                        if spec.matches(name) and int(row["lineno"] or 0) <= spec.line_start and int(row["end_lineno"] or row["lineno"] or 0) >= spec.line_end:
                            chunk_rank = i + 1
                print(f"  [{mode}] policy={idx.get('policy_name')} docs={docs.get('enabled')}/{docs.get('backend')} ev_rank={ev_rank} chunk_rank={chunk_rank} files={files[:8]}")
                print("   evidence:")
                for row in ev_rows:
                    print(f"    {row['rank']}. {row['path']} | {row['heading']!r} lines={row['line_start']}-{row['line_end']} score={row['score']} mt={row['matched_terms']}")
                print("   chunks:")
                for row in chunk_rows[:20]:
                    print(
                        f"    {row['rank']}. {row['path']} | qn={row['qualified_name']!r} kind={row['kind']} lines={row['lineno']}-{row['end_lineno']} score={row['score']} sym={row['symbol']!r}"
                    )
                case_report["modes"][mode] = {  # type: ignore[index]
                    "policy_name": idx.get("policy_name"),
                    "docs_enabled": docs.get("enabled"),
                    "backend": docs.get("backend"),
                    "evidence_rank": ev_rank,
                    "chunk_rank": chunk_rank,
                    "files_top8": files[:8],
                    "evidence": ev_rows,
                    "chunks": chunk_rows,
                }
            report[case_id] = case_report
    out = HERE / "out_section_delivery.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"\nwrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
