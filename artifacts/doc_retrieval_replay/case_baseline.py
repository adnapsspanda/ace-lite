"""Per-case baseline table for the reportable repo.

Runs every case from ``cases.yaml`` twice -- once with the developer phrasing
(``query``) and once with the newcomer phrasing (``original_query``, the one the
gate judges) -- and records file-level recall plus the tracked prose section.

Numbers come only from the public ``run_plan`` entry, so this table and any
production caller see the same pipeline.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

try:
    import yaml
except Exception:  # pragma: no cover - PyYAML is a dev dependency
    yaml = None


def _truth(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value]
    if isinstance(value, str):
        return [value]
    return []


def load_cases(path: Path) -> list[dict[str, Any]]:
    if yaml is None:
        raise SystemExit("PyYAML is required to read cases.yaml")
    payload = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    cases = payload.get("cases", [])
    return [case for case in cases if isinstance(case, dict)]


def run_case(
    *,
    root: str,
    query: str,
    truth: list[str],
    top_k_files: int = 8,
) -> dict[str, Any]:
    from ace_lite.cli_app.orchestrator_factory import run_plan

    index = run_plan(
        root=root,
        repo="dsh-rust",
        skills_dir=str(Path(root) / "skills"),
        top_k_files=top_k_files,
        query=query,
    )["index"]

    files = [str(row.get("path") or "") for row in index.get("candidate_files", [])]
    ranks = {path: idx + 1 for idx, path in enumerate(files)}
    hit_ranks = [ranks[path] for path in truth if path in ranks]
    best_rank = min(hit_ranks) if hit_ranks else 0

    chunks = index.get("candidate_chunks", []) or []
    evidence = (index.get("docs") or {}).get("evidence", []) or []
    truth_docs = [path for path in truth if path.endswith((".md", ".markdown"))]
    evidence_paths = {str(row.get("path") or "") for row in evidence}
    chunk_paths = {str(row.get("path") or "") for row in chunks}

    return {
        "hit": bool(best_rank),
        "best_rank": best_rank,
        # Conventional MRR@K: a miss counts as 0, not 1/99.
        "reciprocal_rank": (1.0 / best_rank) if best_rank else 0.0,
        "files": files,
        "n_chunks": len(chunks),
        "docs_evidence_hit": bool(truth_docs) and all(
            path in evidence_paths for path in truth_docs
        ),
        "docs_chunk_hit": bool(truth_docs) and all(
            path in chunk_paths for path in truth_docs
        ),
    }


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(
            "usage: case_baseline.py <corpus-root> <cases.yaml> <output.json>",
            file=sys.stderr,
        )
        return 2
    root, cases_path, out_path = argv[1], Path(argv[2]), Path(argv[3])
    cases = load_cases(cases_path)

    rows: list[dict[str, Any]] = []
    for case in cases:
        case_id = str(case.get("id") or "")
        truth = _truth(case.get("truth"))
        diagnostic_query = str(case.get("query") or "")
        verdict_query = str(case.get("original_query") or diagnostic_query)

        verdict = run_case(root=root, query=verdict_query, truth=truth)
        row: dict[str, Any] = {
            "id": case_id,
            "truth": truth,
            "verdict_query": verdict_query,
            "diagnostic_query": diagnostic_query,
            "verdict": verdict,
        }
        if diagnostic_query and diagnostic_query != verdict_query:
            row["diagnostic"] = run_case(
                root=root, query=diagnostic_query, truth=truth
            )
        rows.append(row)

    verdict_hits = sum(1 for row in rows if row["verdict"]["hit"])
    verdict_mrr = sum(row["verdict"]["reciprocal_rank"] for row in rows) / max(
        1, len(rows)
    )
    diag_rows = [row for row in rows if "diagnostic" in row]
    diag_hits = sum(1 for row in diag_rows if row["diagnostic"]["hit"])
    diag_mrr = (
        sum(row["diagnostic"]["reciprocal_rank"] for row in diag_rows)
        / max(1, len(diag_rows))
        if diag_rows
        else 0.0
    )

    report = {
        "corpus_root": root,
        "n_cases": len(rows),
        "verdict": {
            "label": "original_query (gate phrasing)",
            "hits": verdict_hits,
            "hit_rate": verdict_hits / max(1, len(rows)),
            "mrr_at_8": round(verdict_mrr, 6),
        },
        "diagnostic": {
            "label": "query (developer phrasing)",
            "n_cases": len(diag_rows),
            "hits": diag_hits,
            "hit_rate": diag_hits / max(1, len(diag_rows)) if diag_rows else 0.0,
            "mrr_at_8": round(diag_mrr, 6),
        },
        "cases": rows,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"{'case':32} {'verdict':>9} {'rank':>5} {'diag':>6} {'evid':>6} {'chunk':>6}")
    for row in rows:
        v = row["verdict"]
        d = row.get("diagnostic") or {}
        print(
            f"{row['id']:32} {str(v['hit']):>9} {v['best_rank']:>5} "
            f"{str(d.get('hit', '-')):>6} {str(v['docs_evidence_hit']):>6} "
            f"{str(v['docs_chunk_hit']):>6}"
        )
    print(
        f"\nverdict hit {verdict_hits}/{len(rows)} MRR@8 {verdict_mrr:.4f} | "
        f"diagnostic hit {diag_hits}/{len(diag_rows)} MRR@8 {diag_mrr:.4f}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
