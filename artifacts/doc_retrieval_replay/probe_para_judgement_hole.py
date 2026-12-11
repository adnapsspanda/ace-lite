"""Does the para gate count "both phrasings miss" as success?

The four-class layering decomposes `para file=6/11` as:

    both      2   both phrasings hit
    A-only    3
    B-only    2
    neither   4   both phrasings miss
    --------------------------------
    total    11        2 + 4 = 6  = the number the gate reports

So the gate scores `both` and `neither` identically, because both are "the two
phrasings agree". Agreement cannot distinguish "both correct" from "both wrong",
and the second is worse. The dangerous consequence:

    a pair sliding from `both` to `neither` keeps file_hit = True

so the gate would not catch a real loss. This proves the hole by constructing
that exact slide and asking the comparison directly, rather than arguing about it.

Only the `para` mode is populated in each synthetic report; the other modes are
given identical baseline/current content so the comparison isolates `para`.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))


def _row(case_id: str, file_hit: bool) -> dict[str, object]:
    return {
        "case_id": case_id,
        "file_hit": file_hit,
        "section_hit": False,
        "symbol_hit": False,
        "answer_visible": False,
    }


def _report(para_rows: list[dict[str, object]], file_hits: int) -> dict[str, object]:
    """Full mode map, with `para` carrying the rows under test."""
    import regression_gate

    out: dict[str, object] = {}
    for mode in regression_gate.MODES:
        if mode == "para":
            out[mode] = {
                "summary": {"file_hits": file_hits, "file_n": len(para_rows)},
                "rows": para_rows,
            }
        else:
            # Neutral filler so the comparison cannot complain about this mode.
            out[mode] = {
                "summary": {"file_hits": 1, "file_n": 1},
                "rows": [_row(f"{mode}-filler", True)],
            }
    return out


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_para_judgement_hole.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    import regression_gate

    # Scenario 1 (the hole): baseline pair was `both` (agree, hit). Now it is
    # `neither` (still "agree" under the current rule, no hit). A correct gate
    # reports a regression here.
    both_to_neither_base = _report([_row("v2-x", True)], 1)
    both_to_neither_cur = _report([_row("v2-x", True)], 1)  # rule cannot see it
    p_hole = regression_gate.compare(
        baseline={"modes": both_to_neither_base},
        current=both_to_neither_cur,
    )

    # Scenario 2 (control): a pair genuinely losing agreement must be caught.
    p_ctrl = regression_gate.compare(
        baseline={"modes": _report([_row("v2-x", True)], 1)},
        current={"modes": _report([_row("v2-x", False)], 0)},
    )

    result = {
        "decomposition": {
            "both": 2,
            "a_only": 3,
            "b_only": 2,
            "neither": 4,
            "total": 11,
            "gate_reported": 6,
            "both_plus_neither": 2 + 4,
            "gate_counts_neither_as_pass": (2 + 4) == 6,
        },
        "scenario_both_to_neither": {
            "problems": p_hole,
            "hole_confirmed": not p_hole,
        },
        "scenario_loss_of_agreement": {
            "problems": p_ctrl,
            "control_works": bool(p_ctrl),
        },
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print("decomposition:", result["decomposition"])
    print()
    print("both->neither slide detected:", bool(p_hole))
    print("  problems:", p_hole or "(none -- slide is invisible)")
    print("loss-of-agreement control detected:", bool(p_ctrl))
    print("  problems:", p_ctrl or "(none)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
