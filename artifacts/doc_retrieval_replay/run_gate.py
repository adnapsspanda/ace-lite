"""Gate runner: score every case against the row-separated columns.

Drives the public ``run_plan`` entry on a corpus copy and reports, per case,
whether the file was found, whether the exact section was selected, whether the
required facts are readable, and -- for ``refs`` -- whether following the
returned range actually yields them.

Exits non-zero when any case fails a column it declares, so this can be used as
a merge gate rather than a report.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gate import (  # noqa: E402
    CaseTruth,
    SectionSpec,
    SymbolSpec,
    evaluate,
    evaluate_refs_readback,
)

# Frozen truth. Line ranges are calibrated against DSH 5583019; when the corpus
# is refreshed, re-anchor on the headings and text anchors rather than trusting
# these numbers.
CASES: tuple[CaseTruth, ...] = (
    CaseTruth(
        case_id="core-crate-naming",
        files=("docs/directory-conventions.md",),
        sections=(
            SectionSpec(
                path="docs/directory-conventions.md",
                heading_anchor="1.1 `core`",
                line_start=26,
                line_end=49,
            ),
        ),
        requirements={
            # "why can the core crate not be named core"
            "shadow_reason": ("sysroot",),
            # "what package name is used instead"
            "package_name": ("dsh-core",),
        },
    ),
    CaseTruth(
        case_id="writer-backpressure",
        files=("crates/app-server/src/writer.rs",),
    ),
    CaseTruth(
        case_id="approval-digest-enforced",
        files=("crates/tools/src/approval.rs", "crates/app-server/src/approval.rs"),
    ),
    CaseTruth(
        case_id="jsonl-tail-policy",
        files=("crates/session-store/src/jsonl/mod.rs",),
    ),
    CaseTruth(
        case_id="subagent-delegation-digest",
        files=("crates/core/src/session/subagent.rs",),
    ),
    CaseTruth(
        case_id="mcp-child-reaping",
        files=("crates/tools/src/mcp.rs",),
    ),
    CaseTruth(
        case_id="legacy-zstd-decode",
        files=("crates/session-store/src/legacy_zstd.rs",),
    ),
    CaseTruth(
        case_id="layout-stage-gate",
        files=("scripts/check-layout.ps1",),
    ),
    CaseTruth(
        case_id="cli-entry-assembly",
        files=("crates/cli/src/entry.rs", "crates/cli/src/assembly.rs"),
    ),
    CaseTruth(
        case_id="approval-registry-ttl",
        files=("crates/tools/src/approval.rs",),
    ),
)

VERDICT_QUERIES: dict[str, str] = {
    "core-crate-naming": (
        "why can the core crate not be named core and what package name is used instead"
    ),
    "writer-backpressure": (
        "where are outbound responses queued so that a full notification queue "
        "cannot block a reply"
    ),
    "approval-digest-enforced": (
        "what rejects an approval response whose argument digest changed after "
        "the request was raised"
    ),
    "jsonl-tail-policy": (
        "how does the jsonl event store decide what to do with a truncated last line"
    ),
    "subagent-delegation-digest": (
        "which function builds the digest that binds a subagent delegation to its "
        "summary and workspace"
    ),
    "mcp-child-reaping": (
        "how is the mcp child process killed and reaped when the server shuts down"
    ),
    "legacy-zstd-decode": "how are old compressed session logs decoded frame by frame",
    "layout-stage-gate": (
        "which script enforces that only the allowed crates exist in each stage"
    ),
    "cli-entry-assembly": (
        "how does the cli wire config, profile and sessions together at startup"
    ),
    "approval-registry-ttl": (
        "how long does a pending approval stay valid before it expires"
    ),
}

TARGET_PATH = "docs/directory-conventions.md"
TARGET_HEADING = "1.1 `core`"


def _target_chunk(chunks: list[dict[str, Any]]) -> dict[str, Any] | None:
    for item in chunks:
        if str(item.get("path") or "") != TARGET_PATH:
            continue
        if TARGET_HEADING in str(item.get("qualified_name") or ""):
            return item
    return None


def run_case(root: str, truth: CaseTruth, *, disclosure: str) -> dict[str, Any]:
    from ace_lite.cli_app.orchestrator_factory import run_plan

    query = VERDICT_QUERIES[truth.case_id]
    index = run_plan(
        root=root,
        repo="dsh-rust",
        skills_dir=str(Path(root) / "skills"),
        top_k_files=8,
        chunk_disclosure=disclosure,
        query=query,
    )["index"]

    result = evaluate(
        truth=truth,
        candidate_files=index.get("candidate_files", []) or [],
        candidate_chunks=index.get("candidate_chunks", []) or [],
        top_k_files=8,
    )
    payload = result.as_dict()
    payload["disclosure"] = disclosure
    payload["query"] = query

    if disclosure == "refs" and truth.sections:
        chunk = _target_chunk(index.get("candidate_chunks", []) or [])
        path = Path(root) / TARGET_PATH
        file_lines = (
            path.read_text(encoding="utf-8", errors="replace").splitlines()
            if path.is_file()
            else []
        )
        readback = evaluate_refs_readback(
            truth=truth, chunk=chunk, file_lines=file_lines
        )
        payload["refs_readback"] = readback.as_dict()
        payload["pass"] = payload["pass"] and readback.answer_visible

    return payload


def main(argv: list[str]) -> int:
    if len(argv) != 4:
        print(
            "usage: run_gate.py <corpus-root> <output.json> <refs|snippet>",
            file=sys.stderr,
        )
        return 2
    root, out_path, disclosure = argv[1], Path(argv[2]), argv[3]

    rows = [run_case(root, truth, disclosure=disclosure) for truth in CASES]
    report = {"disclosure": disclosure, "rows": rows}
    report["totals"] = {
        "n_cases": len(rows),
        "passed": sum(1 for row in rows if row["pass"]),
        "file_hits": sum(1 for row in rows if row["file_hit"]),
        "section_hits": sum(1 for row in rows if row["section_hit"]),
        "answer_visible": sum(1 for row in rows if row["answer_visible"]),
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"{'case':30} {'file':>5} {'sect':>5} {'ans':>5} {'pass':>5}  missing")
    for row in rows:
        missing = ",".join(row["missing_facts"]) or "-"
        print(
            f"{row['case_id']:30} {str(row['file_hit']):>5} "
            f"{str(row['section_hit']):>5} {str(row['answer_visible']):>5} "
            f"{str(row['pass']):>5}  {missing}"
        )
    totals = report["totals"]
    print(
        f"\npassed {totals['passed']}/{totals['n_cases']}  "
        f"file {totals['file_hits']}  section {totals['section_hits']}  "
        f"answer {totals['answer_visible']}"
    )
    return 0 if totals["passed"] == totals["n_cases"] else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
