#!/usr/bin/env python
"""Run the Chinese retrieval benchmark v1 against a fixture repository.

Why this exists: the frozen English benchmark has no Chinese query, so a
Chinese-side regression (locator routing, concept bridging, doc-sync boost)
was invisible to every gate until a user reported it. This runner gives the
Chinese capability its own number.

Usage:
    python scripts/run_chinese_benchmark.py \
        --root benchmark/chinese_v1/fixture_repo \
        --cases benchmark/chinese_v1/cases.yaml \
        --output artifacts/benchmark/chinese_v1/summary.json

Exit code is non-zero when the run is below the frozen baseline in
`benchmark/chinese_v1/baseline.json` (unless --no-gate).
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import yaml

from ace_lite.plan_quick import build_plan_quick

LANGUAGES = "rust,markdown,python,go,typescript"
DEFAULT_TOP_K = 8
DEFAULT_BASELINE = Path("benchmark/chinese_v1/baseline.json")
# Classes that are reported but never gated: zh_english_only is the
# "no lexical bridge exists" ceiling; no_answer is graded as false-locate
# rather than a hit.
REPORT_ONLY_CLASSES = frozenset({"zh_english_only", "no_answer"})
# no_answer cases carry no expected path, so "hit" is always false by
# construction; the class is presence-check only (route accuracy).
# zh_english_only measures the "no lexical bridge exists" ceiling.



def _load_cases(path: Path) -> list[dict[str, Any]]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    cases = data.get("cases") if isinstance(data, dict) else data
    if not isinstance(cases, list):
        raise SystemExit(f"no cases in {path}")
    return [c for c in cases if isinstance(c, dict)]


def _candidates(result: dict[str, Any]) -> list[str]:
    rows = result.get("candidate_files") or []
    out: list[str] = []
    for row in rows:
        if isinstance(row, dict):
            out.append(str(row.get("path") or ""))
        else:
            out.append(str(row))
    return [p for p in out if p]


def _hit_rank(paths: list[str], expected: list[str], top_k: int) -> int:
    wanted = set(expected)
    for i, p in enumerate(paths[:top_k]):
        if p in wanted:
            return i + 1
    return 0


def _evaluate(case: dict[str, Any], result: dict[str, Any], top_k: int) -> dict[str, Any]:
    paths = _candidates(result)
    hit_rank = _hit_rank(paths, case.get("expected_paths") or [], top_k)
    route = str(result.get("retrieval_policy_profile") or "")
    expected_route = str(case.get("expected_route") or "")
    route_ok = route == expected_route if expected_route else None
    # no_answer: a "hit" means a false locate; graded as miss, not hit.
    is_no_answer = bool(case.get("no_answer"))
    hit = False if is_no_answer else hit_rank > 0
    return {
        "case_id": str(case.get("case_id") or ""),
        "class": str(case.get("class") or ""),
        "query": str(case.get("query") or ""),
        "route": route,
        "route_ok": route_ok,
        "hit_rank": hit_rank,
        "hit": hit,
        "no_answer": is_no_answer,
        "top_k": top_k,
        "candidates": paths[:top_k],
    }


def _metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    total = len(rows)
    hits = sum(1 for r in rows if r["hit"])
    top1 = sum(1 for r in rows if r["hit"] and r["hit_rank"] == 1)
    route_checked = [r for r in rows if r["route_ok"] is not None]
    route_ok = sum(1 for r in route_checked if r["route_ok"])
    reciprocal = sum(1.0 / r["hit_rank"] for r in rows if r["hit_rank"] > 0)
    return {
        "n": total,
        "hit@k": round(hits / total, 6) if total else 0.0,
        "hit@1": round(top1 / total, 6) if total else 0.0,
        "mrr": round(reciprocal / total, 6) if total else 0.0,
        "route_accuracy": round(route_ok / len(route_checked), 6) if route_checked else None,
    }


def _summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    by_class: dict[str, list[dict[str, Any]]] = {}
    for row in rows:
        by_class.setdefault(row["class"], []).append(row)
    classes = {cls: _metrics(items) for cls, items in sorted(by_class.items())}
    gated = [r for r in rows if r["class"] not in REPORT_ONLY_CLASSES]
    return {
        "overall": _metrics(rows),
        "gated": _metrics(gated),
        "classes": classes,
    }


def _gate(summary: dict[str, Any], baseline: dict[str, Any]) -> list[str]:
    failed: list[str] = []
    base_classes = baseline.get("classes") or {}
    for cls, metrics in (summary.get("classes") or {}).items():
        if cls in REPORT_ONLY_CLASSES:
            continue
        base = base_classes.get(cls)
        if not isinstance(base, dict):
            continue
        for metric in ("hit@k", "hit@1", "mrr"):
            cur = float(metrics.get(metric) or 0.0)
            ref = float(base.get(metric) or 0.0)
            if cur + 1e-9 < ref:
                failed.append(f"{cls}.{metric}: {cur:.4f} < baseline {ref:.4f}")
        cur_route = metrics.get("route_accuracy")
        ref_route = base.get("route_accuracy")
        if (
            cur_route is not None
            and ref_route is not None
            and float(cur_route) + 1e-9 < float(ref_route)
        ):
            failed.append(
                f"{cls}.route_accuracy: {float(cur_route):.4f} < baseline {float(ref_route):.4f}"
            )
    return failed


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", default="benchmark/chinese_v1/fixture_repo")
    parser.add_argument("--cases", default="benchmark/chinese_v1/cases.yaml")
    parser.add_argument("--output", default="artifacts/benchmark/chinese_v1/summary.json")
    parser.add_argument("--baseline", default=str(DEFAULT_BASELINE))
    parser.add_argument("--top-k", type=int, default=DEFAULT_TOP_K)
    parser.add_argument("--no-gate", action="store_true")
    parser.add_argument(
        "--keep-index-cache",
        action="store_true",
        help="Reuse context-map/index.json under --root (default: rebuild).",
    )
    args = parser.parse_args(argv)

    cases = _load_cases(Path(args.cases))
    root = Path(args.root)
    # The fixture repository carries a context-map/index.json that is
    # gitignored; a stale one silently hides newly indexed fields (comments),
    # so drop it by default and rebuild from source every run.
    if not args.keep_index_cache:
        stale = root / "context-map" / "index.json"
        if stale.exists():
            stale.unlink()
    rows: list[dict[str, Any]] = []
    for case in cases:
        query = str(case.get("query") or "")
        result = build_plan_quick(
            query=query,
            root=root,
            languages=LANGUAGES,
            top_k_files=args.top_k,
            repomap_top_k=24,
        )
        rows.append(_evaluate(case, result, args.top_k))

    summary = _summarize(rows)
    summary["rows"] = rows
    summary["top_k"] = args.top_k
    summary["cases"] = str(args.cases)
    summary["root"] = str(root)

    output = Path(args.output)
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"chinese_v1: n={summary['overall']['n']} "
          f"hit@k={summary['overall']['hit@k']:.3f} "
          f"hit@1={summary['overall']['hit@1']:.3f} "
          f"mrr={summary['overall']['mrr']:.3f} "
          f"route={summary['overall']['route_accuracy']}")
    for cls, metrics in summary["classes"].items():
        print(f"  {cls:22} n={metrics['n']:2} hit@k={metrics['hit@k']:.3f} "
              f"hit@1={metrics['hit@1']:.3f} mrr={metrics['mrr']:.3f} "
              f"route={metrics['route_accuracy']}")
    print(f"summary -> {output}")

    if args.no_gate:
        return 0
    baseline_path = Path(args.baseline)
    if not baseline_path.exists():
        print(f"note: no baseline at {baseline_path} (first run); skipping gate")
        return 0
    baseline = json.loads(baseline_path.read_text(encoding="utf-8"))
    failed = _gate(summary, baseline)
    if failed:
        print("GATE FAILED:")
        for line in failed:
            print(f"  - {line}")
        return 1
    print("GATE PASSED")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
