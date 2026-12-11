"""For the `neither` cases: zero overlap, or scored-but-outranked?

The pool probe showed all three target documents ARE loaded (49 / 33 / 12
sections), and the token check showed at least one target heading DOES share a
token with the query:

    "二、Session、模型与存储"  vs  "which session and storage capabilities are supported"
    shared: {"session"}

So this is not the zero-token semantic gap documented for the symbol layer. It is
"matched, scored, out-ranked". That distinction changes what could fix it, so it
has to be measured rather than assumed.

Method constraint: no re-implementation of ranking. This reads the *delivered*
evidence list and asks whether the target appears in it and at what position. For
position, it uses the channel's own ordering (`docs.evidence` is already ordered
by score), not a rebuilt ranker. If the target is absent from the delivered list
entirely, the honest answer is "not surfaced", not a fabricated rank.
"""

from __future__ import annotations

import json
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

from known_ceilings import prepare  # noqa: E402

TOP_K = 8

CASES = (
    ("v2-dependency-direction", "docs/dsh-rust-architecture-v2.md"),
    ("v2-tool-execution-flow", "docs/dsh-rust-architecture-v2.md"),
    ("v2-reuse-crate-count", "docs/dsh-reuse-policy.md"),
    ("v2-capability-session-storage", "docs/capability-matrix.md"),
)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_neither_overlap.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    sys.path.insert(0, str(HERE))
    from cases_v2 import PARAPHRASE_QUERIES
    from ace_lite.cli_app.orchestrator_factory import run_plan
    from ace_lite.index_stage import docs_channel as dc
    from ace_lite.index_stage.terms import extract_terms

    report: dict[str, object] = {}
    with tempfile.TemporaryDirectory(prefix="ov-") as tmp:
        root = prepare(Path(tmp))
        sections, *_ = dc._load_sections(root=root, max_files=160, max_section_chars=2600)

        for case_id, target in CASES:
            pair = PARAPHRASE_QUERIES[case_id]
            rows = []
            for label, query in (("A", pair[0]), ("B", pair[1])):
                terms = {str(t) for t in extract_terms(query=query, memory_stage={})}
                heads = [
                    (str(s.get("heading") or ""), s)
                    for s in sections
                    if str(s.get("path") or "") == target
                ]
                # Token overlap between the query's terms and each heading.
                overlapping = []
                for head, _sec in heads:
                    toks = set(re.findall(r"[a-z0-9_]+", head.lower()))
                    shared = toks & terms
                    if shared:
                        overlapping.append({"heading": head, "shared": sorted(shared)})

                # What the real pipeline delivered.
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
                target_pos = next(
                    (i + 1 for i, p in enumerate(ev_paths) if p == target), 0
                )

                if not overlapping:
                    cls = "ZERO_OVERLAP: no target heading shares a token"
                elif target_pos == 0:
                    cls = "OUTRANKED: overlap exists, target not in delivered evidence"
                else:
                    cls = f"DELIVERED_AT_{target_pos}"

                rows.append(
                    {
                        "phrasing": label,
                        "query": query,
                        "query_terms": sorted(terms),
                        "overlapping_headings": overlapping[:5],
                        "n_overlapping": len(overlapping),
                        "target_position_in_evidence": target_pos,
                        "evidence_count": len(evidence),
                        "evidence_paths": ev_paths,
                        "classification": cls,
                    }
                )
                print(f"{case_id} [{label}] {cls}")
                print(f"   q_terms={sorted(terms)[:8]}")
                print(f"   overlapping={len(overlapping)}  target_pos={target_pos}/{len(evidence)}")
            report[case_id] = {"target": target, "phrasings": rows}
            print()

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print("=== summary ===")
    for case_id, row in report.items():
        marks = [r["classification"].split(":")[0] for r in row["phrasings"]]
        print(f"  {case_id:32} {marks}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
