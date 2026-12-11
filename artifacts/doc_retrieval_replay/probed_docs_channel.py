"""Break the circularity with a probe pass.

When `enabled=False` the docs collector returns zero sections, so "open the
channel when it has evidence" can never observe evidence -- the same circularity
that killed the R and S rounds.

The way out is to run the collector once in probe mode regardless of the route,
look at what it found, and then decide. This measures:

    arm A  default                  channel off, as today
    arm B  forced                   channel on for every query
    arm C  probed                   channel turned on only when the probe pass
                                    finds at least N sections whose top score
                                    clears a threshold

and reports the identical per-case reconciliation so the choice rests on which
cases move, not on totals.

Cost note: arm C pays for one extra section load per query. That is acceptable
only if it is not measured in seconds-per-query regression, which this does not
attempt to measure -- flag it before adopting.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

TOP_K = 8
COLUMNS = ("file_hit", "section_hit", "symbol_hit", "answer_visible")


def make_runner(root: str, *, mode: str, min_score: float, min_sections: int):
    import ace_lite.index_stage.docs_channel as dc
    from ace_lite.cli_app.orchestrator_factory import run_plan
    from cases_frozen import ALL_CASES, VERDICT_QUERIES
    from ace_lite.index_stage.terms import extract_terms
    from gate import evaluate

    original = dc.collect_docs_signals

    def patched(**kwargs: Any) -> Any:
        if kwargs.get("enabled"):
            return original(**kwargs)
        if mode != "probed":
            return original(**kwargs)

        # Probe pass: ask the collector what it *would* find.
        probe = original(**{**kwargs, "enabled": True})
        sections = int(probe.get("section_count") or 0) if isinstance(probe, dict) else 0
        evidence = (probe.get("evidence") or []) if isinstance(probe, dict) else []
        top = 0.0
        if evidence and isinstance(evidence[0], dict):
            try:
                top = float(evidence[0].get("score") or 0.0)
            except (TypeError, ValueError):
                top = 0.0
        if sections >= min_sections and top >= min_score:
            return probe
        return original(**kwargs)

    def run() -> dict[str, dict[str, Any]]:
        dc.collect_docs_signals = patched
        try:
            out: dict[str, dict[str, Any]] = {}
            for truth in ALL_CASES:
                query = VERDICT_QUERIES.get(truth.case_id, "")
                if not query:
                    continue
                kwargs: dict[str, Any] = (
                    {"retrieval_policy": "doc_intent"} if mode == "forced" else {}
                )
                index = run_plan(
                    root=root,
                    repo="dsh-rust",
                    skills_dir=str(Path(root) / "skills"),
                    top_k_files=TOP_K,
                    chunk_disclosure="refs",
                    query=query,
                    **kwargs,
                )["index"]
                result = evaluate(
                    truth=truth,
                    candidate_files=index.get("candidate_files", []) or [],
                    candidate_chunks=index.get("candidate_chunks", []) or [],
                    top_k_files=TOP_K,
                )
                row = result.as_dict()
                docs = index.get("docs") or {}
                row["docs_enabled"] = docs.get("enabled")
                out[truth.case_id] = row
            return out
        finally:
            dc.collect_docs_signals = original

    return run


def totals(rows: dict[str, dict[str, Any]]) -> dict[str, int]:
    return {col: sum(1 for r in rows.values() if r.get(col)) for col in COLUMNS}


def diff(base: dict[str, dict[str, Any]], other: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    changes = []
    for case_id in base:
        for col in COLUMNS:
            before = bool(base[case_id].get(col))
            after = bool(other[case_id].get(col))
            if before != after:
                changes.append(
                    {"case_id": case_id, "column": col, "before": before, "after": after}
                )
    return changes


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: probed_docs_channel.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    arms: dict[str, dict[str, dict[str, Any]]] = {}
    arms["default"] = make_runner(root, mode="default", min_score=0, min_sections=1)()
    arms["forced"] = make_runner(root, mode="forced", min_score=0, min_sections=1)()

    # Sweep the probe threshold; the shape of the curve matters more than one value.
    sweeps = (5.0, 10.0, 15.0, 20.0, 30.0)
    for threshold in sweeps:
        arms[f"probed@{threshold:g}"] = make_runner(
            root, mode="probed", min_score=threshold, min_sections=1
        )()

    base = arms["default"]
    summary = {
        name: {"totals": totals(rows), "changes": diff(base, rows)}
        for name, rows in arms.items()
    }
    report = {"summary": summary, "arms": arms}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"{'arm':14} {'file':>5} {'sect':>5} {'sym':>5} {'ans':>5}  {'gain':>4} {'loss':>4}")
    for name in ["default", "forced", *[f"probed@{t:g}" for t in sweeps]]:
        t = summary[name]["totals"]
        changes = summary[name]["changes"]
        gains = sum(1 for c in changes if c["after"])
        losses = sum(1 for c in changes if not c["after"])
        print(
            f"{name:14} {t['file_hit']:>5} {t['section_hit']:>5} "
            f"{t['symbol_hit']:>5} {t['answer_visible']:>5}  {gains:>4} {losses:>4}"
        )
    print()
    for name in [f"probed@{t:g}" for t in sweeps]:
        losses = [c for c in summary[name]["changes"] if not c["after"]]
        if losses:
            print(f"{name} losses: {[c['case_id'] for c in losses]}")
        else:
            print(f"{name} losses: none")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
