"""Why does a section ranked #1 in the docs pool leave its own file at rank 0?

Measured state: for `doc-dependency-direction` the docs channel scores the target
section 3. 依赖方向 at full-pool rank **1**, yet `docs/directory-conventions.md`
never appears in `candidate_files` at ANY cutoff (wide rank 0), while the very
same file reaches rank 158 for `doc-crate-inventory`.

That combination is only possible if the docs channel is off for this query, so
the file never gets contributed to the candidate pool at all. This probe prints
the channel's own verdict (`enabled` / `reason`) and the resulting file rank for
several queries and policies, so the claim is measured rather than inferred.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from known_ceilings import prepare  # noqa: E402

DOCS = "docs/directory-conventions.md"

QUERIES = {
    "doc-dependency-direction": "which dependency directions between crates are allowed",
    "doc-crate-inventory": "what crates exist in the workspace",
    "doc-stage-gate": "which directory is allowed to exist at each stage of the migration",
}
POLICIES = (None, "doc_intent", "general")


def run(root: Path, query: str, policy: str | None) -> dict[str, object]:
    from ace_lite.cli_app.orchestrator_factory import run_plan

    kwargs = {"retrieval_policy": policy} if policy else {}
    index = run_plan(
        root=str(root),
        repo="dsh-rust",
        skills_dir=str(root / "skills"),
        top_k_files=200,
        chunk_disclosure="refs",
        query=query,
        **kwargs,
    )["index"]
    docs = index.get("docs") or {}
    files = [str(r.get("path") or "") for r in index.get("candidate_files", [])]
    rank = files.index(DOCS) + 1 if DOCS in files else 0
    return {
        "policy": policy,
        "docs_enabled": docs.get("enabled"),
        "docs_reason": docs.get("reason"),
        "section_pool_size": docs.get("section_pool_size"),
        "file_rank_wide": rank,
        "n_candidate_files": len(files),
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_docs_channel_gate.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    report: dict[str, object] = {}
    with tempfile.TemporaryDirectory(prefix="gate-") as tmp:
        root = prepare(Path(tmp))
        for name, query in QUERIES.items():
            rows = []
            for policy in POLICIES:
                row = run(root, query, policy)
                rows.append(row)
                print(
                    f"{name:26} policy={str(policy):11} "
                    f"docs={str(row['docs_enabled']):5} "
                    f"reason={str(row['docs_reason']):18} "
                    f"pool={row['section_pool_size']:>4} "
                    f"file_rank={row['file_rank_wide']}"
                )
            report[name] = rows

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
