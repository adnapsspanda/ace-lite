"""双后端证据融合探针：FTS5 与 Python BM25 名次 RRF 合并。

背景（已证）：
- capability-A：Python 第2 / FTS 第13，全局切换 Python 可救回 file+section
- reuse-grade-b：FTS 命中 / Python 丢失，全局切换会回退
- v1 冻结集全局切换零差异
问题：RRF 并集 top8 能否同时保住两端？只读真实 sections/query_tokens，
不改生产代码。key = (path, heading_path, line_start)
"""
from __future__ import annotations
import sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from known_ceilings import prepare  # noqa

CASES = [
    ("v2-capability-session-storage:A", "which session and storage capabilities are supported", "docs/capability-matrix.md", "二、Session"),
    ("v2-reuse-grade-b:A", "what counts as grade B reuse", "docs/dsh-reuse-policy.md", "2.2 B 档"),
    ("v2-reuse-forbidden:A", "which code is forbidden to reuse", "docs/dsh-reuse-policy.md", "2.3 C 档"),
    ("v2-tool-execution-flow:B", "how does a tool call get validated, approved and executed", "docs/dsh-rust-architecture-v2.md", "8.2"),
]

def key_of(r):
    return (str(r.get("path")), str(r.get("heading_path")), int(r.get("line_start") or 0))

def merged_rank(rows_a, rows_b, key_fn, k=60, topn=8):
    scores = {}
    ranks = {}
    for rows, tag in ((rows_a, "fts"), (rows_b, "py")):
        for i, r in enumerate(rows):
            kkey = key_fn(r)
            scores[kkey] = scores.get(kkey, 0.0) + 1.0 / (k + i + 1)
            ranks.setdefault(kkey, {})[tag] = i + 1
    ordered = sorted(scores.items(), key=lambda kv: -kv[1])
    return ordered[:topn], ranks

def main():
    import ace_lite.index_stage.docs_channel as dc
    from ace_lite.index_stage.terms import extract_terms
    from ace_lite.index_stage.docs_concept_map import expand_query_terms
    with tempfile.TemporaryDirectory(prefix="fuse-") as tmp:
        root = prepare(Path(tmp))
        sections, *_ = dc._load_sections(root=root, max_files=160, max_section_chars=2600)
        for cid, q, target, anchor in CASES:
            terms = [str(t) for t in extract_terms(query=q, memory_stage={})]
            expanded, _ = expand_query_terms(terms)
            tokens = dc._build_query_tokens(query=q, terms=expanded)
            py = dc._rank_sections(sections=sections, query_tokens=tokens, intent_weight=1.35)
            try:
                fts = dc._rank_sections_fts5(sections=sections, query_tokens=tokens, intent_weight=1.35)
            except Exception as e:
                fts = []
                print(f"  fts error: {e}")
            def find(rows):
                for i, r in enumerate(rows):
                    h = str(r.get("heading_path") or "") + " " + str(r.get("heading") or "")
                    if str(r.get("path")) == target and anchor in h:
                        return i + 1
                return 0
            fused, ranks = merged_rank(fts, py, key_of)
            fused_keys = [k for k, _ in fused]
            fused_rank = 0
            for pos, (kkey, _) in enumerate(fused):
                path, hpath, _ls = kkey
                if path == target and anchor in hpath:
                    fused_rank = pos + 1
                    break
            # 文档级：目标文档在融合 top8 中任意章节
            fused_doc_rank = next((i+1 for i,(k,_) in enumerate(fused) if k[0]==target), 0)
            print(f"=== {cid}")
            print(f"  py_anchor={find(py)} fts_anchor={find(fts)} fused_anchor={fused_rank} fused_doc={fused_doc_rank}")
            print(f"  fused top8 paths: {[k[0].split('/')[-1] for k,_ in fused]}")

if __name__ == "__main__":
    main()
