#!/usr/bin/env python3
"""Before/after dev comparison for the P0 evidence-window fix.

The "before" arm reproduces the blind-rev8 failure: the first ten lines of the
top three candidates, independent of the byte budget.  The "after" arm uses
``ace_lite.evidence_window.build_evidence_block`` on the same ranking.

Only public development cases from ``benchmark/p0_evidence_anchor_dev/cases.yaml``
are read.  The script never touches holdout prompts or reviews.

Usage:
    python scripts/run_p0_evidence_anchor_dev.py --root .
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from pathlib import Path
from typing import Any

import yaml

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from ace_lite.evidence_window import build_evidence_block  # noqa: E402
from ace_lite.plan_quick import build_plan_quick  # noqa: E402

DEFAULT_CASES = REPO_ROOT / "benchmark" / "p0_evidence_anchor_dev" / "cases.yaml"
DEFAULT_OUT = REPO_ROOT / "artifacts" / "p0_evidence_anchor"


def _read_lines(path: Path) -> list[str]:
    try:
        return path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []


def _old_header_block(root: Path, candidates: list[str], budget: int, lines_per_file: int = 10) -> dict[str, Any]:
    """Exact blind-rev8 behaviour: first 10 lines of the first three files."""

    blocks: list[str] = []
    rows: list[dict[str, Any]] = []
    for rel in candidates[:3]:
        lines = _read_lines(root / rel)
        if not lines:
            continue
        chunk = "\n".join(lines[:lines_per_file])
        block = f"{rel}:1\n{chunk}"
        encoded = block.encode("utf-8")
        if sum(len(item.encode("utf-8")) + 1 for item in blocks) + len(encoded) > budget:
            break
        blocks.append(block)
        rows.append(
            {
                "path": rel,
                "start_line": 1,
                "end_line": min(len(lines), lines_per_file),
                "anchor": "",
                "anchor_line": 0,
            }
        )
    block = "\n".join(blocks)
    return {
        "block": block,
        "bytes_used": len(block.encode("utf-8")),
        "files": rows,
        "anchor_line_histogram": {"1-10": len(rows), "11-50": 0, "51-200": 0, ">200": 0, "no-anchor": 0},
    }


def _hit_rate(rows: list[dict[str, Any]], key: str) -> float:
    return round(sum(1 for row in rows if row[key]) / len(rows), 4) if rows else 0.0


def _median(values: list[float]) -> float:
    return round(statistics.median(values), 3) if values else 0.0


def _run_case(
    *,
    root: Path,
    case: dict[str, Any],
    budgets: list[int],
    top_k: int,
    repeats: int,
) -> list[dict[str, Any]]:
    query = str(case["query"])
    expected = {str(item) for item in case.get("expected_paths", [])}
    anchors = [str(item) for item in case.get("anchors", [])]

    started = time.perf_counter()
    plan = build_plan_quick(
        query=query,
        root=str(root),
        languages="rust,markdown,python,go,typescript",
        top_k_files=max(top_k, 12),
        index_cache_path=str(root / "context-map" / "index.json"),
        index_incremental=True,
        include_rows=True,
    )
    ranking_ms = round((time.perf_counter() - started) * 1000, 3)
    candidates = [str(item) for item in plan.get("candidate_files", [])]
    top3 = bool(expected & set(candidates[:3]))
    top5 = bool(expected & set(candidates[:5]))

    out: list[dict[str, Any]] = []
    for budget in budgets:
        before = _old_header_block(root, candidates, budget)
        after_times: list[float] = []
        after: dict[str, Any] | None = None
        for _ in range(max(1, repeats)):
            tick = time.perf_counter()
            after = build_evidence_block(
                root=root,
                candidate_files=candidates,
                question=query,
                max_block_bytes=budget,
                max_files=0,
                windows_per_file=8,
                context_windows_per_file=8,
            )
            after_times.append((time.perf_counter() - tick) * 1000)
        assert after is not None

        before_anchor_hits = [
            anchor for anchor in anchors if anchor.lower() in before["block"].lower()
        ]
        after_anchor_hits = [
            anchor for anchor in anchors if anchor.lower() in after["block"].lower()
        ]
        after_path_hits = [
            path for path in expected if path in {row["path"] for row in after["files"]}
        ]
        before_path_hits = [
            path for path in expected if path in {row["path"] for row in before["files"]}
        ]
        anchor_lines = [int(row["anchor_line"]) for row in after["files"] if int(row["anchor_line"]) > 0]
        evidence_paths = list(dict.fromkeys(row["path"] for row in after["files"]))
        necessary_paths = list(after.get("necessary_paths", []))
        missing_necessary = [path for path in necessary_paths if path not in evidence_paths]
        window_starts = [f"{row['path']}:{row['start_line']}" for row in after["files"]]

        out.append(
            {
                "case_id": case["id"],
                "budget": budget,
                "ranking_ms": ranking_ms,
                "top3_impl_hit": top3,
                "top5_impl_hit": top5,
                "candidate_files": candidates[:top_k],
                "before": {
                    "bytes": before["bytes_used"],
                    "anchor_hits": before_anchor_hits,
                    "expected_paths_in_evidence": before_path_hits,
                    "anchor_line_histogram": before["anchor_line_histogram"],
                    "latency_ms": 0.0,
                },
                "after": {
                    "bytes": after["bytes_used"],
                    "used_ratio": after["used_ratio"],
                    "anchor_hits": after_anchor_hits,
                    "expected_paths_in_evidence": after_path_hits,
                    "anchor_line_histogram": after["anchor_line_histogram"],
                    "anchor_line_median": _median([float(item) for item in anchor_lines]),
                    "window_count": after["window_count"],
                    "true_anchor_windows": after["true_anchor_windows"],
                    "term_fallback_windows": after["term_fallback_windows"],
                    "true_anchor_bytes": after["true_anchor_bytes"],
                    "term_fallback_bytes": after["term_fallback_bytes"],
                    "necessary_paths": necessary_paths,
                    "missing_necessary": missing_necessary,
                    "evidence_paths": evidence_paths,
                    "window_starts": window_starts,
                    "latency_ms": _median(after_times),
                },
            }
        )
    return out


def _markdown(rows: list[dict[str, Any]]) -> str:
    lines = [
        "# P0 evidence-window dev comparison",
        "",
        "Public development cases only (`benchmark/p0_evidence_anchor_dev/cases.yaml`);",
        "no holdout prompts or reviews were read.",
        "",
        "## Ranking and bytes",
        "",
        "| case | budget | Top3 | Top5 | before bytes | after bytes | after used | before anchor hit | after anchor hit |",
        "|---|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for row in rows:
        before, after = row["before"], row["after"]
        lines.append(
            "| {case} | {budget} | {top3} | {top5} | {bb} | {ab} | {ratio:.2%} | {bh} | {ah} |".format(
                case=row["case_id"],
                budget=row["budget"],
                top3="yes" if row["top3_impl_hit"] else "no",
                top5="yes" if row["top5_impl_hit"] else "no",
                bb=before["bytes"],
                ab=after["bytes"],
                ratio=after["used_ratio"],
                bh=", ".join(before["anchor_hits"]) or "-",
                ah=", ".join(after["anchor_hits"]) or "-",
            )
        )

    lines.extend(
        [
            "",
            "## Necessary files and window anchors",
            "",
            "| case | budget | necessary files | missing necessary | evidence files | window starts |",
            "|---|---:|---|---|---|---|",
        ]
    )
    for row in rows:
        after = row["after"]
        lines.append(
            "| {case} | {budget} | {necessary} | {missing} | {evidence} | {starts} |".format(
                case=row["case_id"],
                budget=row["budget"],
                necessary=", ".join(after["necessary_paths"]) or "-",
                missing=", ".join(after["missing_necessary"]) or "-",
                evidence=", ".join(after["evidence_paths"]) or "-",
                starts=", ".join(after["window_starts"]) or "-",
            )
        )

    lines.extend(
        [
            "",
            "## Anchor distribution and latency",
            "",
            "| case | budget | before 1-10 | after 1-10 | after 11-50 | after 51-200 | after >200 | anchor line median | rank ms | evidence ms |",
            "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for row in rows:
        before, after = row["before"], row["after"]
        hist = after["anchor_line_histogram"]
        lines.append(
            "| {case} | {budget} | {b10} | {a10} | {a50} | {a200} | {a200p} | {median} | {rank} | {ev} |".format(
                case=row["case_id"],
                budget=row["budget"],
                b10=before["anchor_line_histogram"].get("1-10", 0),
                a10=hist.get("1-10", 0),
                a50=hist.get("11-50", 0),
                a200=hist.get("51-200", 0),
                a200p=hist.get(">200", 0),
                median=after["anchor_line_median"],
                rank=row["ranking_ms"],
                ev=after["latency_ms"],
            )
        )

    lines.extend(
        [
            "",
            "## True anchors vs term fallback",
            "",
            "`term fallback` rows have no visible question-symbol anchor; they are",
            "reported separately and are not counted as anchor hits.",
            "",
            "| case | budget | true windows | fallback windows | true bytes | fallback bytes |",
            "|---|---:|---:|---:|---:|---:|",
        ]
    )
    for row in rows:
        after = row["after"]
        lines.append(
            "| {case} | {budget} | {tw} | {fw} | {tb} | {fb} |".format(
                case=row["case_id"],
                budget=row["budget"],
                tw=after["true_anchor_windows"],
                fw=after["term_fallback_windows"],
                tb=after["true_anchor_bytes"],
                fb=after["term_fallback_bytes"],
            )
        )

    by_budget: dict[int, list[dict[str, Any]]] = {}
    for row in rows:
        by_budget.setdefault(row["budget"], []).append(row)
    lines.extend(
        [
            "",
            "## Aggregate",
            "",
            "| budget | cases | Top3 | Top5 | before bytes | after bytes | after used | before head windows | after head windows | true windows | fallback windows | true bytes | fallback bytes |",
            "|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|",
        ]
    )
    for budget, items in sorted(by_budget.items()):
        lines.append(
            "| {budget} | {n} | {top3:.2%} | {top5:.2%} | {bb:.0f} | {ab:.0f} | {ratio:.2%} | {bhead} | {ahead} | {tw} | {fw} | {tb} | {fb} |".format(
                budget=budget,
                n=len(items),
                top3=_hit_rate(items, "top3_impl_hit"),
                top5=_hit_rate(items, "top5_impl_hit"),
                bb=statistics.mean(item["before"]["bytes"] for item in items),
                ab=statistics.mean(item["after"]["bytes"] for item in items),
                ratio=statistics.mean(item["after"]["used_ratio"] for item in items),
                bhead=sum(item["before"]["anchor_line_histogram"].get("1-10", 0) for item in items),
                ahead=sum(item["after"]["anchor_line_histogram"].get("1-10", 0) for item in items),
                tw=sum(item["after"]["true_anchor_windows"] for item in items),
                fw=sum(item["after"]["term_fallback_windows"] for item in items),
                tb=sum(item["after"]["true_anchor_bytes"] for item in items),
                fb=sum(item["after"]["term_fallback_bytes"] for item in items),
            )
        )
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=REPO_ROOT)
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--budgets", type=int, nargs="+", default=[2048, 4096])
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--repeats", type=int, default=3)
    args = parser.parse_args(argv)

    root = args.root.resolve()
    payload = yaml.safe_load(args.cases.read_text(encoding="utf-8"))
    cases = payload.get("cases", [])
    rows: list[dict[str, Any]] = []
    for case in cases:
        rows.extend(
            _run_case(
                root=root,
                case=case,
                budgets=list(args.budgets),
                top_k=args.top_k,
                repeats=args.repeats,
            )
        )

    args.out_dir.mkdir(parents=True, exist_ok=True)
    json_path = args.out_dir / "comparison.json"
    md_path = args.out_dir / "comparison.md"
    json_path.write_text(
        json.dumps(
            {
                "root": str(root),
                "cases_file": str(args.cases),
                "budgets": list(args.budgets),
                "repeats": args.repeats,
                "rows": rows,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )
    md_path.write_text(_markdown(rows), encoding="utf-8")
    print(f"wrote {json_path}")
    print(f"wrote {md_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
