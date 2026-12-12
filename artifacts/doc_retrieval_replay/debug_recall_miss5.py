"""无截断看 5 组 RECALL_MISS（有交集但排不进 evidence）的目标章节名次。

真实管线 run_plan 读 docs.evidence（8 条上限）+ candidate_files；
绕过管线的全池排序只作参照，并标注可能与管线不一致。
"""
from __future__ import annotations
import json, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from known_ceilings import prepare  # noqa

# (case_id, target_path, anchor substring)
CASES = [
    ("v2-reuse-crate-count", "docs/dsh-reuse-policy.md", "1.3"),
    ("v2-capability-session-storage", "docs/capability-matrix.md", "二、Session"),
    ("zh-which-directory-each-stage", "docs/directory-conventions.md", "7."),
    ("zh-how-does-docs-channel-load", "docs/directory-conventions.md", None),
    ("v2-tool-execution-flow-A", "docs/dsh-rust-architecture-v2.md", "8.2"),
]

from cases_v2 import PARAPHRASE_QUERIES  # noqa
from cases_zh import CHINESE_VERDICT_QUERIES  # noqa

QUERIES = {}
for cid, pair in PARAPHRASE_QUERIES.items():
    QUERIES[cid + ":A"] = pair[0]
    QUERIES[cid + ":B"] = pair[1]
for cid, q in CHINESE_VERDICT_QUERIES.items():
    QUERIES[cid] = q

def real_pipeline(root, query, target):
    from ace_lite.cli_app.orchestrator_factory import run_plan
    idx = run_plan(root=str(root), repo="dsh-rust", skills_dir=str(root/"skills"),
                   top_k_files=8, chunk_disclosure="refs", query=query)["index"]
    docs = idx.get("docs") or {}
    ev = docs.get("evidence") or []
    ev_paths = [str(e.get("path") or "") for e in ev]
    ev_scores = [round(float(e.get("score") or 0),2) for e in ev]
    files = [str(r.get("path") or "") for r in idx.get("candidate_files", [])]
    return {
        "docs_enabled": docs.get("enabled"),
        "evidence_count": len(ev),
        "evidence_paths": ev_paths,
        "evidence_scores": ev_scores,
        "target_in_evidence": target in ev_paths,
        "target_evidence_rank": (ev_paths.index(target)+1) if target in ev_paths else 0,
        "target_in_files8": target in files[:8],
        "file_rank": (files.index(target)+1) if target in files else 0,
        "policy_name": idx.get("policy_name"),
    }

def pool_rank(root, query, target, anchor):
    import ace_lite.index_stage.docs_channel as dc
    from ace_lite.index_stage.terms import extract_terms
    from ace_lite.index_stage.docs_concept_map import expand_query_terms
    sections, *_ = dc._load_sections(root=root, max_files=160, max_section_chars=2600)
    terms = [str(t) for t in extract_terms(query=query, memory_stage={})]
    expanded, _ = expand_query_terms(terms)
    tokens = dc._build_query_tokens(query=query, terms=expanded)
    rows = dc._rank_sections(sections=sections, query_tokens=tokens, intent_weight=1.0)
    hits = []
    for i, r in enumerate(rows):
        if str(r.get("path") or "") == target:
            heading = str(r.get("heading_path") or "") + " " + str(r.get("heading") or "")
            hits.append((i+1, heading[:40], round(float(r.get("score") or 0),2), r.get("matched_terms")))
    anchor_hit = None
    if anchor:
        for rank, heading, score, matched in hits:
            if anchor in heading:
                anchor_hit = (rank, heading, score, matched)
                break
    return {"pool": len(sections), "ranked": len(rows), "tokens": tokens,
            "target_best": hits[0] if hits else None,
            "anchor_hit": anchor_hit,
            "top5": [(i+1, str(r.get("path")), round(float(r.get("score") or 0),2)) for i,r in enumerate(rows[:5])]}

def main():
    out = {}
    with tempfile.TemporaryDirectory(prefix="miss5-") as tmp:
        root = prepare(Path(tmp))
        for key, (cid, target, anchor) in [
            ("reuse-A", CASES[0]), ("reuse-B", CASES[0]),
            ("capability-A", CASES[1]), ("capability-B", CASES[1]),
            ("toolA", CASES[4]),
            ("zh-dir", CASES[2]), ("zh-how", CASES[3]),
        ]:
            if key == "reuse-A": q = QUERIES["v2-reuse-crate-count:A"]
            elif key == "reuse-B": q = QUERIES["v2-reuse-crate-count:B"]
            elif key == "capability-A": q = QUERIES["v2-capability-session-storage:A"]
            elif key == "capability-B": q = QUERIES["v2-capability-session-storage:B"]
            elif key == "toolA": q = QUERIES["v2-tool-execution-flow:A"]
            elif key == "zh-dir": q = QUERIES["zh-which-directory-each-stage"]
            else: q = QUERIES["zh-how-does-docs-channel-load"]
            rp = real_pipeline(root, q, target)
            pr = pool_rank(root, q, target, anchor)
            out[key] = {"query": q, "target": target, "anchor": anchor, "real": rp, "pool": pr}
            print(f"=== {key}  {cid}")
            print(f"  Q: {q}")
            print(f"  REAL: ev={rp['evidence_count']} target_in_ev={rp['target_in_evidence']} "
                  f"ev_rank={rp['target_evidence_rank']} in_files8={rp['target_in_files8']} file_rank={rp['file_rank']} "
                  f"policy={rp['policy_name']} docs_enabled={rp['docs_enabled']}")
            print(f"  ev_scores={rp['evidence_scores']}")
            print(f"  POOL: ranked={pr['ranked']} target_best={pr['target_best']} anchor={pr['anchor_hit']}")
            print(f"  tokens={pr['tokens']}")
    Path("artifacts/doc_retrieval_replay/out_miss5.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("\nwrote artifacts/doc_retrieval_replay/out_miss5.json")

if __name__ == "__main__":
    main()
