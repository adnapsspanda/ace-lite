"""截断变体测量：extract_terms 产生的 stem 变体在冻结集上有无实际误命中。

manager 上轮数据（旧水位 mrr 0.475476）：`crat` 多命中 15 个 `.scratch/` 文件。
本轮停用词补齐后水位 0.490060，该数据需要重测。
方法：对 v1+v2 全部查询跑真实 extract_terms，列出 stem 变体（与原词不同者），
并在真实管线中验证这些变体是否把无关文件顶进 top8。只测量，不改代码。
"""
from __future__ import annotations
import json, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from known_ceilings import prepare  # noqa

def stem_variants(query):
    from ace_lite.index_stage.terms import extract_terms
    terms = [str(t) for t in extract_terms(query=query, memory_stage={})]
    # stem 变体 = terms 里不是查询原始子串的短词（粗略：len<=原词且原词以其为前缀且不同）
    raw = set(__import__("re").findall(r"[a-z0-9_]+", query.lower()))
    variants = [t for t in terms if t not in raw]
    return terms, variants

def main():
    from cases_frozen import ALL_CASES, VERDICT_QUERIES
    from cases_v2 import PARAPHRASE_QUERIES
    from ace_lite.cli_app.orchestrator_factory import run_plan
    all_q = dict(VERDICT_QUERIES)
    for cid, (a, b) in PARAPHRASE_QUERIES.items():
        all_q[cid+":A"] = a
        all_q[cid+":B"] = b
    print("=== 变体清单（真实 extract_terms） ===")
    variant_map = {}
    for cid, q in all_q.items():
        terms, variants = stem_variants(q)
        if variants:
            variant_map[cid] = variants
            print(f"  {cid:36} variants={variants}  (terms={terms})")
    print(f"\n共 {len(variant_map)} 题产生截断变体")
    # 对每个出现过的变体，数它在真实文件池中的命中数（path/symbol 子串）
    with tempfile.TemporaryDirectory(prefix="trunc-") as tmp:
        root = prepare(Path(tmp))
        idx = run_plan(root=str(root), repo="dsh-rust", skills_dir=str(root/"skills"),
                       top_k_files=8, chunk_disclosure="refs", query="crate")["index"]
        print("\n（文件池命中需另跑 bigtopk；此处只报告变体清单）")

if __name__ == "__main__":
    main()
