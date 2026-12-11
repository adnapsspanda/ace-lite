"""Is the paraphrase holdout still stable? Nothing has measured it since M1.

`cases_v2.py` holds 11 cases and, for each, two phrasings of the same question:

    "who owns session state and events"
    "which component is the single owner of session state and the event log"

The pair exists so an improvement that learned the *wording* rather than the
concept shows up as a gap between the two phrasings. But nothing in the
regression gate reads `cases_v2.py`: only three M1/N2-era experiment scripts do,
and they are not run.

That is the same shape as the Chinese blind spot just found -- a whole case set
that no gate can see. Since the last three rounds moved the router twice
(stopwords, then question words), the honest question is whether the holdout has
drifted while nobody was looking.

This runs both phrasings of every pair through the real entry and reports:

  * per case: file/section hit for phrasing A and phrasing B, and whether the two
    agree
  * the gap between phrasings, which is the overfitting signal the pair exists for

A large A/B gap means delivery depends on wording, which is exactly what the
pair was designed to catch.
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


def run(root: Path, query: str, truth) -> dict[str, object]:
    from ace_lite.cli_app.orchestrator_factory import run_plan

    index = run_plan(
        root=str(root),
        repo="dsh-rust",
        skills_dir=str(root / "skills"),
        top_k_files=TOP_K,
        chunk_disclosure="refs",
        query=query,
    )["index"]
    files = [str(r.get("path") or "") for r in index.get("candidate_files", [])]
    targets = tuple(str(p) for p in (truth.files or ()))
    chunks = index.get("candidate_chunks", []) or []

    file_hit = any(p in targets for p in files[:TOP_K])
    file_rank = next((files.index(p) + 1 for p in targets if p in files[:TOP_K]), 0)

    section_hit = False
    if truth.sections:
        for spec in truth.sections:
            for c in chunks:
                if str(c.get("path") or "") != spec.path:
                    continue
                line = int(c.get("lineno") or 0)
                if spec.line_start <= line <= spec.line_end:
                    section_hit = True
                    break
    return {
        "query": query,
        "file_hit": file_hit,
        "file_rank": file_rank,
        "section_hit": section_hit,
        "top8": files[:TOP_K],
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_paraphrase_stability.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    from cases_v2 import PARAPHRASE_QUERIES, V2_CASES

    rows = []
    with tempfile.TemporaryDirectory(prefix="para-") as tmp:
        root = prepare(Path(tmp))
        for truth in V2_CASES:
            pair = PARAPHRASE_QUERIES.get(truth.case_id)
            if not pair:
                continue
            a = run(root, pair[0], truth)
            b = run(root, pair[1], truth)
            agree = a["file_hit"] == b["file_hit"]
            rows.append(
                {
                    "case_id": truth.case_id,
                    "a": a,
                    "b": b,
                    "file_agree": agree,
                    "a_only": bool(a["file_hit"]) and not bool(b["file_hit"]),
                    "b_only": bool(b["file_hit"]) and not bool(a["file_hit"]),
                }
            )
            mark = "  " if agree else ("AB" if a["file_hit"] else "BA")
            print(
                f"{mark} {truth.case_id:32} "
                f"A={'Y' if a['file_hit'] else '-'}({a['file_rank']:2}) "
                f"B={'Y' if b['file_hit'] else '-'}({b['file_rank']:2})"
            )

    a_hits = sum(1 for r in rows if r["a"]["file_hit"])
    b_hits = sum(1 for r in rows if r["b"]["file_hit"])
    disagreements = [r["case_id"] for r in rows if not r["file_agree"]]
    a_only = [r["case_id"] for r in rows if r["a_only"]]
    b_only = [r["case_id"] for r in rows if r["b_only"]]

    report = {
        "n_pairs": len(rows),
        "phrasing_a_file_hits": a_hits,
        "phrasing_b_file_hits": b_hits,
        "disagreements": disagreements,
        "a_only_hits": a_only,
        "b_only_hits": b_only,
        "rows": rows,
        "note": (
            "phrasing A is also the set's main query; phrasing B is the holdout. "
            "A/B disagreement means delivery depends on wording."
        ),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print()
    print(f"pairs={len(rows)}  A hits={a_hits}  B hits={b_hits}")
    print(f"disagreements ({len(disagreements)}): {disagreements or 'none'}")
    print(f"A-only (holdout loses): {a_only or 'none'}")
    print(f"B-only (holdout gains): {b_only or 'none'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
