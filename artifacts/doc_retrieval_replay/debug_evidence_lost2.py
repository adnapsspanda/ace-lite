"""Dump doc_path_scores + priors summary for the EVIDENCE_LOST query."""
from __future__ import annotations
import json, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from known_ceilings import prepare  # noqa

QUERY = "how does a tool call get validated, approved and executed"
TARGET = "docs/dsh-rust-architecture-v2.md"

def main():
    from ace_lite.cli_app.orchestrator_factory import run_plan
    with tempfile.TemporaryDirectory(prefix="e2f2-") as tmp:
        root = prepare(Path(tmp))
        idx = run_plan(root=str(root), repo="dsh-rust", skills_dir=str(root/"skills"),
                       top_k_files=8, chunk_disclosure="refs", query=QUERY)["index"]
        docs = idx.get("docs") or {}
        hints = docs.get("hints") or {}
        print("hints.doc_path_scores:")
        for r in hints.get("doc_path_scores") or []:
            mark = " <-- TARGET" if str(r.get("value"))==TARGET else ""
            print(f"  {r}{mark}")
        print("\nprior_applied:", json.dumps(idx.get("prior_applied"), ensure_ascii=False, indent=1)[:4000])
        print("\npolicy_name:", idx.get("policy_name"))
        print("candidate_ranking keys:", sorted((idx.get("candidate_ranking") or {}).keys())[:30])
        cr = idx.get("candidate_ranking") or {}
        # some summaries live there
        for k in sorted(cr.keys()):
            if "docs" in k or "inject" in k or "prior" in k:
                print(f"  candidate_ranking.{k}={cr[k]!r}")
        print("\nfiles:")
        for i,p in enumerate([str(r.get('path')) for r in idx.get('candidate_files',[])]):
            m = " <-- TARGET" if p==TARGET else ""
            print(f" {i+1}. {p}{m}")
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
