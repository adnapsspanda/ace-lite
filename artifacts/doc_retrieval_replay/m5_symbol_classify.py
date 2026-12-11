"""M5: classify each unmet symbol — reason A residue or reason B (parent inheritance)?

Root cause A (token boundaries) was fixed in M4. Root cause B, per decision D3,
is a field inheriting its parent's score and standing in for a type.

For every case whose symbol column is unmet, this reports:
* whether the exact symbol exists as an emittable chunk at all,
* its rank and score in the file's full candidate pool,
* every same-tail competitor and whether it outranks it,
* a verdict: A (name-matching residue), B (parent inheritance), or pool-depth
  (the symbol is simply below the per-file cap).
"""

from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path
from typing import Any

TARGETS: tuple[dict[str, Any], ...] = (
    {
        "case_id": "writer-backpressure",
        "path": "crates/app-server/src/writer.rs",
        "symbol": "enqueue_response",
        "query": "where are outbound responses queued so that a full notification queue cannot block a reply",
    },
    {
        "case_id": "approval-digest-enforced",
        "path": "crates/tools/src/approval.rs",
        "symbol": "consume",
        "query": "what rejects an approval response whose argument digest changed after the request was raised",
    },
    {
        "case_id": "jsonl-tail-policy",
        "path": "crates/session-store/src/jsonl/mod.rs",
        "symbol": "TailPolicy",
        "query": "how does the jsonl event store decide what to do with a truncated last line",
    },
    {
        "case_id": "legacy-zstd-decode",
        "path": "crates/session-store/src/legacy_zstd.rs",
        "symbol": "decode_zstd_file",
        "query": "how are old compressed session logs decoded frame by frame",
    },
    {
        "case_id": "cli-entry-assembly",
        "path": "crates/cli/src/entry.rs",
        "symbol": "main_with",
        "query": "how does the cli wire config, profile and sessions together at startup",
    },
    {
        "case_id": "approval-registry-ttl",
        "path": "crates/tools/src/approval.rs",
        "symbol": "ApprovalRegistry",
        "query": "how long does a pending approval stay valid before it expires",
    },
)


def safe_call(fn: Any, **kwargs: Any) -> Any:
    params = inspect.signature(fn).parameters
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return fn(**kwargs)
    return fn(**{k: v for k, v in kwargs.items() if k in params})


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: m5_symbol_classify.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    from ace_lite.chunking.builder import build_candidate_chunks
    from ace_lite.indexer import build_index

    built = safe_call(build_index, root_dir=root, root=root)
    files_map = built.get("files", built) if isinstance(built, dict) else built

    from ace_lite.cli_app.orchestrator_factory import run_plan
    from ace_lite.index_stage.terms import extract_terms

    rows: list[dict[str, Any]] = []
    for target in TARGETS:
        terms = [str(t) for t in extract_terms(query=target["query"], memory_stage={})]
        chunks, _metrics = safe_call(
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
        ranked = sorted(chunks, key=lambda c: -float(c.get("score") or 0))
        wanted = target["symbol"]

        exact_rank = 0
        exact_row: dict[str, Any] | None = None
        for idx, chunk in enumerate(ranked):
            if str(chunk.get("qualified_name")) == wanted:
                exact_rank = idx + 1
                exact_row = {
                    "score": round(float(chunk.get("score") or 0.0), 3),
                    "kind": str(chunk.get("kind")),
                    "lineno": int(chunk.get("lineno") or 0),
                }
                break

        same_tail = [
            {
                "qn": str(c.get("qualified_name")),
                "kind": str(c.get("kind")),
                "score": round(float(c.get("score") or 0.0), 3),
                "rank": idx + 1,
            }
            for idx, c in enumerate(ranked)
            if str(c.get("qualified_name")).split(".")[-1] == wanted
        ]

        # Is the target inside the real public-entry result?
        index = run_plan(
            root=root,
            repo="dsh-rust",
            skills_dir=str(Path(root) / "skills"),
            top_k_files=8,
            chunk_disclosure="refs",
            query=target["query"],
        )["index"]
        delivered = [
            str(c.get("qualified_name"))
            for c in index.get("candidate_chunks", []) or []
            if str(c.get("path") or "") == target["path"]
        ]

        if exact_rank == 0:
            verdict = "not_emittable"
        elif 0 < exact_rank <= 8:
            verdict = "would_be_delivered_in_file_pool"
        else:
            verdict = "below_file_cap"

        # Reason B signature: a same-tail chunk outranks the type by inheriting a
        # qualifying parent prefix.
        parent_wins = [
            item
            for item in same_tail
            if item["qn"] != wanted
            and "."
            in item["qn"]
            and item["rank"] < (exact_rank or 10**9)
        ]

        rows.append(
            {
                "case_id": target["case_id"],
                "path": target["path"],
                "symbol": wanted,
                "n_pool": len(ranked),
                "exact_rank_in_file_pool": exact_rank,
                "exact": exact_row,
                "same_tail": same_tail[:6],
                "parent_qualified_outranks": parent_wins[:3],
                "delivered_symbols": delivered[:12],
                "verdict": verdict,
            }
        )

    report = {"rows": rows}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    for row in rows:
        print(f"=== {row['case_id']}  want={row['symbol']}")
        print(
            f"    pool={row['n_pool']} exact_rank={row['exact_rank_in_file_pool']} "
            f"verdict={row['verdict']}"
        )
        if row["exact"]:
            print(f"    exact: {row['exact']}")
        if row["parent_qualified_outranks"]:
            print(f"    parent-qualified outranks: {row['parent_qualified_outranks']}")
        print(f"    public result symbols: {row['delivered_symbols'][:6]}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
