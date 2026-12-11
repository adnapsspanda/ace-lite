"""Is capping per-document repeats really impossible, or just the cap values tried?

The manager tried cap=2 and cap=3 and concluded the idea is dead:

  * cap=2 breaks `negative-adjacent-section-overlap`, which needs several sections
    of one document present at once so it can verify that 2.2 is *not* credited
    for 1.1's answer. Measured composition of its evidence: 5 of 8 rows are
    directory-conventions.md, including 1.1 (score 25.34), 2.2 (23.68) and 2.1
    (16.67).
  * cap=3 changes nothing at all, because the repeats happen to number exactly 3.

Both readings are right, but they only test one *shape* of the idea: a uniform cap.
The negative case does not argue against limiting repeats -- it argues that this
particular document needs at least three rows. A per-document cap that keeps the
top-N by score, applied only when a document exceeds N, is the same family and is
not ruled out by either measurement.

This measures caps 3..6 against the negative case's own requirement (both 1.1 and
2.2 must survive) before anything else, because that is the binding constraint.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

NEG_QUERY = "why can the core crate can not be named core and what package name is used instead"
NEG_QUERY_ALT = "why can the core crate not be named core and what package name is used instead"
TARGET = "docs/directory-conventions.md"
MUST_KEEP = ("1.1", "2.2")


def apply_cap(evidence: list[dict[str, Any]], cap: int) -> list[dict[str, Any]]:
    """Keep the highest-scoring `cap` rows per document; order preserved."""
    kept: list[dict[str, Any]] = []
    seen: dict[str, int] = {}
    for row in evidence:
        path = str(row.get("path") or "")
        count = seen.get(path, 0)
        if count >= cap:
            continue
        seen[path] = count + 1
        kept.append(row)
    return kept


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: cap_shape_probe.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    from ace_lite.cli_app.orchestrator_factory import run_plan
    from cases_frozen import ALL_CASES, VERDICT_QUERIES

    # Start with the binding constraint: can the negative case survive a cap?
    neg_truth = next(
        c for c in ALL_CASES if c.case_id == "negative-adjacent-section-overlap"
    )
    neg_query = VERDICT_QUERIES["negative-adjacent-section-overlap"]

    index = run_plan(
        root=root,
        repo="dsh-rust",
        skills_dir=str(Path(root) / "skills"),
        top_k_files=8,
        chunk_disclosure="refs",
        query=neg_query,
    )["index"]
    evidence = [r for r in ((index.get("docs") or {}).get("evidence") or [])]

    print(f"negative case evidence ({len(evidence)} rows):")
    for row in evidence:
        print(
            f"   {str(row.get('path'))[:44]:46} {str(row.get('heading'))[:28]:30} "
            f"{round(float(row.get('score') or 0), 2)}"
        )

    survival: dict[str, Any] = {}
    for cap in (3, 4, 5, 6):
        kept = apply_cap(evidence, cap)
        headings = [str(r.get("heading") or "") for r in kept]
        anchors_present = {
            anchor: any(anchor in h for h in headings) for anchor in MUST_KEEP
        }
        survival[cap] = {
            "rows_kept": len(kept),
            "target_rows": sum(1 for r in kept if str(r.get("path")) == TARGET),
            "anchors_present": anchors_present,
            "survives": all(anchors_present.values()),
            "headings": headings,
        }
        print(
            f"\ncap={cap}: kept={len(kept)} target_rows={survival[cap]['target_rows']} "
            f"anchors={anchors_present} survives={survival[cap]['survives']}"
        )

    report = {"query": neg_query, "evidence": evidence, "caps": survival}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    viable = [cap for cap, data in survival.items() if data["survives"]]
    print(f"\ncaps that keep the negative case intact: {viable or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
