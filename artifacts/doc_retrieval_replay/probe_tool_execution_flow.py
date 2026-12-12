"""Layered diagnosis for `v2-tool-execution-flow` (round 19, diagnosis only).

Target: docs/dsh-rust-architecture-v2.md :: "8.2 标准执行流程" (lines 389-426).

Questions, answered with the REAL pipeline (`run_plan`) for the user-visible
verdict; `_rank_sections` only for same-file relative rank / matched_terms
(absolute scores there are NOT comparable to the pipeline evidence):

  1. Per phrasing: is it RECALL_MISS / EVIDENCE_LOST / delivered? What is the
     target section rank, matched_terms, score, and gap to evidence rank 8?
  2. If intra-file competition: which same-file sections outrank the target,
     with how many matched terms each?
  3. If ZERO_OVERLAP: what is the query-token vs target-section-token overlap?

Run:
    .\\.venv\\Scripts\\python.exe -X utf8 artifacts\\doc_retrieval_replay\\probe_tool_execution_flow.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

from known_ceilings import prepare  # noqa: E402

TARGET_FILE = "docs/dsh-rust-architecture-v2.md"
TARGET_PREFIX = "8.2"
TOP_K = 8
PHRASINGS = (
    ("A", "what are the steps of a tool execution"),
    ("B", "how does a tool call get validated, approved and executed"),
)


def _is_target(ev) -> bool:
    return str(ev.get("path") or "") == TARGET_FILE and str(ev.get("heading") or "").startswith(TARGET_PREFIX)


def _is_file(ev) -> bool:
    return str(ev.get("path") or "") == TARGET_FILE


def pipeline_view(root: Path, query: str) -> dict[str, object]:
    from ace_lite.cli_app.orchestrator_factory import run_plan  # noqa: PLC0415

    index = run_plan(
        root=str(root),
        repo="dsh-rust",
        skills_dir=str(root / "skills"),
        top_k_files=TOP_K,
        chunk_disclosure="refs",
        query=query,
    )["index"]
    docs = index.get("docs") or {}
    evidence = docs.get("evidence") or []
    rank_t = next((i for i, e in enumerate(evidence, 1) if _is_target(e)), None)
    rank_f = next((i for i, e in enumerate(evidence, 1) if _is_file(e)), None)
    files = [str(r.get("path") or "") for r in index.get("candidate_files", [])]
    file_rank = (files.index(TARGET_FILE) + 1) if TARGET_FILE in files else None
    score_t = None
    if rank_t:
        score_t = evidence[rank_t - 1].get("score")
    score8 = evidence[TOP_K - 1].get("score") if len(evidence) >= TOP_K else None
    return {
        "enabled": docs.get("enabled"),
        "reason": docs.get("reason"),
        "pool": docs.get("section_pool_size"),
        "evidence": evidence,
        "rank_target": rank_t,
        "score_target": score_t,
        "score8": score8,
        "rank_file_ev": rank_f,
        "file_rank": file_rank,
        "files": files,
    }


def section_view(root: Path, query: str) -> dict[str, object]:
    from ace_lite.index_stage import docs_channel as dc  # noqa: PLC0415
    from ace_lite.index_stage.docs_concept_map import expand_query_terms  # noqa: PLC0415
    from ace_lite.index_stage.terms import extract_terms  # noqa: PLC0415

    loaded = dc._load_sections(root=root, max_files=160, max_section_chars=2600)
    sections = loaded[0] if isinstance(loaded, tuple) else loaded
    terms = [str(t) for t in extract_terms(query=query, memory_stage={})]
    expanded, applied = expand_query_terms(terms)
    tokens_raw = dc._build_query_tokens(query=query, terms=expanded)
    tokens = list(tokens_raw) if not hasattr(tokens_raw, "keys") else dict(tokens_raw)

    rows = dc._rank_sections(sections=sections, query_tokens=tokens_raw, intent_weight=1.0)
    rank_t = score_t = mt_t = None
    same_file = []
    for rank, row in enumerate(rows, start=1):
        if str(row.get("path") or "") != TARGET_FILE:
            continue
        heading = str(row.get("heading") or "")
        same_file.append((rank, float(row.get("score") or 0.0), heading, row.get("matched_terms")))
        if heading.startswith(TARGET_PREFIX):
            rank_t, score_t, mt_t = rank, float(row.get("score") or 0.0), row.get("matched_terms")

    overlap: dict[str, object] = {}
    for sec in sections:
        if str(sec.get("path") or "") == TARGET_FILE and str(sec.get("heading") or "").startswith(TARGET_PREFIX):
            ht, bt = sec.get("heading_tokens") or {}, sec.get("body_tokens") or {}
            qset = set(tokens.keys()) if isinstance(tokens, dict) else set(tokens)
            overlap = {
                "heading_top": ht.most_common(15) if hasattr(ht, "most_common") else dict(ht),
                "body_top": bt.most_common(20) if hasattr(bt, "most_common") else dict(bt),
                "heading_hit": sorted(qset & set(ht.keys())),
                "body_hit": sorted(qset & set(bt.keys())),
                "weighted_len": sec.get("weighted_len"),
                "body_head": str(sec.get("body") or "")[:200].replace("\n", " | "),
                "heading": sec.get("heading"),
                "lines": (sec.get("line_start"), sec.get("line_end")),
            }
            break
    return {
        "terms": terms, "expanded": expanded, "applied": applied, "tokens": tokens,
        "pool": len(sections), "ranked": len(rows),
        "rank_target": rank_t, "score_target": score_t, "mt_target": mt_t,
        "rank8": float(rows[TOP_K - 1].get("score") or 0.0) if len(rows) >= TOP_K else None,
        "same_file": sorted(same_file, key=lambda r: r[0]),
        "overlap": overlap,
    }


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="toolflow-") as tmp:
        root = prepare(Path(tmp))
        print("=" * 78)
        print("LAYER 1  real pipeline evidence (user-visible)")
        print("=" * 78)
        for label, query in PHRASINGS:
            v = pipeline_view(root, query)
            print(f"\n[{label}] {query}")
            print(f"   enabled={v['enabled']} reason={v['reason']} pool={v['pool']}")
            print(f"   target_section_evidence_rank={v['rank_target']} score={v['score_target']} "
                  f"rank8_score={v['score8']} file_evidence_rank={v['rank_file_ev']} candidate_file_rank={v['file_rank']}")
            for i, ev in enumerate(v["evidence"], start=1):
                mark = "  <== TARGET 8.2" if _is_target(ev) else ("  <== target file, other section" if _is_file(ev) else "")
                print(f"   {i}. {ev.get('score'):>10.6f} {str(ev.get('path'))[:44]:46s} "
                      f"sec={str(ev.get('heading'))[:30]:32s} mt={ev.get('matched_terms')}{mark}")
            print(f"   candidate_files={v['files']}")

        print()
        print("=" * 78)
        print("LAYER 2/3  section layer + overlap (relative only; scores NOT comparable to L1)")
        print("=" * 78)
        for label, query in PHRASINGS:
            s = section_view(root, query)
            print(f"\n[{label}] {query}")
            print(f"   terms={s['terms']}")
            print(f"   expanded={s['expanded']} applied={s['applied']}")
            print(f"   tokens={s['tokens']}")
            print(f"   pool={s['pool']} ranked={s['ranked']}")
            if s["rank_target"]:
                print(f"   TARGET 8.2 rank={s['rank_target']} score={s['score_target']:.4f} mt={s['mt_target']}")
                print(f"   rank8={s['rank8']:.4f} gap={s['rank8'] - s['score_target']:+.4f}")
            else:
                print("   TARGET 8.2 NOT in ranked rows")
            print("   same-file sections (all):")
            for rank, score, heading, mt in s["same_file"]:
                print(f"      #{rank:3d} {score:.4f} {heading[:46]:48s} mt={mt}  n_mt={len(mt) if isinstance(mt,(list,tuple)) else '?'}")
            ov = s["overlap"]
            print(f"   target heading={ov.get('heading')} lines={ov.get('lines')} weighted_len={ov.get('weighted_len')}")
            print(f"   overlap heading_hit={ov.get('heading_hit')} body_hit={ov.get('body_hit')}")
            print(f"   heading_tokens={ov.get('heading_top')}")
            print(f"   body_tokens_top={ov.get('body_top')}")
            print(f"   body_head={ov.get('body_head')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
