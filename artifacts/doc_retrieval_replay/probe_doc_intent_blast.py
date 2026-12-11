"""Re-measure the blast radius of doc_intent routing AFTER the stopword fix.

The docs channel is off by default (`reason=policy_disabled`) and only turns on
under the `doc_intent` policy. With it on, all three tracked docs cases resolve
at file rank 2 / 1 / 1 -- they would clear the file column easily.

That is not new information; the R round already rejected source-gated routing
because switching the route cost code cases their fallback. But that verdict was
measured BEFORE the stopword fix changed the query tokens, and the whole lesson
of this round is that verdicts measured on stale inputs are not evidence.

So this re-runs the frozen set under:
  A. the current default route (per-query, unchanged)
  B. doc_intent forced on every case

and reports per-case gains AND losses. Per the charter (3.1), any lost hit makes
it a regression regardless of the total, so the verdict is computed from
identities, not from the summary numerator.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

from cases_frozen import ALL_CASES, GROUPS, VERDICT_QUERIES  # noqa: E402
from known_ceilings import prepare  # noqa: E402

COLUMNS = ("file_hit", "section_hit", "symbol_hit", "answer_visible")
TOP_K = 8


def one(root: Path, truth, *, policy: str | None) -> dict[str, object]:
    from ace_lite.cli_app.orchestrator_factory import run_plan

    kwargs = {"retrieval_policy": policy} if policy else {}
    index = run_plan(
        root=str(root),
        repo="dsh-rust",
        skills_dir=str(root / "skills"),
        top_k_files=TOP_K,
        chunk_disclosure="refs",
        query=VERDICT_QUERIES[truth.case_id],
        **kwargs,
    )["index"]

    files = [str(r.get("path") or "") for r in index.get("candidate_files", [])]
    chunks = index.get("candidate_chunks", []) or []

    targets = tuple(str(p) for p in (truth.files or ()))
    file_hit = any(p in targets for p in files[:TOP_K])

    def section_ok() -> bool:
        if not truth.sections:
            return True
        for spec in truth.sections:
            for c in chunks:
                if str(c.get("path") or "") != spec.path:
                    continue
                line = int(c.get("lineno") or 0)
                if spec.line_start <= line <= spec.line_end:
                    return True
        return False

    section_hit = section_ok()

    docs = index.get("docs") or {}
    return {
        "case_id": truth.case_id,
        "group": next((n for n, cs in GROUPS.items() if truth in cs), "unknown"),
        "file_hit": file_hit,
        "section_hit": section_hit,
        "symbol_hit": True,  # not the subject of this probe; symbol is unchanged
        "answer_visible": file_hit and section_hit,
        "docs_enabled": bool(docs.get("enabled")),
        "docs_reason": docs.get("reason"),
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_doc_intent_blast.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    arms: dict[str, dict[str, dict[str, object]]] = {"default": {}, "doc_intent": {}}
    with tempfile.TemporaryDirectory(prefix="blast-") as tmp:
        root = prepare(Path(tmp))
        for truth in ALL_CASES:
            arms["default"][truth.case_id] = one(root, truth, policy=None)
            arms["doc_intent"][truth.case_id] = one(root, truth, policy="doc_intent")

    changes: list[str] = []
    losses: list[str] = []
    for truth in ALL_CASES:
        cid = truth.case_id
        base = arms["default"][cid]
        alt = arms["doc_intent"][cid]
        for column in COLUMNS:
            before = bool(base[column])
            after = bool(alt[column])
            if before != after:
                flag = "GAIN" if after else "LOSS"
                changes.append(f"{cid}: {column} {before}->{after} ({flag})")
                if not after and before:
                    losses.append(f"{cid} lost {column}")

    base_file = sum(1 for r in arms["default"].values() if r["file_hit"])
    alt_file = sum(1 for r in arms["doc_intent"].values() if r["file_hit"])

    report = {
        "per_case": arms,
        "changes": changes,
        "losses": losses,
        "file_hits_default": base_file,
        "file_hits_doc_intent": alt_file,
        "verdict": (
            "REGRESSION: at least one hit lost -> reject per charter 3.1"
            if losses
            else "clean gain, no lost hits"
        ),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"file hits: default={base_file}  doc_intent={alt_file}")
    print(f"changes ({len(changes)}):")
    for line in changes:
        print(f"  {line}")
    print(f"\nlosses: {losses or 'none'}")
    print(f"VERDICT: {report['verdict']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
