"""Does adding CJK tokens to the *query* help, and is the dilution objection right?

The manager measured that a naive bigram append takes the Chinese set from 3/5 to
1/5 and concluded that CJK query tokens cannot work. The mechanism it proposed is
dilution: Chinese bigrams appear in most of 1825 sections, so their IDF is tiny,
yet they consume slots in a 16-term budget and push out English terms that were
carrying the query.

That is a real hazard but it points at the *ordering and cap*, not at CJK tokens
themselves. `extract_terms` has a 16-term budget (EXTRACT_TERMS_MAX) and appends
in a fixed order: compound phrases first, then ASCII tokens, then code tokens.
Where the CJK tokens land in that order decides whether they dilute anything.

This measures four placements against the real public entry and the Chinese case
set, so the answer is which placement (if any) helps rather than whether
"bigrams" as a category help:

    baseline      no CJK query tokens, as today
    append        after everything (the manager's arm, for comparison)
    before-compound  inserted before the compound phrases
    oversize-only  only when the ASCII extraction produced nothing
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

TOP_K = 8
COLUMNS = ("file_hit", "section_hit", "answer_visible")


def run_arm(root: str, arm: str) -> dict[str, Any]:
    import ace_lite.index_stage.terms as terms_module
    from ace_lite.cli_app.orchestrator_factory import run_plan
    from ace_lite.index_stage.docs_channel_loading import cjk_tokens
    from cases_zh import CHINESE_CASES, CHINESE_VERDICT_QUERIES, self_check
    from gate import evaluate

    original = terms_module.extract_terms

    def patched(*, query: str, memory_stage: dict[str, Any], query_expansion_enabled=None):
        base = original(
            query=query,
            memory_stage=memory_stage,
            query_expansion_enabled=query_expansion_enabled,
        )
        if arm == "baseline":
            return base
        extra = [t for t in cjk_tokens(query) if len(t) >= 2]
        if not extra:
            return base
        if arm == "append":
            return list(base) + [t for t in extra if t not in base]
        if arm == "before-compound":
            # CJK first so they are not pushed out by the 16-term budget.
            return [t for t in extra if t not in base] + list(base)
        if arm == "oversize-only":
            ascii_only = [t for t in base if t.isascii()]
            if len(ascii_only) > 0:
                return base
            return [t for t in extra if t not in base] + list(base)
        return base

    terms_module.extract_terms = patched
    try:
        if self_check():
            raise SystemExit("Chinese case set is malformed")
        rows = []
        for truth in CHINESE_CASES:
            query = CHINESE_VERDICT_QUERIES[truth.case_id]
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
            rows.append(result.as_dict() | {"case_id": truth.case_id, "query": query})
    finally:
        terms_module.extract_terms = original

    return {
        "totals": {c: sum(1 for r in rows if r.get(c)) for c in COLUMNS},
        "rows": rows,
    }


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: cjk_query_tokens.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    arms = {
        name: run_arm(root, name)
        for name in ("baseline", "append", "before-compound", "oversize-only")
    }

    report = {"arms": arms}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    base_hits = {r["case_id"] for r in arms["baseline"]["rows"] if r.get("file_hit")}
    for name, data in arms.items():
        t = data["totals"]
        gained = [
            r["case_id"]
            for r in data["rows"]
            if r.get("file_hit") and r["case_id"] not in base_hits
        ]
        lost = [
            r["case_id"]
            for r in data["rows"]
            if not r.get("file_hit") and r["case_id"] in base_hits
        ]
        print(f"{name:16} {t}  gained={gained} lost={lost}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
