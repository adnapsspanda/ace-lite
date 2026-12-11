"""Run the frozen case set through the public entry and print the four columns.

Single source of truth: :mod:`cases_frozen`. This runner deliberately holds no
case data of its own -- an earlier version duplicated the truth table here and
the two promptly drifted apart.

Every column is reported as numerator over the cases that actually declare it,
and the process exits non-zero when a declared column fails, so this can gate a
merge instead of merely reporting.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cases_frozen import ALL_CASES, GROUPS, VERDICT_QUERIES  # noqa: E402
from gate import (  # noqa: E402
    CaseResult,
    CaseTruth,
    evaluate,
    evaluate_refs_readback,
    summarise,
)

TOP_K_FILES = 8


def _matching_chunk(
    chunks: list[dict[str, Any]], truth: CaseTruth
) -> dict[str, Any] | None:
    for item in chunks:
        name = str(item.get("qualified_name") or "")
        if any(spec.matches(name) for spec in truth.sections):
            return item
    return None


def run_case(root: str, truth: CaseTruth, *, disclosure: str) -> dict[str, Any]:
    from ace_lite.cli_app.orchestrator_factory import run_plan

    index = run_plan(
        root=root,
        repo="dsh-rust",
        skills_dir=str(Path(root) / "skills"),
        top_k_files=TOP_K_FILES,
        chunk_disclosure=disclosure,
        query=VERDICT_QUERIES[truth.case_id],
    )["index"]
    chunks = index.get("candidate_chunks", []) or []

    result = evaluate(
        truth=truth,
        candidate_files=index.get("candidate_files", []) or [],
        candidate_chunks=chunks,
        top_k_files=TOP_K_FILES,
    )
    payload = result.as_dict()
    payload["group"] = next(
        (name for name, cases in GROUPS.items() if truth in cases), "unknown"
    )
    payload["disclosure"] = disclosure
    payload["query"] = VERDICT_QUERIES[truth.case_id]
    payload["tokens_used"] = (index.get("chunk_metrics") or {}).get("chunk_budget_used")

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
        # refs is only useful if following the advertised range yields the
        # answer, so the readback verdict replaces the top-level one. Keeping
        # both raw (answer_visible False but missing_facts empty) would make the
        # row self-contradictory.
        payload["answer_visible"] = readback.answer_visible
        payload["missing_facts"] = list(readback.missing_facts)
        payload["answer_source"] = "refs_readback"

    return payload


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(
            "usage: run_gate.py <corpus-root> <output.json> <refs|snippet>",
            file=sys.stderr,
        )
        return 2
    root, out_path, disclosure = argv[1], Path(argv[2]), argv[3]

    rows = [run_case(root, truth, disclosure=disclosure) for truth in ALL_CASES]

    summary = summarise(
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
            for row in rows
        ]
    )

    report = {"disclosure": disclosure, "summary": summary, "rows": rows}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(
        f"{'case':34} {'grp':9} {'file':>5} {'sect':>5} {'sym':>5} {'ans':>5}  missing"
    )
    for row in rows:
        missing = ",".join(row["missing_facts"]) or "-"
        print(
            f"{row['case_id']:34} {row['group']:9} {str(row['file_hit']):>5} "
            f"{str(row['section_hit']):>5} {str(row['symbol_hit']):>5} "
            f"{str(row['answer_visible']):>5}  {missing}"
        )

    def fmt(hits: str, n: str) -> str:
        denominator = summary.get(n) or 0
        if not denominator:
            return "n/a"
        return f"{summary.get(hits, 0)}/{denominator}"

    print()
    print(f"disclosure={disclosure}  cases={summary['n_cases']}")
    print(f"  file    {fmt('file_hits', 'file_n')}")
    print(f"  section {fmt('section_hits', 'section_n')}")
    print(f"  symbol  {fmt('symbol_hits', 'symbol_n')}")
    print(f"  answer  {fmt('answer_visible', 'answer_n')}")
    print(f"  mrr@8   {summary['mrr']}")

    failed = [
        row
        for row in rows
        if not _passes(row)
    ]
    for row in failed:
        print(f"  FAIL {row['case_id']} ({row['group']})")
    return 0 if not failed else 1


def _passes(row: dict[str, Any]) -> bool:
    if not row["file_hit"]:
        return False
    if row["requires_section"] and not row["section_hit"]:
        return False
    if row["requires_symbol"] and not row["symbol_hit"]:
        return False
    if row["requires_answer"] and not row["answer_visible"]:
        return False
    return True


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
