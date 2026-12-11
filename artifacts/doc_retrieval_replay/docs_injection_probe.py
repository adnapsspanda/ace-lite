"""Why does a section at pool rank 15 not lift its file into the top eight?

`doc-crate-inventory`'s section is at whole-pool rank 15 after the stopword fix,
yet its file sits at rank 158. Between those two facts is the section-to-file
promotion inside priors.py: documents enter the file window through
`injection_weights`, and an injected path's weight is

    docs_weight * section_score

so a section that ranks well but scores low can fail to lift its file above the
code candidates. This dumps the actual numbers instead of reasoning about them.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

TARGET = "docs/directory-conventions.md"
CASES = (
    ("doc-crate-inventory", "what crates exist in the workspace"),
    ("doc-dependency-direction", "which dependency directions between crates are allowed"),
    ("doc-lib-rs-rules", "what are the rules for lib.rs in a crate"),
    ("core-crate-naming", "why can the core crate not be named core and what package name is used instead"),
)


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: docs_injection_probe.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    import ace_lite.index_stage.priors as priors_module
    import ace_lite.pipeline.stages.index as index_stage
    from ace_lite.cli_app.orchestrator_factory import run_plan

    original = index_stage.apply_candidate_priors
    captured: dict[str, Any] = {}
    current = {"case": ""}

    def spy(**kwargs: Any) -> Any:
        rows, payload = original(**kwargs)
        docs_payload = kwargs.get("docs_payload") or {}
        evidence = [r for r in (docs_payload.get("evidence") or []) if isinstance(r, dict)]
        hints = docs_payload.get("hints") or {}
        path_scores = hints.get("path_scores") or []
        target_hint = None
        for row in path_scores:
            if str(row.get("value") or "") == TARGET:
                target_hint = row
                break
        scores = []
        for row in evidence:
            try:
                scores.append(float(row.get("score") or 0.0))
            except (TypeError, ValueError):
                pass
        policy = kwargs.get("policy") or {}
        captured[current["case"]] = {
            "docs_enabled": docs_payload.get("enabled"),
            "docs_weight": policy.get("docs_weight"),
            "injection_min_overlap": policy.get("docs_injection_min_overlap"),
            "evidence_count": len(evidence),
            "top_evidence_score": round(max(scores), 3) if scores else 0.0,
            "target_in_evidence": any(
                str(r.get("path") or "") == TARGET for r in evidence
            ),
            "target_path_hint": target_hint,
            "docs_injected_count": payload.get("docs_injected_candidate_count"),
            "docs_self_injected": payload.get("docs_self_injected_candidate_count"),
            "target_file_present": any(
                str(r.get("path") or "") == TARGET for r in rows
            ),
        }
        return rows, payload

    index_stage.apply_candidate_priors = spy
    try:
        results = {}
        for case_id, query in CASES:
            current["case"] = case_id
            index = run_plan(
                root=root,
                repo="dsh-rust",
                skills_dir=str(Path(root) / "skills"),
                top_k_files=8,
                chunk_disclosure="refs",
                query=query,
            )["index"]
            files = [str(r.get("path") or "") for r in index.get("candidate_files", [])]
            results[case_id] = {
                "captured": captured.get(case_id),
                "file_rank": (files.index(TARGET) + 1) if TARGET in files else 0,
            }
    finally:
        index_stage.apply_candidate_priors = original

    report = {"cases": results}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    for case_id, data in results.items():
        cap = data["captured"] or {}
        print(f"=== {case_id}  file_rank={data['file_rank']}")
        print(
            f"    docs_enabled={cap.get('docs_enabled')} weight={cap.get('docs_weight')} "
            f"min_overlap={cap.get('injection_min_overlap')}"
        )
        print(
            f"    evidence={cap.get('evidence_count')} top={cap.get('top_evidence_score')} "
            f"target_in_evidence={cap.get('target_in_evidence')}"
        )
        print(
            f"    injected={cap.get('docs_injected_count')} "
            f"self_injected={cap.get('docs_self_injected')} "
            f"target_present={cap.get('target_file_present')}"
        )
        print(f"    target_path_hint={cap.get('target_path_hint')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
