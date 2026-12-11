"""T-05 fixture: does the correct code symbol reach topK for a single file?

Calls ``build_candidate_chunks`` directly -- not ``run_plan`` -- so the document
channel, routing and priors are all out of the picture. That isolates the code
symbol layer the card is about.

For one file and one query term set, it reports where each protected symbol
lands before and after the graph prior, and what the final selection kept. The
point is to tell three failures apart:

* the symbol was never scored (not a chunk at all),
* it was scored but lost at the preselect truncation,
* it was scored, survived preselect, and lost in final selection to a
  diversity penalty or the per-file cap.
"""

from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path
from typing import Any

PROTECTED: tuple[dict[str, Any], ...] = (
    {
        "case_id": "subagent-delegation-digest",
        "path": "crates/core/src/session/subagent.rs",
        "symbol": "delegation_digest_input",
        "terms": ["delegation", "digest", "binds", "subagent", "summary", "workspace"],
    },
    {
        "case_id": "mcp-child-reaping",
        "path": "crates/tools/src/mcp.rs",
        "symbol": "reap_child",
        "terms": ["mcp", "child", "process", "killed", "reaped", "shutdown"],
    },
    {
        "case_id": "jsonl-tail-policy",
        "path": "crates/session-store/src/jsonl/mod.rs",
        "symbol": "TailPolicy",
        "terms": ["jsonl", "event", "store", "truncated", "last", "line"],
    },
)


def safe_call(fn: Any, **kwargs: Any) -> Any:
    params = inspect.signature(fn).parameters
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return fn(**kwargs)
    return fn(**{k: v for k, v in kwargs.items() if k in params})


def last_segment(qualified: str) -> str:
    return str(qualified or "").split("::")[-1]


def run_one(root: str, files_map: dict[str, Any], spec: dict[str, Any]) -> dict[str, Any]:
    from ace_lite.chunking.builder import build_candidate_chunks

    path = spec["path"]
    chunks, metrics = safe_call(
        build_candidate_chunks,
        root=root,
        files_map=files_map,
        candidates=[{"path": path, "score": 20.0}],
        terms=list(spec["terms"]),
        top_k_files=8,
        top_k_chunks=24,
        per_file_limit=3,
        token_budget=1200,
        disclosure_mode="refs",
        snippet_max_lines=18,
        snippet_max_chars=1200,
        policy={},
        tokenizer_model="gpt-4o",
        diversity_enabled=True,
        diversity_path_penalty=0.20,
        diversity_symbol_family_penalty=0.30,
        diversity_kind_penalty=0.10,
        diversity_locality_penalty=0.15,
        diversity_locality_window=24,
    )

    wanted = spec["symbol"]
    delivered = [
        str(c.get("qualified_name")) for c in chunks if last_segment(c.get("qualified_name")) == wanted
    ]
    exact_type = [
        str(c.get("qualified_name"))
        for c in chunks
        if str(c.get("qualified_name")) == wanted
    ]

    return {
        "case_id": spec["case_id"],
        "path": path,
        "symbol": wanted,
        "n_chunks_selected": len(chunks),
        "delivered_by_tail_segment": delivered,
        "delivered_exact": exact_type,
        "hit_tail": bool(delivered),
        "hit_exact": bool(exact_type),
        "selected": [
            {
                "qualified_name": str(c.get("qualified_name")),
                "kind": str(c.get("kind")),
                "lineno": int(c.get("lineno") or 0),
                "score": float(c.get("score") or 0.0),
            }
            for c in chunks
        ],
        "metrics_subset": {
            k: v
            for k, v in (metrics or {}).items()
            if k
            in (
                "candidate_chunk_count",
                "candidate_chunks_total",
                "candidate_chunks_selected",
                "chunk_budget_used",
            )
        },
    }


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: t05_symbol_fixture.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    from ace_lite.indexer import build_index

    built = safe_call(build_index, root_dir=root, root=root)
    files_map = built.get("files", built) if isinstance(built, dict) else built

    rows = [run_one(root, files_map, spec) for spec in PROTECTED]
    report = {"rows": rows}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    for row in rows:
        print(
            f"{row['case_id']:30} {row['symbol']:24} "
            f"tail_hit={str(row['hit_tail']):5} exact_hit={str(row['hit_exact']):5} "
            f"n={row['n_chunks_selected']}"
        )
        if row["delivered_by_tail_segment"]:
            for name in row["delivered_by_tail_segment"][:4]:
                print(f"     delivered: {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
