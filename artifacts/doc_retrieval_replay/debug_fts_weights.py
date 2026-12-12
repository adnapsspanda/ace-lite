"""FTS 权重对齐实验：目标章节在不同 bm25 权重下名次。

只读测量。用真实 sections 建内存 FTS5，查询词与生产一致，比较：
 W0 生产权重 (path .8, heading 1.6, heading_path 1.2, body 1.0)
 W1 Python TF 近似 (0, 3, 2, 1)
 W2 (0, 2, 1.5, 1)
Indexed content 是否含中文 token 也一并报告（unicode61 默认）。
"""
from __future__ import annotations
import sqlite3, sys, tempfile
from pathlib import Path
HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
from known_ceilings import prepare  # noqa

TARGET = "docs/capability-matrix.md"
ANCHOR = "二、Session"
QUERY = "which session and storage capabilities are supported"

def run_case(root):
    import ace_lite.index_stage.docs_channel as dc
    from ace_lite.index_stage.terms import extract_terms
    from ace_lite.index_stage.docs_concept_map import expand_query_terms
    from ace_lite.index_stage.docs_channel_ranking import build_fts5_query
    sections, *_ = dc._load_sections(root=root, max_files=160, max_section_chars=2600)
    terms = [str(t) for t in extract_terms(query=QUERY, memory_stage={})]
    expanded, _ = expand_query_terms(terms)
    tokens = dc._build_query_tokens(query=QUERY, terms=expanded)
    expr = build_fts5_query(query_tokens=tokens)
    print("tokens:", tokens)
    print("fts expr:", expr[:200])
    conn = sqlite3.connect(":memory:")
    conn.execute("CREATE VIRTUAL TABLE docs_fts USING fts5(path, heading, heading_path, body)")
    conn.executemany("INSERT INTO docs_fts(path, heading, heading_path, body) VALUES (?,?,?,?)",
                     [(str(s.get("path") or ""), str(s.get("heading") or ""), str(s.get("heading_path") or ""), str(s.get("body") or "")) for s in sections])
    for name, weights in [("W0 prod (0.8,1.6,1.2,1.0)", (0.8,1.6,1.2,1.0)),
                          ("W1 pyTF    (0,3,2,1)", (0.0,3.0,2.0,1.0)),
                          ("W2 mid     (0,2,1.5,1)", (0.0,2.0,1.5,1.0)),
                          ("W3 pyTF+path (0.3,3,2,1)", (0.3,3.0,2.0,1.0))]:
        w = ",".join(str(x) for x in weights)
        rows = conn.execute(f"SELECT rowid, bm25(docs_fts, {w}) AS s FROM docs_fts WHERE docs_fts MATCH ? ORDER BY s ASC", (expr,)).fetchall()
        rank = 0; score = None; top3 = []
        for i,(rid,s) in enumerate(rows):
            sec = sections[rid-1]
            if i < 3: top3.append((str(sec.get("path")), round(float(s),2)))
            h = str(sec.get("heading_path") or "") + " " + str(sec.get("heading") or "")
            if str(sec.get("path")) == TARGET and ANCHOR in h and rank == 0:
                rank = i+1; score = round(float(s),3)
        print(f"{name}: target_rank={rank} score={score} hits={len(rows)} top3={top3}")
    # 中文 token 可搜性：直接 MATCH 单个中文词
    for tok in ["会话", "存储", "能力"]:
        try:
            n = conn.execute("SELECT count(*) FROM docs_fts WHERE docs_fts MATCH ?", (f'"{tok}"',)).fetchone()[0]
        except Exception as e:
            n = f"err:{e}"
        print(f"FTS MATCH {tok!r}: {n} rows")
    conn.close()

def main():
    with tempfile.TemporaryDirectory(prefix="ftsw-") as tmp:
        root = prepare(Path(tmp))
        run_case(root)
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
