"""Layer the remaining file-column misses instead of assuming a ceiling.

`file` sits at 16/20. The four remaining misses were previously filed under
"ceiling" assumptions that later turned out to be untested -- so this measures
each one rather than inheriting a verdict.

For each failing case it answers, in order:

  1. Is the target file in the index at all? (if not, it is an indexing gap)
  2. Is it in the candidate pool before truncation, and at what rank? (pool gap)
  3. Is it inside top-8 but the row still counted as a miss? (evaluation gap)
  4. Does the docs channel or the code channel hold it?

That distinction is the whole point: a file ranking 9th needs a different fix
from a file that never entered the pool, and neither is fixed by tuning weights.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]

sys.path.insert(0, str(HERE))

from cases_frozen import ALL_CASES, GROUPS, VERDICT_QUERIES  # noqa: E402
from known_ceilings import prepare  # noqa: E402


def probe_case(root: Path, truth) -> dict[str, object]:
    from ace_lite.cli_app.orchestrator_factory import run_plan

    query = VERDICT_QUERIES[truth.case_id]
    index = run_plan(
        root=str(root),
        repo="dsh-rust",
        skills_dir=str(root / "skills"),
        top_k_files=8,
        chunk_disclosure="refs",
        query=query,
    )["index"]

    files = [str(r.get("path") or "") for r in index.get("candidate_files", [])]
    # file_hit is defined against truth.files (a tuple, possibly several
    # accepted paths), not sections[0].path -- reading the wrong field made
    # every code case look like a miss.
    targets = tuple(str(p) for p in (truth.files or ()))
    target = targets[0] if targets else ""
    chunks = index.get("candidate_chunks", []) or []
    chunk_paths = [str(c.get("path") or "") for c in chunks]

    hit_paths = [p for p in files[:8] if p in targets]
    in_top8 = bool(hit_paths)
    rank = next((files.index(p) + 1 for p in hit_paths), 0)

    # Is the file reachable at all when the limit is lifted? This separates
    # "ranks 9th" from "never scored".
    wide = run_plan(
        root=str(root),
        repo="dsh-rust",
        skills_dir=str(root / "skills"),
        top_k_files=200,
        chunk_disclosure="refs",
        query=query,
    )["index"]
    wide_files = [str(r.get("path") or "") for r in wide.get("candidate_files", [])]
    wide_hits = [p for p in wide_files if p in targets]
    wide_rank = next((wide_files.index(p) + 1 for p in wide_hits), 0)

    return {
        "case_id": truth.case_id,
        "group": next((n for n, cs in GROUPS.items() if truth in cs), "unknown"),
        "query": query,
        "targets": targets,
        "target": target,
        "in_top8": in_top8,
        "rank_top8": rank,
        "rank_wide": wide_rank,
        "in_pool_at_all": wide_rank > 0,
        "target_in_chunks": any(p in chunk_paths for p in targets),
        "files_top8": files,
    }


def layer(diag: dict[str, object]) -> str:
    if diag["in_top8"]:
        return "EVAL_GAP: target is in top-8 but row counted a miss"
    if diag["in_pool_at_all"]:
        return f"RANK_GAP: enters pool at {diag['rank_wide']}, needs top-8"
    return "POOL_GAP: target never scores -- indexing or channel coverage"


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_file_layer_misses.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    results: list[dict[str, object]] = []
    hits: list[str] = []
    with tempfile.TemporaryDirectory(prefix="layer-") as tmp:
        root = prepare(Path(tmp))
        for truth in ALL_CASES:
            diag = probe_case(root, truth)
            if diag["in_top8"]:
                hits.append(diag["case_id"])
                continue  # only the misses matter here
            diag["verdict"] = layer(diag)
            results.append(diag)
            print(f"{diag['case_id']:32} {diag['verdict']}")
            print(f"    targets={diag['targets']}")
            print(f"    wide_rank={diag['rank_wide']} in_chunks={diag['target_in_chunks']}")

    report = {
        "misses": results,
        "n_misses": len(results),
        "n_file_hits": len(hits),
        "corpus": "dsh-rust",
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"\nfile hits: {len(hits)}/{len(ALL_CASES)} -> {hits}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
