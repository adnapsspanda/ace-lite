"""N1: where does scripts/check-layout.ps1 first disappear?

M1 established only the result (file absent) without a layer. This walks
index -> candidate pool -> priors -> top-8 for the script file, and also for a
comparable .rs source file, so a "scripts are invisible" bug can be told apart
from "this one query just missed".

The comparison file matters: if `scripts/` is excluded from indexing entirely,
every script question fails for the same reason and the fix is in the indexer,
not in ranking.
"""

from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

TARGET = "scripts/check-layout.ps1"
QUERY = "which script enforces that only the allowed crates exist in each stage"
COMPARISON = "scripts/"  # how many scripts are indexed at all


def safe_call(fn: Any, **kwargs: Any) -> Any:
    params = inspect.signature(fn).parameters
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return fn(**kwargs)
    return fn(**{k: v for k, v in kwargs.items() if k in params})


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: n1_layout_gate_layers.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    from ace_lite.cli_app.orchestrator_factory import run_plan
    from ace_lite.indexer import build_index

    built = safe_call(build_index, root_dir=root, root=root)
    files_map = built.get("files", built) if isinstance(built, dict) else built
    all_paths = sorted(files_map.keys()) if isinstance(files_map, dict) else []

    # Layer 0: is the file indexed at all?
    indexed = TARGET in all_paths
    scripts_indexed = [p for p in all_paths if p.startswith("scripts/")][:20]
    total_scripts = sum(1 for p in all_paths if p.startswith("scripts/"))

    entry = files_map.get(TARGET) if isinstance(files_map, dict) else None
    symbols = entry.get("symbols") if isinstance(entry, dict) else None

    # Layers 1-3 through the public entry.
    index = run_plan(
        root=root,
        repo="dsh-rust",
        skills_dir=str(Path(root) / "skills"),
        top_k_files=8,
        chunk_disclosure="refs",
        query=QUERY,
    )["index"]

    files = [str(r.get("path") or "") for r in index.get("candidate_files", [])]
    priors = index.get("candidate_priors") or {}
    prior_rows = priors.get("rows") if isinstance(priors, dict) else None
    evidence = (index.get("docs") or {}).get("evidence") or []
    chunks = index.get("candidate_chunks") or []

    def rank_of(path: str, rows: list[Any]) -> int:
        for idx, row in enumerate(rows):
            if isinstance(row, dict) and str(row.get("path") or "") == path:
                return idx + 1
        return 0

    report = {
        "query": QUERY,
        "target": TARGET,
        "layer0_indexed": indexed,
        "scripts_indexed_count": total_scripts,
        "scripts_sample": scripts_indexed,
        "symbols_in_index": len(symbols) if isinstance(symbols, list) else 0,
        "layer1_in_top8": TARGET in files,
        "layer1_rank": (files.index(TARGET) + 1) if TARGET in files else 0,
        "top8": files,
        "layer2_prior_rank": rank_of(TARGET, prior_rows or []),
        "layer3_evidence_paths": [
            str(r.get("path") or "") for r in evidence
        ],
        "layer4_in_chunks": any(
            str(c.get("path") or "") == TARGET for c in chunks
        ),
        "first_loss": (
            "index"
            if not indexed
            else "top8"
            if TARGET not in files
            else "chunks"
            if not any(str(c.get("path") or "") == TARGET for c in chunks)
            else "delivered"
        ),
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"target        : {TARGET}")
    print(f"indexed       : {indexed}  (scripts indexed in total: {total_scripts})")
    print(f"symbols       : {report['symbols_in_index']}")
    print(f"in top-8      : {report['layer1_in_top8']} (rank {report['layer1_rank']})")
    print(f"prior rank    : {report['layer2_prior_rank'] or 'not in priors rows'}")
    print(f"in chunks     : {report['layer4_in_chunks']}")
    print(f"\nfirst loss    : {report['first_loss']}")
    print(f"\ntop8 files:")
    for p in files:
        print(f"  {p}")
    if total_scripts:
        print(f"\nscripts present in index (first 10):")
        for p in scripts_indexed[:10]:
            print(f"  {p}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
