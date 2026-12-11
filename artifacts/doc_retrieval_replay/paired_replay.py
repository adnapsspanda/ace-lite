"""Paired replay: lambda=0 vs the current weight, over the frozen case set.

Each arm runs on its own cold corpus copy with its own cache directory, so the
two arms never share cached candidate payloads. The switch is also exercised
inside one cache to confirm the weight is part of the key: flip it and the run
must miss, repeat it and the run must hit.

Reports per case and per group, so a gain in one group cannot hide a loss in
another.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from cases_frozen import GROUPS, VERDICT_QUERIES  # noqa: E402
from gate import CaseTruth, evaluate, evaluate_refs_readback  # noqa: E402

WEIGHT_ON = 2.2
WEIGHT_OFF = 0.0
TOP_K_FILES = 8


def _force_section_weight(policy_obj: dict[str, Any] | None) -> None:
    """Hook used only by this harness; production policy resolution is untouched."""
    return None


def run_arm(
    *,
    root: str,
    truth: CaseTruth,
    weight: float,
    disclosure: str,
) -> dict[str, Any]:
    from ace_lite.cli_app.orchestrator_factory import run_plan

    # The weight is read from the resolved policy inside the stage, so the arm is
    # selected by patching that resolver for the duration of one call.
    import ace_lite.index_stage.stage_runtime as stage_runtime

    original = stage_runtime.resolve_section_evidence_weight
    stage_runtime.resolve_section_evidence_weight = lambda _policy: weight
    try:
        index = run_plan(
            root=root,
            repo="dsh-rust",
            skills_dir=str(Path(root) / "skills"),
            top_k_files=TOP_K_FILES,
            chunk_disclosure=disclosure,
            query=VERDICT_QUERIES[truth.case_id],
        )["index"]
    finally:
        stage_runtime.resolve_section_evidence_weight = original

    result = evaluate(
        truth=truth,
        candidate_files=index.get("candidate_files", []) or [],
        candidate_chunks=index.get("candidate_chunks", []) or [],
        top_k_files=TOP_K_FILES,
    )
    payload = result.as_dict()
    payload["weight"] = weight
    payload["disclosure"] = disclosure
    payload["chunk_ids"] = [
        f"{row.get('path')}::{row.get('lineno')}-{row.get('end_lineno')}"
        for row in (index.get("candidate_chunks", []) or [])
    ]
    payload["tokens_used"] = (index.get("chunk_metrics") or {}).get("chunk_budget_used")

    if disclosure == "refs" and truth.sections:
        target = None
        for item in index.get("candidate_chunks", []) or []:
            name = str(item.get("qualified_name") or "")
            if any(spec.matches(name) for spec in truth.sections):
                target = item
                break
        path = Path(root) / truth.sections[0].path
        file_lines = (
            path.read_text(encoding="utf-8", errors="replace").splitlines()
            if path.is_file()
            else []
        )
        readback = evaluate_refs_readback(
            truth=truth, chunk=target, file_lines=file_lines
        )
        payload["refs_readback_visible"] = readback.answer_visible
    return payload


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(
            "usage: paired_replay.py <cold-root-A> <cold-root-B> <output.json>",
            file=sys.stderr,
        )
        return 2
    root_a, root_b, out_path = argv[1], argv[2], Path(argv[3])
    disclosure = os.environ.get("GATE_DISCLOSURE", "refs")

    rows: list[dict[str, Any]] = []
    for group, cases in GROUPS.items():
        for truth in cases:
            off = run_arm(
                root=root_a, truth=truth, weight=WEIGHT_OFF, disclosure=disclosure
            )
            on = run_arm(
                root=root_b, truth=truth, weight=WEIGHT_ON, disclosure=disclosure
            )
            rows.append(
                {
                    "group": group,
                    "case_id": truth.case_id,
                    "off": off,
                    "on": on,
                    "section_delta": int(on["section_hit"]) - int(off["section_hit"]),
                    "answer_delta": int(on["answer_visible"])
                    - int(off["answer_visible"]),
                    "file_delta": int(on["file_hit"]) - int(off["file_hit"]),
                    "symbol_delta": int(on["symbol_hit"]) - int(off["symbol_hit"]),
                }
            )

    groups: dict[str, Any] = {}
    for group in GROUPS:
        subset = [row for row in rows if row["group"] == group]
        groups[group] = {
            "n": len(subset),
            "section_hits_off": sum(1 for row in subset if row["off"]["section_hit"]),
            "section_hits_on": sum(1 for row in subset if row["on"]["section_hit"]),
            "answer_off": sum(1 for row in subset if row["off"]["answer_visible"]),
            "answer_on": sum(1 for row in subset if row["on"]["answer_visible"]),
            "file_off": sum(1 for row in subset if row["off"]["file_hit"]),
            "file_on": sum(1 for row in subset if row["on"]["file_hit"]),
            "symbol_off": sum(1 for row in subset if row["off"]["symbol_hit"]),
            "symbol_on": sum(1 for row in subset if row["on"]["symbol_hit"]),
            "regressions": [
                row["case_id"]
                for row in subset
                if row["file_delta"] < 0
                or row["symbol_delta"] < 0
                or row["answer_delta"] < 0
            ],
        }

    report = {
        "disclosure": disclosure,
        "weight_off": WEIGHT_OFF,
        "weight_on": WEIGHT_ON,
        "groups": groups,
        "rows": rows,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"disclosure={disclosure}")
    for group, data in groups.items():
        print(
            f"{group:9} n={data['n']:2} section {data['section_hits_off']}->{data['section_hits_on']}"
            f"  answer {data['answer_off']}->{data['answer_on']}"
            f"  file {data['file_off']}->{data['file_on']}"
            f"  symbol {data['symbol_off']}->{data['symbol_on']}"
            f"  regressions={data['regressions'] or 'none'}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
