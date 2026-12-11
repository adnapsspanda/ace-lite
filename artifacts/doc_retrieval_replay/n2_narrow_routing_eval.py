"""N2: does the narrow predicate actually pay off on the public entry?

The blast-radius measurement says only `doc-lib-rs-rules` would change channel.
That is necessary but not sufficient: the case must also reach the file window
and deliver its section, and no other case may regress.

This applies the predicate as a temporary policy override (no production code
change), runs the full frozen set, and compares column by column.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

TOP_K_FILES = 8
NORMATIVE = ("rules", "rule", "convention", "standard", "规范", "规则", "约定")
PATH_LIKE = re.compile(r"\b[\w./-]+\.(rs|py|ts|go|sh|ps1|md|toml)\b")


def wants_docs(query: str) -> bool:
    lowered = query.lower()
    return any(t in lowered for t in NORMATIVE) and bool(PATH_LIKE.search(lowered))


def run_case(root: str, truth: Any, query: str, *, force: bool) -> dict[str, Any]:
    from ace_lite.cli_app.orchestrator_factory import run_plan
    from gate import evaluate

    kwargs: dict[str, Any] = {}
    if force and wants_docs(query):
        kwargs["retrieval_policy"] = "doc_intent"

    index = run_plan(
        root=root,
        repo="dsh-rust",
        skills_dir=str(Path(root) / "skills"),
        top_k_files=TOP_K_FILES,
        chunk_disclosure="refs",
        query=query,
        **kwargs,
    )["index"]
    chunks = index.get("candidate_chunks", []) or []
    result = evaluate(
        truth=truth,
        candidate_files=index.get("candidate_files", []) or [],
        candidate_chunks=chunks,
        top_k_files=TOP_K_FILES,
    )
    payload = result.as_dict()
    payload["forced"] = bool(kwargs)
    return payload


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: n2_narrow_routing_eval.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    from cases_frozen import ALL_CASES, VERDICT_QUERIES

    rows = []
    for truth in ALL_CASES:
        query = VERDICT_QUERIES.get(truth.case_id, "")
        if not query:
            continue
        base = run_case(root, truth, query, force=False)
        cand = run_case(root, truth, query, force=True)
        rows.append(
            {
                "case_id": truth.case_id,
                "query": query,
                "forced": cand["forced"],
                "base": base,
                "cand": cand,
            }
        )

    def total(key: str, side: str) -> int:
        return sum(1 for r in rows if r[side].get(key))

    summary = {
        "base": {k: total(k, "base") for k in ("file_hit", "section_hit", "symbol_hit", "answer_visible")},
        "cand": {k: total(k, "cand") for k in ("file_hit", "section_hit", "symbol_hit", "answer_visible")},
        "regressions": [
            f"{r['case_id']}:{k}"
            for r in rows
            for k in ("file_hit", "section_hit", "symbol_hit", "answer_visible")
            if r["base"].get(k) and not r["cand"].get(k)
        ],
        "gains": [
            f"{r['case_id']}:{k}"
            for r in rows
            for k in ("file_hit", "section_hit", "symbol_hit", "answer_visible")
            if not r["base"].get(k) and r["cand"].get(k)
        ],
    }

    report = {"summary": summary, "rows": rows}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    for side in ("base", "cand"):
        s = summary[side]
        print(
            f"{side:5} file={s['file_hit']:2} section={s['section_hit']:2} "
            f"symbol={s['symbol_hit']:2} answer={s['answer_visible']:2}"
        )
    print(f"\ngains      : {summary['gains'] or 'none'}")
    print(f"regressions: {summary['regressions'] or 'none'}")
    for r in rows:
        if r["forced"]:
            print(
                f"\nforced case {r['case_id']}: "
                f"file {r['base']['file_hit']}->{r['cand']['file_hit']} "
                f"section {r['base']['section_hit']}->{r['cand']['section_hit']}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
