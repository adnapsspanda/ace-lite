"""词元层独立验证：给 zh-dir 查询补非空 CJK 词元后，目标能否进 evidence。

不改生产代码。两臂用同一冷语料、同一 run_plan、同一强制 doc_intent：
  A  terms=extract_terms(query)（当前，预期 [])
  B  terms=extract_terms(query)+cjk_tokens(query)（bigram+全串）
记录 docs.evidence 中目标文件/7.阶段门的名次、matched_terms、分数。
另报直调 Python BM25 同文件相对名次（标注不可与真实管线分数直接比）。
"""
from __future__ import annotations
import json, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from known_ceilings import prepare  # noqa

QUERY = "每个阶段哪些目录被允许存在"
TARGET_FILE = "docs/directory-conventions.md"
TARGET_ANCHOR = "7. 阶段门"
TOP_K = 8

def run_arm(root, terms):
    import ace_lite.index_stage.docs_channel as dc
    import ace_lite.index_stage.terms as tm
    orig = tm.extract_terms
    def patched(*, query, memory_stage, query_expansion_enabled=None):
        if query == QUERY:
            return list(terms)
        return orig(query=query, memory_stage=memory_stage, query_expansion_enabled=query_expansion_enabled)
    tm.extract_terms = patched
    # run_plan 内部可能已绑定引用；同时 patch pipeline stages 模块属性
    patched_mods = []
    try:
        import ace_lite.pipeline.stages.index as ix
        if hasattr(ix, "extract_terms"):
            patched_mods.append((ix, ix.extract_terms))
            ix.extract_terms = patched
    except Exception:
        pass
    try:
        from ace_lite.cli_app.orchestrator_factory import run_plan
        idx = run_plan(root=str(root), repo="dsh-rust", skills_dir=str(root/"skills"),
                       top_k_files=TOP_K, chunk_disclosure="refs", query=QUERY,
                       retrieval_policy="doc_intent")["index"]
    finally:
        tm.extract_terms = orig
        for mod, old in patched_mods:
            mod.extract_terms = old
    docs = idx.get("docs") or {}
    ev = docs.get("evidence") or []
    files = [str(r.get("path") or "") for r in idx.get("candidate_files", [])]
    rows = []
    for i, e in enumerate(ev):
        rows.append({
            "rank": i+1,
            "path": str(e.get("path")),
            "heading": str(e.get("heading")),
            "score": round(float(e.get("score") or 0), 4),
            "matched": e.get("matched_terms"),
        })
    target_ev_rank = 0
    target_anchor_rank = 0
    for i, e in enumerate(ev):
        if str(e.get("path")) == TARGET_FILE:
            if target_ev_rank == 0:
                target_ev_rank = i + 1
            h = str(e.get("heading_path") or "") + " " + str(e.get("heading") or "")
            if TARGET_ANCHOR in h and target_anchor_rank == 0:
                target_anchor_rank = i + 1
    return {
        "policy_name": idx.get("policy_name"),
        "docs_enabled": docs.get("enabled"),
        "backend": docs.get("backend"),
        "backend_fallback": docs.get("backend_fallback_reason"),
        "evidence_count": len(ev),
        "evidence": rows[:10],
        "target_evidence_rank": target_ev_rank,
        "target_anchor_rank": target_anchor_rank,
        "target_file_rank": (files.index(TARGET_FILE)+1) if TARGET_FILE in files else 0,
        "candidate_files_top8": files[:TOP_K],
    }

def main():
    from ace_lite.index_stage.docs_channel_loading import cjk_tokens
    from ace_lite.index_stage.terms import extract_terms
    base_terms = [str(t) for t in extract_terms(query=QUERY, memory_stage={})]
    extra = cjk_tokens(QUERY)
    arms = {
        "A_current": base_terms,
        "B_plus_cjk": list(dict.fromkeys(base_terms + extra)),
    }
    print(f"base_terms={base_terms}")
    print(f"cjk_extra={extra}")
    report = {}
    with tempfile.TemporaryDirectory(prefix="zhdirtok-") as tmp:
        for name, terms in arms.items():
            sub = Path(tmp) / name
            sub.mkdir(parents=True, exist_ok=True)
            root = prepare(sub)
            res = run_arm(root, terms)
            report[name] = {"terms": terms, **res}
            print(f"\n=== {name} terms={terms}")
            print(f"  policy={res['policy_name']} docs={res['docs_enabled']}/{res['backend']} fallback={res['backend_fallback']}")
            print(f"  ev_n={res['evidence_count']} target_ev_rank={res['target_evidence_rank']} anchor_rank={res['target_anchor_rank']} file_rank={res['target_file_rank']}")
            for r in res["evidence"][:8]:
                print(f"    {r['rank']}. {r['score']:9} {r['path'][:44]:46} {r['heading'][:28]!r} mt={r['matched']}")
    out = Path("artifacts/doc_retrieval_replay/out_zhdir_tokens.json")
    out.write_text(json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print(f"\nwrote {out}")

if __name__ == "__main__":
    main()
