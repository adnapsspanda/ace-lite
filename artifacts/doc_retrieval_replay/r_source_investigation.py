"""R: why does `auto` -> doc_intent differ from an explicit doc_intent?

Same query, same resolved policy name, different file window:

    auto           -> eight crates/*/src/lib.rs, target absent
    doc_intent     -> docs/directory-conventions.md first, target present

The only field that differs in the resolved payload is `source` ("auto" vs
"configured"), and priors.py gates three behaviours on `source == "auto"`:

    line 504  tests-path penalty
    line 535  impl-path boost
    line 579  rankers focus boost

The earlier attempt to test this failed because patching
`ace_lite.index_stage.policy.resolve_retrieval_policy` has no effect: the
function is resolved once into `pipeline.stages.index` globals and handed to the
bootstrap as a callable. This patches that binding instead, and also flips each
of the three behaviours independently so the culprit is identified rather than
guessed.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

QUERY = "what are the rules for lib.rs in a crate"
TARGET = "docs/directory-conventions.md"
TOP_K = 8


def run(root: str, *, source: str | None, zero_gates: bool) -> dict[str, Any]:
    """Run once, optionally forcing `source` and/or zeroing the gated weights."""
    import ace_lite.pipeline.stages.index as index_stage

    original = index_stage.resolve_retrieval_policy

    def patched(**kwargs: Any) -> dict[str, Any]:
        payload = dict(original(**kwargs))
        if source is not None:
            payload["source"] = source
        if zero_gates:
            # Make all three `source == "auto"` branches inert without touching
            # the policy name, so only the gating changes.
            payload["tests_path_penalty"] = 0.0
            payload["impl_path_boost"] = 0.0
            payload["rankers_focus_boost"] = 0.0
        return payload

    index_stage.resolve_retrieval_policy = patched
    try:
        from ace_lite.cli_app.orchestrator_factory import run_plan

        result = run_plan(
            root=root,
            repo="dsh-rust",
            skills_dir=str(Path(root) / "skills"),
            top_k_files=TOP_K,
            chunk_disclosure="refs",
            query=QUERY,
        )["index"]
    finally:
        index_stage.resolve_retrieval_policy = original

    files = [str(r.get("path") or "") for r in result.get("candidate_files", [])]
    return {
        "target_present": TARGET in files,
        "target_rank": (files.index(TARGET) + 1) if TARGET in files else 0,
        "files": files,
    }


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: r_source_investigation.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    arms = {
        "baseline": run(root, source=None, zero_gates=False),
        "source=auto": run(root, source="auto", zero_gates=False),
        "source=configured": run(root, source="configured", zero_gates=False),
        "gates_zeroed": run(root, source=None, zero_gates=True),
        "source=auto+gates_zeroed": run(root, source="auto", zero_gates=True),
    }

    report = {"query": QUERY, "arms": arms}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    for name, data in arms.items():
        print(
            f"{name:26} target={str(data['target_present']):5} rank={data['target_rank']}"
        )
        print(f"   {data['files'][:4]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
