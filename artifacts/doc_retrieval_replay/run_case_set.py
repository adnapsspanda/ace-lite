"""Run a case set through the public entry and report the four columns.

Shares the scoring with run_gate.py; this variant takes the case module and the
query table as parameters so v1 and v2 can be measured the same way.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gate import CaseResult, CaseTruth, evaluate, evaluate_refs_readback, summarise  # noqa: E402

TOP_K_FILES = 8


def _matching_chunk(chunks: list[dict[str, Any]], truth: CaseTruth) -> dict[str, Any] | None:
    for item in chunks:
        name = str(item.get("qualified_name") or "")
        if any(spec.matches(name) for spec in truth.sections):
            return item
    return None


def run_case(
    root: str, truth: CaseTruth, query: str, *, disclosure: str
) -> dict[str, Any]:
    from ace_lite.cli_app.orchestrator_factory import run_plan

    index = run_plan(
        root=root,
        repo="dsh-rust",
        skills_dir=str(Path(root) / "skills"),
        top_k_files=TOP_K_FILES,
        chunk_disclosure=disclosure,
        query=query,
    )["index"]
    chunks = index.get("candidate_chunks", []) or []

    result = evaluate(
        truth=truth,
        candidate_files=index.get("candidate_files", []) or [],
        candidate_chunks=chunks,
        top_k_files=TOP_K_FILES,
    )
    payload = result.as_dict()
    payload["disclosure"] = disclosure
    payload["query"] = query
    payload["file_rank"] = result.file_rank

    if disclosure == "refs" and truth.sections:
        target = _matching_chunk(chunks, truth)
        path = Path(root) / truth.sections[0].path
        file_lines = (
            path.read_text(encoding="utf-8", errors="replace").splitlines()
            if path.is_file()
            else []
        )
        readback = evaluate_refs_readback(
            truth=truth, chunk=target, file_lines=file_lines
        )
        payload["refs_readback"] = readback.as_dict()
        payload["answer_visible"] = readback.answer_visible
        payload["missing_facts"] = list(readback.missing_facts)
        payload["answer_source"] = "refs_readback"
    return payload


def main(argv: list[str]) -> int:
    if len(argv) != 5:
        print(
            "usage: run_case_set.py <corpus-root> <output.json> <v1|v2> <refs|snippet>",
            file=sys.stderr,
        )
        return 2
    root, out_path, which, disclosure = argv[1], Path(argv[2]), argv[3], argv[4]

    if which == "v2":
        from cases_v2 import PARAPHRASE_QUERIES, V2_CASES

        cases = V2_CASES
        # Judge on the first phrasing; the second is the paraphrase holdout.
        queries = {cid: pair[0] for cid, pair in PARAPHRASE_QUERIES.items()}
        paraphrases = {cid: pair[1] for cid, pair in PARAPHRASE_QUERIES.items()}
    else:
        from cases_frozen import ALL_CASES, VERDICT_QUERIES

        cases = ALL_CASES
        queries = dict(VERDICT_QUERIES)
        paraphrases = {}

    rows = []
    for truth in cases:
        rows.append(run_case(root, truth, queries[truth.case_id], disclosure=disclosure))

    paraphrased = []
    for truth in cases:
        if truth.case_id not in paraphrases:
            continue
        paraphrased.append(
            run_case(
                root, truth, paraphrases[truth.case_id], disclosure=disclosure
            )
            | {"case_id": truth.case_id, "variant": "paraphrase"}
        )

    def tally(items: list[dict[str, Any]]) -> dict[str, Any]:
        return summarise(
            [
                CaseResult(
                    case_id=row["case_id"],
                    file_hit=row["file_hit"],
                    file_rank=row["file_rank"],
                    section_hit=row["section_hit"],
                    section_rank=row["section_rank"],
                    symbol_hit=row["symbol_hit"],
                    symbol_rank=row["symbol_rank"],
                    answer_visible=row["answer_visible"],
                    missing_facts=tuple(row["missing_facts"]),
                    notes=tuple(row["notes"]),
                    requires_section=row["requires_section"],
                    requires_answer=row["requires_answer"],
                    requires_symbol=row["requires_symbol"],
                )
                for row in items
            ]
        )

    report = {
        "set": which,
        "disclosure": disclosure,
        "summary": tally(rows),
        "rows": rows,
        "paraphrase_summary": tally(paraphrased) if paraphrased else None,
        "paraphrase_rows": paraphrased,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    def fmt(s: dict[str, Any], h: str, n: str) -> str:
        d = s.get(n) or 0
        return f"{s.get(h, 0)}/{d}" if d else "n/a"

    for label, s in (("verdict", report["summary"]), ("paraphrase", report["paraphrase_summary"])):
        if not s:
            continue
        print(
            f"{label:11} n={s['n_cases']:2} file={fmt(s,'file_hits','file_n'):>6} "
            f"section={fmt(s,'section_hits','section_n'):>6} "
            f"symbol={fmt(s,'symbol_hits','symbol_n'):>6} "
            f"answer={fmt(s,'answer_visible','answer_n'):>6} mrr={s['mrr']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
