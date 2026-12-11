"""Audit evidence slot allocation: how many of the 8 slots are wasted?

The OUTRANKED cases fill the docs-channel evidence window (8 entries) with
entries whose score is at or below the cutoff, while the target section does not
appear at all. Before concluding "the target lost on score", one has to check
whether the window itself is being spent well: if several entries come from the
*same document*, those slots bought no extra coverage, and capping repeats per
document is a fix that needs no new mechanism.

Measurement rule (learned four times now): read only what the real pipeline
returns -- `docs.evidence` and `candidate_files`. Never rebuild ranking.

Reports per query:
  * slot count, distinct documents, duplicate slots
  * the per-document multiplicities
  * whether the target document is present, and if so at which slot
"""

from __future__ import annotations

import json
import sys
import tempfile
from collections import Counter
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


def audit(root: Path, query: str, target: str) -> dict[str, object]:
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
    paths = [str(e.get("path") or "") for e in evidence]
    counts = Counter(paths)
    distinct = len(counts)
    slots = len(paths)

    return {
        "query": query,
        "target": target,
        "slots": slots,
        "distinct_documents": distinct,
        "duplicate_slots": slots - distinct,
        "per_document": [
            {"path": p, "n": n, "headings": [
                str(e.get("heading") or "")
                for e in evidence if str(e.get("path") or "") == p
            ]}
            for p, n in counts.most_common()
        ],
        "target_present": target in counts,
        "target_slot": (paths.index(target) + 1) if target in paths else 0,
        "scores": [round(float(e.get("score") or 0.0), 2) for e in evidence],
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_evidence_slots.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    sys.path.insert(0, str(HERE))
    from cases_v2 import PARAPHRASE_QUERIES

    report: dict[str, object] = {}
    with tempfile.TemporaryDirectory(prefix="slots-") as tmp:
        root = prepare(Path(tmp))
        for case_id, target in CASES:
            pair = PARAPHRASE_QUERIES[case_id]
            rows = []
            for label, query in (("A", pair[0]), ("B", pair[1])):
                row = audit(root, query, target)
                row["phrasing"] = label
                rows.append(row)
                print(f"== {case_id} [{label}]")
                print(
                    f"   slots={row['slots']} distinct={row['distinct_documents']} "
                    f"dup={row['duplicate_slots']} target_present={row['target_present']}"
                )
                dupes = [d for d in row["per_document"] if d["n"] > 1]
                if dupes:
                    for d in dupes:
                        print(f"   DUP x{d['n']}: {d['path']}")
                print(f"   scores={row['scores']}")
            report[case_id] = {"target": target, "phrasings": rows}

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print("\n=== summary ===")
    for case_id, row in report.items():
        parts = []
        for r in row["phrasings"]:
            parts.append(f"[{r['phrasing']}] dup={r['duplicate_slots']}")
        print(f"  {case_id:32} {' '.join(parts)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
