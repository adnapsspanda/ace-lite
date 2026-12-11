"""The paraphrase holdout has a gate, and the gate can actually fail.

`cases_v2.py` has carried 11 paraphrase pairs since M1: each asks the same
question two ways, so "learned the wording instead of the concept" shows up as a
gap between the phrasings. M1 even recorded routing instability as a hard
requirement for M3's predicate work -- but it never became a gate, and nothing
read those pairs for four rounds.

Measured when the gate was added:

    routing level  2/11 unstable
    file level     5/11 disagree   (3 lose the hit when rephrased, 2 gain one)
    agreeing on both: 6/11

So the set was doing its job as a probe with no gate reading it. These tests pin
the two things that make the gate worth having:

  1. The runner reports per-pair consistency, not a score to maximise. A pair that
     loses its hit on rephrasing must be visible as an individual failure.
  2. A baseline that claims more agreement than the build delivers must fail the
     comparison. A gate that has never been seen to fail is not a gate.

The second test is the important one: it constructs the regression on purpose and
asserts the comparison catches it, without needing to degrade the real engine.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

ARTIFACTS = Path(__file__).resolve().parents[2] / "artifacts" / "doc_retrieval_replay"
sys.path.insert(0, str(ARTIFACTS))


def test_paraphrase_case_set_is_loaded_and_has_pairs() -> None:
    from cases_v2 import PARAPHRASE_QUERIES, V2_CASES

    assert len(V2_CASES) == len(PARAPHRASE_QUERIES)
    for case in V2_CASES:
        assert case.case_id in PARAPHRASE_QUERIES, case.case_id
        a, b = PARAPHRASE_QUERIES[case.case_id]
        assert a and b
        assert a != b, f"{case.case_id}: both phrasings are identical"


def test_para_is_a_gate_mode() -> None:
    """The mode has to be registered, or the holder runs nothing."""
    import regression_gate

    assert "para" in regression_gate.MODES


def test_compare_flags_a_pair_that_lost_agreement() -> None:
    """A baseline claiming agreement the build does not deliver must fail.

    This builds both reports by hand so the assertion is about the comparison
    logic, not about the engine's current state.
    """
    import regression_gate

    baseline = {
        "modes": {
            mode: {
                "summary": {"file_hits": 1, "file_n": 1},
                "rows": [{"case_id": "v2-x", "file_hit": True, "section_hit": False,
                          "symbol_hit": False, "answer_visible": False}],
            }
            for mode in regression_gate.MODES
        }
    }
    current = {
        mode: {
            "summary": {"file_hits": 0, "file_n": 1},
            "rows": [{"case_id": "v2-x", "file_hit": False, "section_hit": False,
                      "symbol_hit": False, "answer_visible": False}],
        }
        for mode in regression_gate.MODES
    }

    problems = regression_gate.compare(baseline=baseline, current=current)
    assert any("v2-x" in p and "lost file_hit" in p for p in problems), problems
    assert any("file_hits regressed 1 -> 0" in p for p in problems), problems


def test_compare_passes_when_phrasings_still_agree() -> None:
    """The mirror case: identical reports must produce no problems."""
    import regression_gate

    rows = [{"case_id": "v2-x", "file_hit": True, "section_hit": False,
             "symbol_hit": False, "answer_visible": False}]
    report = {
        mode: {"summary": {"file_hits": 1, "file_n": 1}, "rows": rows}
        for mode in regression_gate.MODES
    }
    assert regression_gate.compare(baseline={"modes": report}, current=report) == []


def test_baseline_records_the_paraphrase_mode() -> None:
    """The checked-in baseline must carry para, or the gate reports it missing."""
    baseline = json.loads(
        (ARTIFACTS / "regression_baseline.json").read_text(encoding="utf-8")
    )
    assert "para" in baseline["modes"]
    summary = baseline["modes"]["para"]["summary"]
    assert summary["file_n"] > 0
    # Guard against a baseline calibrated to zero, which could never fail. For
    # `para` the judged column is "both phrasings delivered", so a totally broken
    # engine would show 0 here; requiring >0 keeps that from passing silently.
    assert summary["file_hits"] > 0
    assert len(baseline["modes"]["para"]["rows"]) == summary["file_n"]


def test_neither_is_not_counted_as_success() -> None:
    """`both` and `neither` must not score the same.

    The first version judged a pair on agreement alone, so "both phrasings hit"
    and "both phrasings missed" both counted as passing -- 2 both + 4 neither
    added up to the reported 6/11. The judged column is now "both delivered".
    """
    from cases_v2 import PARAPHRASE_QUERIES  # noqa: F401
    import run_paraphrase_cases as rpc  # noqa: F401

    # The four classes must exist as distinct labels in the runner's output.
    source = Path(rpc.__file__).read_text(encoding="utf-8")
    for label in ('"both"', '"a_only"', '"b_only"', '"neither"'):
        assert label in source, label
    # The judged column must be tied to `both`, not to agreement.
    assert 'row["file_hit"] = row["class"] == "both"' in source


def test_layering_is_emitted_in_the_summary() -> None:
    """The gate output must carry the decomposition, or `neither` hides again."""
    baseline = json.loads(
        (ARTIFACTS / "regression_baseline.json").read_text(encoding="utf-8")
    )
    summary = baseline["modes"]["para"]["summary"]
    for key in ("para_both", "para_a_only", "para_b_only", "para_neither"):
        assert key in summary, key
    total = (
        summary["para_both"]
        + summary["para_a_only"]
        + summary["para_b_only"]
        + summary["para_neither"]
    )
    assert total == summary["file_n"]
    # The judged column must equal `both`, never `both + neither`.
    assert summary["file_hits"] == summary["para_both"]


def test_both_shrinking_is_a_regression() -> None:
    """A pair sliding from both-delivered to neither must fail the gate."""
    import regression_gate

    def report(both: int, neither: int, hits: int) -> dict[str, object]:
        out: dict[str, object] = {}
        for mode in regression_gate.MODES:
            if mode == "para":
                rows = [
                    {"case_id": f"c{i}", "file_hit": i < both, "section_hit": False,
                     "symbol_hit": False, "answer_visible": False}
                    for i in range(both + neither)
                ]
                out[mode] = {
                    "summary": {
                        "file_hits": hits, "file_n": both + neither,
                        "para_both": both, "para_a_only": 0,
                        "para_b_only": 0, "para_neither": neither,
                    },
                    "rows": rows,
                }
            else:
                out[mode] = {
                    "summary": {"file_hits": 1, "file_n": 1},
                    "rows": [{"case_id": "f", "file_hit": True, "section_hit": False,
                              "symbol_hit": False, "answer_visible": False}],
                }
        return out

    problems = regression_gate.compare(
        baseline={"modes": report(both=3, neither=0, hits=3)},
        current=report(both=1, neither=2, hits=1),
    )
    assert any("para_both shrank 3 -> 1" in p for p in problems), problems
    assert any("para_neither grew 0 -> 2" in p for p in problems), problems


def test_neither_growing_alone_is_a_regression() -> None:
    """Even if file_hits is unchanged, `neither` growing must be caught."""
    import regression_gate

    def report(both: int, neither: int, hits: int) -> dict[str, object]:
        out: dict[str, object] = {}
        for mode in regression_gate.MODES:
            if mode == "para":
                out[mode] = {
                    "summary": {
                        "file_hits": hits, "file_n": both + neither,
                        "para_both": both, "para_a_only": 0,
                        "para_b_only": 0, "para_neither": neither,
                    },
                    "rows": [],
                }
            else:
                out[mode] = {
                    "summary": {"file_hits": 1, "file_n": 1},
                    "rows": [{"case_id": "f", "file_hit": True, "section_hit": False,
                              "symbol_hit": False, "answer_visible": False}],
                }
        return out

    problems = regression_gate.compare(
        baseline={"modes": report(both=2, neither=3, hits=2)},
        current=report(both=2, neither=4, hits=2),
    )
    assert any("para_neither grew 3 -> 4" in p for p in problems), problems
