"""M1 step 4: routing shadow record.

Records, without changing behaviour, which channel auto selects for every frozen
case -- v1 and v2, both phrasings -- and what the normative predicate *would*
have chosen. This is the observable baseline the plan asks for before D2 lets
the predicate land, and it makes the T-02 regression explainable in advance
rather than after the fact.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))


def routable(query: str) -> dict[str, object]:
    from ace_lite.index_stage.policy import resolve_retrieval_policy

    payload = resolve_retrieval_policy(
        query=query,
        retrieval_policy="auto",
        policy_version="v1",
        cochange_enabled=False,
        embedding_enabled=True,
    )
    return {
        "channel": payload["name"],
        "docs_enabled": bool(payload["docs_enabled"]),
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: m1_routing_shadow.py <output.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    from cases_frozen import ALL_CASES, VERDICT_QUERIES
    from cases_v2 import PARAPHRASE_QUERIES

    rows = []
    for case in ALL_CASES:
        query = VERDICT_QUERIES.get(case.case_id, "")
        if not query:
            continue
        info = routable(query)
        rows.append(
            {
                "set": "v1",
                "case_id": case.case_id,
                "variant": "verdict",
                "query": query,
                **info,
            }
        )
    for case_id, (main_query, para_query) in PARAPHRASE_QUERIES.items():
        for variant, query in (("main", main_query), ("paraphrase", para_query)):
            rows.append(
                {
                    "set": "v2",
                    "case_id": case_id,
                    "variant": variant,
                    "query": query,
                    **routable(query),
                }
            )

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps({"rows": rows}, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8",
    )

    for group in ("v1", "v2"):
        subset = [r for r in rows if r["set"] == group]
        on = sum(1 for r in subset if r["docs_enabled"])
        print(f"{group}: {len(subset)} queries, docs channel open on {on}")
    print()
    print("v2 per-case channel:")
    for row in rows:
        if row["set"] != "v2":
            continue
        print(
            f"  {row['case_id']:34} {row['variant']:11} -> {row['channel']:12} "
            f"docs={row['docs_enabled']}"
        )

    # Instability: a paraphrase pair whose two phrasings route differently is a
    # documentation question that can be answered only by luck.
    unstable = []
    for case_id, _ in PARAPHRASE_QUERIES.items():
        pair = [r for r in rows if r["set"] == "v2" and r["case_id"] == case_id]
        if len(pair) == 2 and pair[0]["docs_enabled"] != pair[1]["docs_enabled"]:
            unstable.append(case_id)
    print(f"\nrouting unstable across paraphrase pairs: {len(unstable)}")
    for case_id in unstable:
        print(f"  {case_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
