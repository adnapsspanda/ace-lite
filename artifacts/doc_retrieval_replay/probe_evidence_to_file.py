"""When the target IS in evidence, why does its file still not get delivered?

`v2-tool-execution-flow` phrasing B is the clearest instance:

    evidence slot 4 = docs/dsh-rust-architecture-v2.md   (the target document)
    delivered candidate_files[:8] does NOT contain it

So the docs channel found it and the file layer dropped it. That is a distinct
failure from "never recalled", and it means the OUTRANKED / ZERO_OVERLAP labels
were too coarse: there is a third state, "evidence present but file not
delivered".

The previous probe classified this case as `neither` because the *file* missed,
which is right for the judged column but hides that recall succeeded. This probe
splits the chain explicitly:

    section recall (in evidence?)  ->  file delivery (in candidate_files[:8]?)

using only real pipeline outputs. For each case and phrasing it prints both
halves so the gap location is unambiguous.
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

CASES = (
    ("v2-reuse-crate-count", "docs/dsh-reuse-policy.md"),
    ("v2-capability-session-storage", "docs/capability-matrix.md"),
    ("v2-dependency-direction", "docs/dsh-rust-architecture-v2.md"),
    ("v2-tool-execution-flow", "docs/dsh-rust-architecture-v2.md"),
)


def classify(root: Path, query: str, target: str) -> dict[str, object]:
    from ace_lite.cli_app.orchestrator_factory import run_plan

    index = run_plan(
        root=str(root),
        repo="dsh-rust",
        skills_dir=str(root / "skills"),
        top_k_files=TOP_K,
        chunk_disclosure="refs",
        query=query,
    )["index"]

    evidence = (index.get("docs") or {}).get("evidence") or []
    ev_paths = [str(e.get("path") or "") for e in evidence]
    files = [str(r.get("path") or "") for r in index.get("candidate_files", [])]
    top = files[:TOP_K]

    in_evidence = target in ev_paths
    in_files = target in top

    if not in_evidence and not in_files:
        state = "RECALL_MISS"
    elif in_evidence and not in_files:
        state = "EVIDENCE_LOST"
    elif not in_evidence and in_files:
        state = "FILE_WITHOUT_EVIDENCE"
    else:
        state = "DELIVERED"

    return {
        "query": query,
        "target": target,
        "in_evidence": in_evidence,
        "evidence_slot": (ev_paths.index(target) + 1) if in_evidence else 0,
        "in_candidate_files": in_files,
        "file_rank": (top.index(target) + 1) if in_files else 0,
        "state": state,
        "evidence_scores": [round(float(e.get("score") or 0.0), 2) for e in evidence],
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_evidence_to_file.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    sys.path.insert(0, str(HERE))
    from cases_v2 import PARAPHRASE_QUERIES

    report: dict[str, object] = {}
    with tempfile.TemporaryDirectory(prefix="e2f-") as tmp:
        root = prepare(Path(tmp))
        for case_id, target in CASES:
            pair = PARAPHRASE_QUERIES[case_id]
            rows = []
            for label, query in (("A", pair[0]), ("B", pair[1])):
                row = classify(root, query, target)
                row["phrasing"] = label
                rows.append(row)
                ev = f"evidence#{row['evidence_slot']}" if row["in_evidence"] else "not-in-evidence"
                fl = f"files#{row['file_rank']}" if row["in_candidate_files"] else "not-in-files"
                print(f"{case_id} [{label}] {row['state']:22} {ev:16} {fl}")
            report[case_id] = {"target": target, "phrasings": rows}

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print("\n=== chain states ===")
    tally: dict[str, int] = {}
    for case_id, row in report.items():
        for r in row["phrasings"]:
            tally[r["state"]] = tally.get(r["state"], 0) + 1
    for state, n in sorted(tally.items(), key=lambda kv: -kv[1]):
        print(f"  {state:22} {n}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
