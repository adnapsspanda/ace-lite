"""为何 capability-A 全池第2、真管线第13？对照 FTS5 三个候选机制。

候选:
 H1 中文 token 在 FTS5 unicode61 不可搜（概念扩展词 会话/存储/能力 失效）
 H2 字段权重不同（FTS 0.8/1.6/1.2/1.0 vs Python tf 3/2/1）
 H3 归一化 normalize_fts5_score 压缩差距后排序变化
方法: 用真实 sections，分别跑
 A python rank_sections（基线）
 B fts5 in-memory 原样
 C fts5 仅英文 token（隔离中文）
 D fts5 权重对齐 python（heading 3, heading_path 2, body 1 的近似整数比 3,2,1）外加 path 权重近似
只读测量，不改生产代码。
"""
from __future__ import annotations
import json, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from known_ceilings import prepare  # noqa

TARGET_PATH = "docs/capability-matrix.md"
ANCHOR = "二、Session"
QUERY = "which session and storage capabilities are supported"

def find(rows, path=TARGET_PATH, anchor=ANCHOR):
    for i, r in enumerate(rows):
        h = str(r.get("heading_path") or "") + " " + str(r.get("heading") or "")
        if str(r.get("path")) == path and anchor in h:
            return (i+1, round(float(r.get("score") or 0),3), r.get("matched_terms"))
    return (0, None, None)

def main():
    import ace_lite.index_stage.docs_channel as dc
    from ace_lite.index_stage.terms import extract_terms
    from ace_lite.index_stage.docs_concept_map import expand_query_terms
    with tempfile.TemporaryDirectory(prefix="ftsd-") as tmp:
        root = prepare(Path(tmp))
        sections, *_ = dc._load_sections(root=root, max_files=160, max_section_chars=2600)
        terms = [str(t) for t in extract_terms(query=QUERY, memory_stage={})]
        expanded, applied = expand_query_terms(terms)
        tokens = dc._build_query_tokens(query=QUERY, terms=expanded)
        print("tokens:", tokens)
        print("concept expansions applied:", applied)
        # A python
        py = dc._rank_sections(sections=sections, query_tokens=tokens, intent_weight=1.35)
        print("A python      :", find(py))
        # B fts5 original weights/path
        try:
            fts = dc._rank_sections_fts5(sections=sections, query_tokens=tokens, intent_weight=1.35)
            print("B fts5 orig   :", find(fts))
        except Exception as e:
            print("B fts5 error:", e)
        # C english only tokens
        en = [t for t in tokens if t.isascii()]
        try:
            fts_en = dc._rank_sections_fts5(sections=sections, query_tokens=en, intent_weight=1.35)
            print("C fts5 en-only:", find(fts_en), "tokens:", en)
        except Exception as e:
            print("C error:", e)
        # per-token presence in target section (python tf)
        tgt = None
        for s in sections:
            h = str(s.get("heading_path") or "") + " " + str(s.get("heading") or "")
            if str(s.get("path")) == TARGET_PATH and ANCHOR in h:
                tgt = s; break
        if tgt:
            from ace_lite.index_stage.docs_channel_ranking import term_frequency
            print("target tf per token:", {t: term_frequency(item=tgt, token=t) for t in tokens})
            print("target heading_tokens sample:", dict(list((tgt.get('heading_tokens') or {}).items())[:10]))
            print("target body has 会话/存储/能力:", {w: (w in (tgt.get('body_tokens') or {})) for w in ["会话","存储","能力","session","storage"]})

if __name__ == "__main__":
    main()
