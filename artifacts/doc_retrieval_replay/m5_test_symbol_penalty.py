"""M5 experiment: test symbols inside a source file crowd out the real symbols.

`tests_path_penalty` only looks at the file path, so a `tests/` *directory* is
penalised but `tests.consume_rejects_changed_digest` inside
`crates/tools/src/approval.rs` is not. Measured in the M5 classification, the
public result for approval-digest-enforced is entirely test symbols while the
real `consume` sits at rank 247 of 305.

This measures, per case, the effect of penalising in-file `tests.*` symbols the
same way the path-level penalty penalises test files. Nothing is merged.
"""

from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from m5_symbol_classify import TARGETS, safe_call  # noqa: E402

PENALTIES = (0.0, 2.0, 4.0, 6.0)
TOP_K_CHUNKS = 24
PER_FILE_LIMIT = 3


def is_test_symbol(qualified_name: str) -> bool:
    name = str(qualified_name or "")
    lowered = name.lower()
    return (
        lowered.startswith("tests.")
        or ".tests." in lowered
        or "#[test]" in lowered
    )


def build(root: str, files_map: dict[str, Any], target: dict[str, Any], terms: list[str]) -> list[dict[str, Any]]:
    from ace_lite.chunking.builder import build_candidate_chunks

    chunks, _ = safe_call(
        build_candidate_chunks,
        root=root,
        files_map=files_map,
        candidates=[{"path": target["path"], "score": 20.0}],
        terms=terms,
        top_k_files=8,
        top_k_chunks=400,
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
    return chunks


def simulate(chunks: list[dict[str, Any]], *, penalty: float) -> list[dict[str, Any]]:
    """Apply the candidate penalty and re-rank, mirroring final selection caps."""
    adjusted = []
    for chunk in chunks:
        clone = dict(chunk)
        score = float(chunk.get("score") or 0.0)
        if penalty and is_test_symbol(str(chunk.get("qualified_name"))):
            score = max(0.0, score - penalty)
        clone["adjusted"] = score
        adjusted.append(clone)
    adjusted.sort(key=lambda c: -c["adjusted"])
    return adjusted


def delivered(adjusted: list[dict[str, Any]], *, symbol: str) -> tuple[int, list[str]]:
    """Position of the wanted symbol under top-k + per-file caps."""
    kept: list[dict[str, Any]] = []
    per_file: dict[str, int] = {}
    for chunk in adjusted:
        if len(kept) >= TOP_K_CHUNKS:
            break
        path = str(chunk.get("path") or "")
        if per_file.get(path, 0) >= PER_FILE_LIMIT:
            continue
        per_file[path] = per_file.get(path, 0) + 1
        kept.append(chunk)
    names = [str(c.get("qualified_name")) for c in kept]
    return (names.index(symbol) + 1 if symbol in names else 0), names


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: m5_test_symbol_penalty.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    from ace_lite.indexer import build_index
    from ace_lite.index_stage.terms import extract_terms

    built = safe_call(build_index, root_dir=root, root=root)
    files_map = built.get("files", built) if isinstance(built, dict) else built

    rows = []
    for target in TARGETS:
        terms = [str(t) for t in extract_terms(query=target["query"], memory_stage={})]
        chunks = build(root, files_map, target, terms)
        arms = {}
        for penalty in PENALTIES:
            adjusted = simulate(chunks, penalty=penalty)
            pos, names = delivered(adjusted, symbol=target["symbol"])
            n_tests = sum(
                1
                for c in adjusted
                if is_test_symbol(str(c.get("qualified_name")))
            )
            arms[str(penalty)] = {
                "delivered_position": pos,
                "delivered_in_topk": pos > 0,
                "n_test_symbols_in_pool": n_tests,
                "top": names[:8],
            }
        rows.append(
            {
                "case_id": target["case_id"],
                "symbol": target["symbol"],
                "pool": len(chunks),
                "arms": arms,
            }
        )

    report = {"penalties": list(PENALTIES), "rows": rows}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    header = " ".join(f"p={p:g}".rjust(8) for p in PENALTIES)
    print(f"{'case':30} {'tests':>5} {header}")
    for row in rows:
        n_tests = row["arms"][str(PENALTIES[0])]["n_test_symbols_in_pool"]
        cells = []
        for p in PENALTIES:
            pos = row["arms"][str(p)]["delivered_position"]
            cells.append(("Y" if pos else "-").rjust(8) if not pos else f"#{pos}".rjust(8))
        print(f"{row['case_id']:30} {n_tests:>5} " + " ".join(cells))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
