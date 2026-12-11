"""Why do the four `neither` pairs fail under BOTH phrasings?

These four are not wording-sensitive: both phrasings miss. So they are a recall
gap that can be diagnosed independently of the paraphrase question.

    v2-dependency-direction         -> docs/dsh-rust-architecture-v2.md
    v2-tool-execution-flow          -> ?
    v2-reuse-crate-count            -> docs/dsh-reuse-policy.md
    v2-capability-session-storage   -> docs/capability-matrix.md

Measurement rule for this probe, learned the hard way three times already: **never
re-implement ranking.** Calling `_load_sections` + `_rank_sections` directly is
what produced a "rank 2 in the pool" reading for a section that the real pipeline
never surfaced. So this reads only what the real pipeline reports: the docs
channel's own `evidence` list, its `enabled`/`reason`, and the delivered
`candidate_files`.

The question it answers per case: is the target document

  (a) absent from the index entirely          -> indexing gap
  (b) present, channel off                     -> routing gap
  (c) channel on, target section not in top-N  -> section-match gap
  (d) channel on, target section in evidence,
      yet the file not in candidate_files      -> evidence-to-file gap
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

from known_ceilings import prepare  # noqa: E402

TOP_K = 8

NEITHER_CASES = (
    "v2-dependency-direction",
    "v2-tool-execution-flow",
    "v2-reuse-crate-count",
    "v2-capability-session-storage",
)


def probe(root: Path, query: str, targets: tuple[str, ...]) -> dict[str, object]:
    from ace_lite.cli_app.orchestrator_factory import run_plan

    index = run_plan(
        root=str(root),
        repo="dsh-rust",
        skills_dir=str(root / "skills"),
        top_k_files=TOP_K,
        chunk_disclosure="refs",
        query=query,
    )["index"]

    docs = index.get("docs") or {}
    evidence = docs.get("evidence") or []
    ev_paths = [str(e.get("path") or "") for e in evidence]
    files = [str(r.get("path") or "") for r in index.get("candidate_files", [])]

    target_in_evidence = [p for p in ev_paths if p in targets]
    target_in_files = [p for p in files[:TOP_K] if p in targets]
    target_exists = [p for p in targets if (root / p).is_file()]
    target_in_evidence_wide = any(p in ev_paths for p in targets)

    if not target_exists:
        verdict = "INDEXING_GAP: target file not in corpus at all"
    elif not docs.get("enabled"):
        verdict = f"ROUTING_GAP: channel off ({docs.get('reason')})"
    elif not target_in_evidence_wide:
        verdict = "SECTION_GAP: channel on, target never in evidence"
    elif not target_in_files:
        verdict = "EVIDENCE_TO_FILE_GAP: target in evidence, file not delivered"
    else:
        verdict = "HIT"

    return {
        "query": query,
        "targets": targets,
        "target_exists": target_exists,
        "docs_enabled": docs.get("enabled"),
        "docs_reason": docs.get("reason"),
        "evidence_count": len(evidence),
        "evidence_paths": ev_paths,
        "target_in_evidence": target_in_evidence,
        "target_in_top_files": target_in_files,
        "evidence_scores": [round(float(e.get("score") or 0.0), 2) for e in evidence],
        "verdict": verdict,
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_neither_recall.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    sys.path.insert(0, str(HERE))
    from cases_v2 import PARAPHRASE_QUERIES, V2_CASES

    by_id = {c.case_id: c for c in V2_CASES}
    report: dict[str, object] = {}

    with tempfile.TemporaryDirectory(prefix="neither-") as tmp:
        root = prepare(Path(tmp))
        for case_id in NEITHER_CASES:
            truth = by_id.get(case_id)
            if truth is None:
                report[case_id] = {"error": "case not found"}
                continue
            targets = tuple(str(p) for p in (truth.files or ()))
            # Both phrasings miss, so report each to show the failure is not wording.
            pair = PARAPHRASE_QUERIES[case_id]
            rows = []
            for label, query in (("A", pair[0]), ("B", pair[1])):
                row = probe(root, query, targets)
                row["phrasing"] = label
                rows.append(row)
            report[case_id] = {"targets": targets, "phrasings": rows}

            print(f"== {case_id}  targets={targets}")
            for row in rows:
                print(f"   [{row['phrasing']}] enabled={row['docs_enabled']} "
                      f"reason={row['docs_reason']} evidence={row['evidence_count']}")
                print(f"        verdict: {row['verdict']}")
                if row["evidence_paths"]:
                    print(f"        evidence: {row['evidence_paths'][:5]}")
                    print(f"        scores  : {row['evidence_scores'][:5]}")
            print()

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
