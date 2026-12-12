"""Wide-pool rank probe for symbol cases with token overlap.

For each case: is the exact (path, qualified_name, kind) symbol present in
the index, where does it rank in a wide single-file build, and where (if
at all) in the real pipeline's final chunks at top8 and top400?
"""
from __future__ import annotations

import inspect
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

from cases_frozen import ALL_CASES, VERDICT_QUERIES  # noqa: E402
from gate import SymbolSpec  # noqa: E402
from known_ceilings import prepare  # noqa: E402

CASE_IDS = (
    "writer-backpressure",
    "approval-digest-enforced",
    "jsonl-tail-policy",
    "legacy-zstd-decode",
    "cli-entry-assembly",
    "approval-registry-ttl",
    "mixed-approval-doc-and-code",
)


def safe_call(fn, **kwargs):
    params = inspect.signature(fn).parameters
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return fn(**kwargs)
    return fn(**{k: v for k, v in kwargs.items() if k in params})


def main() -> int:
    from ace_lite.chunking.builder import build_candidate_chunks
    from ace_lite.cli_app.orchestrator_factory import run_plan
    from ace_lite.indexer import build_index
    from ace_lite.index_stage.terms import extract_terms

    truths = {c.case_id: c for c in ALL_CASES}
    with tempfile.TemporaryDirectory(prefix="symwide-") as td:
        root = prepare(Path(td))
        built = safe_call(build_index, root_dir=str(root), root=root)
        files_map = built.get("files", built) if isinstance(built, dict) else built

        for case_id in CASE_IDS:
            truth = truths[case_id]
            query = VERDICT_QUERIES[case_id]
            spec = truth.symbols[0]
            assert isinstance(spec, SymbolSpec)
            terms = [str(t) for t in extract_terms(query=query, memory_stage={})]
            entry = files_map.get(spec.path, {}) if isinstance(files_map, dict) else {}
            syms = entry.get("symbols", []) if isinstance(entry, dict) else []

            def is_target(s) -> bool:
                qn = str(s.get("qualified_name") or s.get("name") or "")
                return qn == spec.qualified_name and str(s.get("kind") or "") == spec.kind

            indexed = [s for s in syms if is_target(s)]
            print(f"\n=== {case_id}: want qn={spec.qualified_name!r} kind={spec.kind} path={spec.path}")
            print(f"  query={query!r}")
            print(f"  terms={terms}")
            print(f"  indexed_exact={len(indexed)} total_syms_in_file={len(syms)}")
            for s in indexed:
                print(f"    lineno={s.get('lineno')}-{s.get('end_lineno')}")

            rows, _ = safe_call(
                build_candidate_chunks,
                root=str(root),
                files_map=files_map,
                candidates=[{"path": spec.path, "score": 20.0}],
                terms=terms,
                top_k_files=8,
                top_k_chunks=500,
                per_file_limit=400,
                token_budget=10_000_000,
                disclosure_mode="refs",
                snippet_max_lines=18,
                snippet_max_chars=1200,
                policy={},
                tokenizer_model="gpt-4o",
                diversity_enabled=False,
                diversity_path_penalty=0.0,
                diversity_symbol_family_penalty=0.0,
                diversity_kind_penalty=0.0,
                diversity_locality_penalty=0.0,
                diversity_locality_window=24,
            )
            wide_rank = 0
            wide_row = None
            for i, c in enumerate(rows, 1):
                if (
                    str(c.get("path") or "") == spec.path
                    and str(c.get("qualified_name") or "") == spec.qualified_name
                    and str(c.get("kind") or "") == spec.kind
                ):
                    wide_rank = i
                    wide_row = c
                    break
            print(f"  single-file wide rank={wide_rank} n={len(rows)}")
            if wide_row is not None:
                bd = wide_row.get("score_breakdown") or {}
                print(f"    score={wide_row.get('score')} bd={ {k: bd.get(k) for k in ('file_prior','path','module','symbol','signature','reference') if k in bd} }")
                print(f"    top3={[(str(c.get('qualified_name')), c.get('score')) for c in rows[:3]]}")

            for topk in (8, 400):
                idx = run_plan(
                    root=str(root), repo="dsh-rust", skills_dir=str(root / "skills"),
                    top_k_files=topk, chunk_disclosure="refs", query=query,
                )["index"]
                files = [str(r.get("path") or "") for r in idx.get("candidate_files", [])]
                chunks = idx.get("candidate_chunks") or []
                hit = 0
                hit_score = None
                for i, c in enumerate(chunks, 1):
                    if (
                        str(c.get("path") or "") == spec.path
                        and str(c.get("qualified_name") or "") == spec.qualified_name
                        and str(c.get("kind") or "") == spec.kind
                    ):
                        hit = i
                        hit_score = c.get("score")
                        break
                print(f"  pipe top{topk}: file_rank={(files.index(spec.path) + 1) if spec.path in files else 0} symbol_chunk_rank={hit} score={hit_score} nchunks={len(chunks)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
