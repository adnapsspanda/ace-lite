"""Chinese retrieval benchmark v1: fixture, cases, baseline and gate.

The frozen English benchmark holds no Chinese query, which is how the Chinese
locator / concept / doc-sync defects stayed invisible. This suite pins the
Chinese benchmark that gives Chinese capability its own number:

  * the fixture repo is present and has the expected Chinese-annotated shape
  * cases.yaml holds 40 cases across 8 classes (5 each)
  * the runner repairs the summary and the baseline matches the checked-in one
  * the gate turns red when a per-class metric drops below baseline
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = REPO / "scripts"
BENCH_DIR = REPO / "benchmark" / "chinese_v1"
FIXTURE = BENCH_DIR / "fixture_repo"
CASES = BENCH_DIR / "cases.yaml"
BASELINE = BENCH_DIR / "baseline.json"

REPORT_ONLY = {"zh_english_only", "no_answer"}


def _load_runner():
    module_name = "run_chinese_benchmark_script"
    module_path = SCRIPTS_DIR / "run_chinese_benchmark.py"
    spec = importlib.util.spec_from_file_location(module_name, module_path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    spec.loader.exec_module(module)
    return module


def _cases() -> list[dict]:
    data = yaml.safe_load(CASES.read_text(encoding="utf-8"))
    return [c for c in data["cases"] if isinstance(c, dict)]


def test_fixture_repo_has_chinese_annotated_sources() -> None:
    assert (FIXTURE / "crates/domain/src/turn.rs").exists()
    text = (FIXTURE / "crates/domain/src/turn.rs").read_text(encoding="utf-8")
    assert "状态机" in text
    assert "TurnState" in text
    # noise skill exists on purpose; the benchmark measures whether it is
    # outranked, not whether it is absent.
    assert (FIXTURE / ".agents/skills/implement/SKILL.md").exists()


def test_cases_cover_eight_classes_five_each() -> None:
    cases = _cases()
    assert len(cases) == 40
    counts: dict[str, int] = {}
    for c in cases:
        counts[c["class"]] = counts.get(c["class"], 0) + 1
    assert len(counts) == 8, counts
    assert all(n == 5 for n in counts.values()), counts
    ids = [c["case_id"] for c in cases]
    assert len(ids) == len(set(ids)), "duplicate case_id"


def test_every_graded_case_declares_expected_paths_and_route() -> None:
    for c in _cases():
        if c.get("no_answer"):
            assert c.get("expected_route"), c["case_id"]
            continue
        assert c.get("expected_paths"), c["case_id"]
        assert c.get("expected_route"), c["case_id"]
        assert c.get("query"), c["case_id"]


def test_baseline_has_all_classes_and_report_only_classes() -> None:
    base = json.loads(BASELINE.read_text(encoding="utf-8"))
    classes = base["classes"]
    assert len(classes) == 8
    for cls, metrics in classes.items():
        assert metrics["n"] == 5, cls
        assert "hit@k" in metrics and "hit@1" in metrics and "mrr" in metrics
    assert set(classes) - REPORT_ONLY


def test_gate_turns_red_when_class_metric_drops_below_baseline() -> None:
    runner = _load_runner()
    base = json.loads(BASELINE.read_text(encoding="utf-8"))
    # A summary identical to baseline passes.
    passed = runner._gate(
        {"classes": base["classes"]},
        base,
    )
    assert passed == []
    # Lower zh_with_comment hit@k by one case (0.6 -> 0.4) -> gate fires.
    dropped = json.loads(json.dumps(base))
    dropped["classes"]["zh_with_comment"]["hit@k"] = 0.4
    failed = runner._gate({"classes": dropped["classes"]}, base)
    assert any("zh_with_comment.hit@k" in line for line in failed), failed
    # Report-only classes never gate.
    report_only = json.loads(json.dumps(base))
    report_only["classes"]["zh_english_only"]["hit@k"] = 0.0
    assert runner._gate({"classes": report_only["classes"]}, base) == []


def test_report_only_classes_are_excluded_from_gate() -> None:
    runner = _load_runner()
    assert runner.REPORT_ONLY_CLASSES == REPORT_ONLY


def test_runner_reports_gated_overall_without_report_only_classes() -> None:
    runner = _load_runner()
    rows = [
        {"case_id": "a", "class": "zh_with_comment", "query": "q", "route": "general",
         "route_ok": True, "hit_rank": 1, "hit": True, "no_answer": False, "top_k": 8, "candidates": []},
        {"case_id": "b", "class": "zh_english_only", "query": "q", "route": "general",
         "route_ok": True, "hit_rank": 0, "hit": False, "no_answer": False, "top_k": 8, "candidates": []},
    ]
    summary = runner._summarize(rows)
    assert summary["overall"]["n"] == 2
    assert summary["gated"]["n"] == 1
    assert summary["gated"]["hit@k"] == 1.0
