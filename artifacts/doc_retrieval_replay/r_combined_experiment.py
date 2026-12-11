"""R: route fix + priors gating, applied together.

Measured individually:
  * priors gating alone    section 2->4 but legacy-zstd-decode loses its file hit
  * route fix alone        (not yet tested as a pair)

The suspicion is that the file hit was lost precisely because the route had put
that code question on the docs channel, where dropping the code-oriented priors
left nothing to keep the source file in the window. If the route keeps code
questions off the docs channel, the priors may be relaxed without the loss.

This applies both at once via temporary monkeypatches (no source edits) and
compares against the baseline, so the decision is measured before any patch is
written.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

TOP_K = 8
# Queries that ask about code mechanics but are currently routed to doc_intent.
# Keeping them off the docs channel is the "route fix" half.
CODE_MECHANICS_PREFIXES = ("how is ", "how are ", "how does ", "where are ", "which function")
DOC_POLICY_NAMES = frozenset({"doc_intent"})


def wants_code_channel(query: str) -> bool:
    return str(query or "").strip().lower().startswith(CODE_MECHANICS_PREFIXES)


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: r_combined_experiment.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    import ace_lite.index_stage.priors as priors_module
    import ace_lite.pipeline.stages.index as index_stage
    from ace_lite.cli_app.orchestrator_factory import run_plan
    from ace_lite.index_stage.policy import resolve_retrieval_policy as base_resolve
    from cases_frozen import ALL_CASES, VERDICT_QUERIES
    from gate import evaluate

    original_resolve = index_stage.resolve_retrieval_policy

    def patched_resolve(**kwargs: Any) -> dict[str, Any]:
        payload = dict(original_resolve(**kwargs))
        query = str(kwargs.get("query") or "")
        if wants_code_channel(query) and payload.get("name") in DOC_POLICY_NAMES:
            # Half 1: a code-mechanics question must not land on the docs channel.
            payload = dict(
                base_resolve(
                    query=kwargs.get("query"),
                    retrieval_policy="general",
                    policy_version=kwargs.get("policy_version", "v1"),
                    cochange_enabled=kwargs.get("cochange_enabled", False),
                    embedding_enabled=kwargs.get("embedding_enabled", True),
                )
            )
            return payload
        if payload.get("name") in DOC_POLICY_NAMES:
            # Half 2: a docs profile keeps the code-oriented priors off. Setting
            # `source` to "configured" is exactly what the unpatched priors
            # reads, so no priors.py change is needed to measure this.
            payload["source"] = "configured"
        return payload

    index_stage.resolve_retrieval_policy = patched_resolve
    try:
        rows = []
        for truth in ALL_CASES:
            query = VERDICT_QUERIES.get(truth.case_id, "")
            if not query:
                continue
            index = run_plan(
                root=root,
                repo="dsh-rust",
                skills_dir=str(Path(root) / "skills"),
                top_k_files=TOP_K,
                chunk_disclosure="refs",
                query=query,
            )["index"]
            result = evaluate(
                truth=truth,
                candidate_files=index.get("candidate_files", []) or [],
                candidate_chunks=index.get("candidate_chunks", []) or [],
                top_k_files=TOP_K,
            )
            rows.append(result.as_dict() | {"case_id": truth.case_id})
    finally:
        index_stage.resolve_retrieval_policy = original_resolve

    summary = {
        col: sum(1 for r in rows if r.get(col))
        for col in ("file_hit", "section_hit", "symbol_hit", "answer_visible")
    }
    report = {"summary": summary, "rows": rows}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print("combined (route fix + priors gating):")
    for col, value in summary.items():
        print(f"   {col:16} {value}")
    print("\nper-case that matter:")
    for row in rows:
        if row["case_id"] in (
            "legacy-zstd-decode",
            "mcp-child-reaping",
            "doc-lib-rs-rules",
            "core-crate-naming",
            "doc-session-store-naming",
        ):
            print(
                f"   {row['case_id']:26} file={row['file_hit']} "
                f"section={row['section_hit']} answer={row['answer_visible']}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
