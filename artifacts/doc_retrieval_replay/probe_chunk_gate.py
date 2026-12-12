"""One discriminating arm: at the REAL top_k_chunks=24, is the per-file cap
the only blocker, or is the target simply outside the global top 24?

If raising per_file_limit alone admits the target at top_k=24, the cap is the
gate. If it still misses, the global score window is the gate -- and neither
is fixable without flooding (already falsified as the "cap" experiment).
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


def find(rows, spec):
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
    with tempfile.TemporaryDirectory(prefix="chunkgate-") as td:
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
            print(f"\n=== {case_id}  want {spec.qualified_name!r}")

            # A: realistic top_k=24, cap 3 (current default)
            # B: realistic top_k=24, cap 40 (does the cap alone gate it?)
            # C: top_k=24, cap 40, no diversity
            for name, topk, pfl, div in (
                ("A_tk24_cap3", 24, 3, True),
                ("B_tk24_cap40", 24, 40, True),
                ("C_tk24_cap40_nodiv", 24, 40, False),
                ("D_tk200_cap40", 200, 40, True),
            ):
                rows, metrics = safe_call(
                    build_candidate_chunks,
                    root=str(root),
                    files_map=files_map,
                    candidates=candidates,
                    terms=terms,
                    top_k_files=8,
                    top_k_chunks=topk,
                    per_file_limit=pfl,
                    token_budget=1200,
                    disclosure_mode="refs",
                    snippet_max_lines=18,
                    snippet_max_chars=1200,
                    policy={
                        "chunk_weight": 1.05,
                        "markdown_section_per_file_limit": 99,
                        "chunk_section_evidence_enabled": True,
                    },
                    tokenizer_model="gpt-4o",
                    diversity_enabled=div,
                    diversity_path_penalty=0.20,
                    diversity_symbol_family_penalty=0.30,
                    diversity_kind_penalty=0.10,
                    diversity_locality_penalty=0.0,
                    diversity_locality_window=24,
                    docs_payload=docs_payload,
                    section_evidence_weight=2.2,
                )
                rank, row = find(rows, spec)
                print(
                    f"  [{name}] n={len(rows)} budget={metrics.get('chunk_budget_used')} "
                    f"target_rank={rank} score={(row or {}).get('score')} "
                    f"nfiles={metrics.get('unique_files_in_chunks')}"
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
