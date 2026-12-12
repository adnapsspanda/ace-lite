"""Where do target symbol chunks die in global selection?

Runs the real pipeline with default chunk settings, then re-runs the chunk
builder directly over the real top-8 file candidates with widened knobs to
see which knob (top_k / budget / per-file / diversity) admits the symbol.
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
from known_ceilings import prepare  # noqa: E402

CASE_IDS = (
    "writer-backpressure",
    "jsonl-tail-policy",
    "legacy-zstd-decode",
    "approval-registry-ttl",
    "cli-entry-assembly",
)


def safe_call(fn, **kwargs):
    params = inspect.signature(fn).parameters
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return fn(**kwargs)
    return fn(**{k: v for k, v in kwargs.items() if k in params})


def hit(rows, spec):
    for i, c in enumerate(rows, 1):
        if (
            str(c.get("path") or "") == spec.path
            and str(c.get("qualified_name") or "") == spec.qualified_name
            and str(c.get("kind") or "") == spec.kind
        ):
            return i, c
    return 0, None


def main() -> int:
    from ace_lite.chunking.builder import build_candidate_chunks
    from ace_lite.cli_app.orchestrator_factory import run_plan
    from ace_lite.indexer import build_index

    truths = {c.case_id: c for c in ALL_CASES}
    with tempfile.TemporaryDirectory(prefix="chunksel-") as td:
        root = prepare(Path(td))
        built = safe_call(build_index, root_dir=str(root), root=root)
        files_map = built.get("files", built) if isinstance(built, dict) else built

        for case_id in CASE_IDS:
            truth = truths[case_id]
            spec = truth.symbols[0]
            query = VERDICT_QUERIES[case_id]
            idx = run_plan(
                root=str(root), repo="dsh-rust", skills_dir=str(root / "skills"),
                top_k_files=8, chunk_disclosure="refs", query=query,
            )["index"]
            candidates = idx.get("candidate_files") or []
            terms = [str(t) for t in idx.get("terms") or []]
            docs_payload = idx.get("docs") or {}
            print(f"\n=== {case_id} want {spec.qualified_name!r} ({spec.path})")
            print(f"  pipeline nchunks={len(idx.get('candidate_chunks') or [])} files={[str(c.get('path')) for c in candidates]}")
            print(f"  idx keys with chunk/metrics: {[k for k in idx.keys() if 'chunk' in k or 'metric' in k]}")
            for k in idx.keys():
                if "chunk" in k and isinstance(idx.get(k), dict):
                    print(f"  {k}={idx.get(k)}")
            arms = [
                ("defaults", dict(top_k_chunks=24, token_budget=1200, per_file_limit=3, diversity_enabled=True, markdown_cap=2)),
                ("topk200", dict(top_k_chunks=200, token_budget=1200, per_file_limit=3, diversity_enabled=True, markdown_cap=2)),
                ("bigbudget", dict(top_k_chunks=500, token_budget=10**9, per_file_limit=400, diversity_enabled=True, markdown_cap=99)),
                ("nodiversity", dict(top_k_chunks=500, token_budget=10**9, per_file_limit=400, diversity_enabled=False, markdown_cap=99)),
                ("pfl8", dict(top_k_chunks=500, token_budget=10**9, per_file_limit=8, diversity_enabled=True, markdown_cap=99)),
            ]
            for name, kw in arms:
                rows, metrics = safe_call(
                    build_candidate_chunks,
                    root=str(root),
                    files_map=files_map,
                    candidates=candidates,
                    terms=terms,
                    top_k_files=8,
                    top_k_chunks=kw["top_k_chunks"],
                    per_file_limit=kw["per_file_limit"],
                    token_budget=kw["token_budget"],
                    disclosure_mode="refs",
                    snippet_max_lines=18,
                    snippet_max_chars=1200,
                    policy={
                        "chunk_weight": 1.05,
                        "markdown_section_per_file_limit": kw["markdown_cap"],
                        "chunk_section_evidence_enabled": True,
                    },
                    tokenizer_model="gpt-4o",
                    diversity_enabled=kw["diversity_enabled"],
                    diversity_path_penalty=0.20,
                    diversity_symbol_family_penalty=0.30,
                    diversity_kind_penalty=0.10,
                    diversity_locality_penalty=0.0,
                    diversity_locality_window=24,
                    docs_payload=docs_payload,
                    section_evidence_weight=2.2,
                )
                rank, row = hit(rows, spec)
                total = metrics.get("candidate_chunks_total") if isinstance(metrics, dict) else None
                used = metrics.get("chunk_budget_used") if isinstance(metrics, dict) else None
                print(f"  [{name}] n={len(rows)} total_raw={total} budget_used={used} target_rank={rank} score={(row or {}).get('score')}")
                if rank == 0:
                    tgt = [(str(r.get("qualified_name")), r.get("score")) for r in rows if str(r.get("path") or "") == spec.path]
                    print(f"    target-file chunks selected: {tgt[:8]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
