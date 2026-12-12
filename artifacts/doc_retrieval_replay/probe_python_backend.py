"""强制 Python BM25 后端（关 FTS5）对冻结集+para 的影响。

生产 collect_docs_signals 在 FTS5 可用时走 mirror/in-memory FTS5，
Python BM25 只作 fallback。capability-A 在两后端的名次为 2 vs 13。
本探针 monkeypatch _sqlite_supports_fts5()->False 强制 Python 路径，
跑 v1 冻结集 + v2 para，逐题对比默认后端。
"""
from __future__ import annotations
import json, sys, tempfile, time
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from known_ceilings import prepare  # noqa

def run_set(root, cases, queries, force_python):
    import ace_lite.index_stage.docs_channel as dc
    orig = dc._sqlite_supports_fts5
    orig_cached = getattr(dc, "_FTS5_AVAILABLE", None)
    if force_python:
        dc._FTS5_AVAILABLE = False  # cached probe result must be bypassed too
        dc._sqlite_supports_fts5 = lambda: False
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
            docs = idx.get("docs") or {}
            d["_backend"] = docs.get("backend")
            d["_ev_n"] = len(docs.get("evidence") or [])
            out[truth.case_id] = d
        elapsed = round(time.perf_counter() - t0, 2)
        return out, elapsed
    finally:
        dc._sqlite_supports_fts5 = orig
        dc._FTS5_AVAILABLE = orig_cached

def totals(rows):
    cols = ("file_hit","section_hit","symbol_hit","answer_visible")
    return {c: (sum(1 for r in rows.values() if r.get(c)), sum(1 for r in rows.values() if r.get("requires_"+c.replace("_hit","").replace("answer_visible","answer")))) for c in cols}

def main():
    from cases_frozen import ALL_CASES, VERDICT_QUERIES
    from cases_v2 import V2_CASES, PARAPHRASE_QUERIES
    v2q = {}
    for c in V2_CASES:
        pass
    # v2 queries: build from PARAPHRASE (A) ; full v2 query map in cases_v2 if exists
    import cases_v2 as cv
    v2_queries = getattr(cv, "VERDICT_QUERIES", None) or getattr(cv, "QUERIES", None) or {}
    if not v2_queries:
        v2_queries = {k: v[0] for k, v in PARAPHRASE_QUERIES.items()}
    report = {}
    with tempfile.TemporaryDirectory(prefix="pyback-") as tmp:
        # 每臂独立根：候选缓存与常量缓存都在根下共享，同根两臂会串扰。
        (Path(tmp) / "base").mkdir()
        (Path(tmp) / "py").mkdir()
        root_base = prepare(Path(tmp) / "base")
        root_py = prepare(Path(tmp) / "py")
        for label, cases, queries in [("v1", ALL_CASES, VERDICT_QUERIES), ("v2A", V2_CASES, v2_queries)]:
            base, t_base = run_set(root_base, cases, queries, False)
            py, t_py = run_set(root_py, cases, queries, True)
            diffs = []
            for cid in base:
                for col in ("file_hit","section_hit","symbol_hit","answer_visible"):
                    if bool(base[cid].get(col)) != bool(py[cid].get(col)):
                        diffs.append((cid, col, base[cid].get(col), py[cid].get(col)))
            report[label] = {
                "base_file": sum(1 for r in base.values() if r.get("file_hit")),
                "py_file": sum(1 for r in py.values() if r.get("file_hit")),
                "base_backend": list({r.get("_backend") for r in base.values()}),
                "py_backend": list({r.get("_backend") for r in py.values()}),
                "diffs": diffs,
                "time_base_s": t_base, "time_py_s": t_py,
                "capability_A_base": base.get("v2-capability-session-storage"),
                "capability_A_py": py.get("v2-capability-session-storage"),
            }
            print(f"=== {label}: base_file={report[label]['base_file']} py_file={report[label]['py_file']} "
                  f"time base={t_base}s py={t_py}s")
            print(f"  backends base={report[label]['base_backend']} py={report[label]['py_backend']}")
            print(f"  diffs: {diffs if diffs else 'none'}")
    Path("artifacts/doc_retrieval_replay/out_pybackend.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
    print("\nwrote out_pybackend.json")

if __name__ == "__main__":
    main()
