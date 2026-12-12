"""截断变体实际过滤实验：在真实 extract_terms 后去掉 stem 变体看门禁变化。

方法：monkeypatch extract_terms 返回去掉变体的版本（只保留 raw 中存在的词），
跑 v1+v2 真实管线逐题对比。变体判定与 probe_truncation_variants 一致：
terms 中不在 query 原始 token 集合里的词。
"""
from __future__ import annotations
import json, re, sys, tempfile, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from known_ceilings import prepare  # noqa

def run_set(root, cases, queries, strip_variants):
    import ace_lite.index_stage.terms as tm
    orig = tm.extract_terms
    if strip_variants:
        def patched(*, query, memory_stage, query_expansion_enabled=None):
            base = orig(query=query, memory_stage=memory_stage, query_expansion_enabled=query_expansion_enabled)
            raw = set(re.findall(r"[a-z0-9_]+", str(query or "").lower()))
            # 也保留 compound expansions：它们不在 raw 里但不是变体——用 orig 的 compound 部分无法区分，
            # 故只去掉“是某 raw 词的 stem 前缀变体”的词：t != raw 且 exists raw0 startswith t 且 len(t)<len(raw0)
            kept = []
            for t in base:
                if t in raw:
                    kept.append(t); continue
                is_variant = any(r0.startswith(t) and len(t) < len(r0) for r0 in raw)
                # 例外：原词本身就是短的（如 session 来自 sessions，仍算变体）
                if not is_variant:
                    kept.append(t)
            return kept
        tm.extract_terms = patched
    else:
        patched = orig
    # 同一 root 两臂共享候选缓存会让第二臂读回第一臂的结果（已踩坑），每臂在调用层换根。
    try:
        from ace_lite.cli_app.orchestrator_factory import run_plan
        from gate import evaluate
        out = {}
        t0 = time.perf_counter()
        for truth in cases:
            q = queries.get(truth.case_id, "")
            if not q:
                continue
            idx = run_plan(root=str(root), repo="dsh-rust", skills_dir=str(root/"skills"),
                           top_k_files=8, chunk_disclosure="refs", query=q)["index"]
            r = evaluate(truth=truth, candidate_files=idx.get("candidate_files", []) or [],
                         candidate_chunks=idx.get("candidate_chunks", []) or [], top_k_files=8)
            d = r.as_dict()
            out[truth.case_id] = d
        return out, round(time.perf_counter()-t0, 2)
    finally:
        tm.extract_terms = orig
        try:
            import ace_lite.pipeline.stages.index as _ix
            _ix.extract_terms = orig
        except Exception:
            pass

def main():
    from cases_frozen import ALL_CASES, VERDICT_QUERIES
    from cases_v2 import V2_CASES, PARAPHRASE_QUERIES
    import cases_v2 as cv
    v2_queries = getattr(cv, "VERDICT_QUERIES", None) or {k: v[0] for k, v in PARAPHRASE_QUERIES.items()}
    report = {}
    with tempfile.TemporaryDirectory(prefix="trunc2-") as tmp:
        (Path(tmp)/"a").mkdir(); (Path(tmp)/"b").mkdir()
        root_a = prepare(Path(tmp)/"a"); root_b = prepare(Path(tmp)/"b")
        for label, cases, queries in [("v1", ALL_CASES, VERDICT_QUERIES), ("v2A", V2_CASES, v2_queries)]:
            base, tb = run_set(root_a, cases, queries, False)
            strip, ts = run_set(root_b, cases, queries, True)
            diffs = []
            for cid in base:
                for col in ("file_hit","section_hit","symbol_hit","answer_visible"):
                    if bool(base[cid].get(col)) != bool(strip[cid].get(col)):
                        diffs.append((cid, col, base[cid].get(col), strip[cid].get(col)))
            def mrr(rows):
                s = 0.0
                for r in rows.values():
                    if r.get("file_hit") and r.get("file_rank"):
                        s += 1.0/r["file_rank"]
                return round(s/max(1,len(rows)),6)
            report[label] = {
                "base_file": sum(1 for r in base.values() if r.get("file_hit")),
                "strip_file": sum(1 for r in strip.values() if r.get("file_hit")),
                "base_mrr": mrr(base), "strip_mrr": mrr(strip),
                "diffs": diffs, "time_base": tb, "time_strip": ts,
            }
            print(f"=== {label}: base_file={report[label]['base_file']} strip_file={report[label]['strip_file']} "
                  f"mrr {report[label]['base_mrr']}->{report[label]['strip_mrr']}")
            print(f"  diffs: {diffs if diffs else 'none'}")
    Path("artifacts/doc_retrieval_replay/out_truncation.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("\nwrote out_truncation.json")

if __name__ == "__main__":
    main()
