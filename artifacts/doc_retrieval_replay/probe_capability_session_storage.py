"""Layered diagnosis for `v2-capability-session-storage` (round 20, diagnosis only).

Target: docs/capability-matrix.md :: "二、Session" (lines 39-57).

Lead's warning is the point of this probe: after the dual-backend fusion a
direct `_rank_sections` read once showed the target section at a high rank,
while the REAL pipeline (`run_plan`) did not surface the target file in
evidence at all. The two readings use different backends/scores and must not
be conflated.

  L1 (user-visible): production `run_plan` evidence + candidate_files.
  L2 (diagnosis only): docs_channel internals -- same-file relative rank,
     matched_terms, and token overlap. Absolute scores NOT comparable to L1.

Run:
    .\\.venv\\Scripts\\python.exe -X utf8 artifacts\\doc_retrieval_replay\\probe_capability_session_storage.py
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

TARGET_FILE = "docs/capability-matrix.md"
TARGET_NEEDLE = "二、Session"
TOP_K = 8
PHRASINGS = (
    ("A", "which session and storage capabilities are supported"),
    ("B", "what does the product support for sessions and persistence"),
)


def _is_target(ev) -> bool:
    hp = str(ev.get("heading_path") or "") + " " + str(ev.get("heading") or "")
    return str(ev.get("path") or "") == TARGET_FILE and TARGET_NEEDLE in hp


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
    return {
        "enabled": docs.get("enabled"),
        "reason": docs.get("reason"),
        "backend": docs.get("backend"),
        "pool": docs.get("section_pool_size"),
        "evidence": evidence,
        "rank_target": rank_t,
        "rank_file_ev": rank_f,
        "file_rank": file_rank,
        "score8": evidence[TOP_K - 1].get("score") if len(evidence) >= TOP_K else None,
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
        hp = str(row.get("heading_path") or "") + " " + heading
        same_file.append((rank, float(row.get("score") or 0.0), heading, row.get("matched_terms")))
        if TARGET_NEEDLE in hp:
            rank_t, score_t, mt_t = rank, float(row.get("score") or 0.0), row.get("matched_terms")

    overlap: dict[str, object] = {}
    for sec in sections:
        if str(sec.get("path") or "") == TARGET_FILE and TARGET_NEEDLE in (
            str(sec.get("heading_path") or "") + str(sec.get("heading") or "")
        ):
            ht, bt = sec.get("heading_tokens") or {}, sec.get("body_tokens") or {}
            qset = set(tokens.keys()) if isinstance(tokens, dict) else set(tokens)
            overlap = {
                "heading": sec.get("heading"),
                "lines": (sec.get("line_start"), sec.get("line_end")),
                "weighted_len": sec.get("weighted_len"),
                "heading_top": ht.most_common(15) if hasattr(ht, "most_common") else dict(ht),
                "body_top": bt.most_common(25) if hasattr(bt, "most_common") else dict(bt),
                "heading_hit": sorted(qset & set(ht.keys())),
                "body_hit": sorted(qset & set(bt.keys())),
                "body_head": str(sec.get("body") or "")[:220].replace("\n", " | "),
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
    with tempfile.TemporaryDirectory(prefix="capsess-") as tmp:
        root = prepare(Path(tmp))
        print("=" * 78)
        print("LAYER 1  real pipeline evidence (user-visible; authoritative)")
        print("=" * 78)
        for label, query in PHRASINGS:
            v = pipeline_view(root, query)
            print(f"\n[{label}] {query}")
            print(f"   enabled={v['enabled']} reason={v['reason']} backend={v['backend']} pool={v['pool']}")
            print(f"   target_section_evidence_rank={v['rank_target']} file_evidence_rank={v['rank_file_ev']} "
                  f"candidate_file_rank={v['file_rank']} rank8_score={v['score8']}")
            for i, ev in enumerate(v["evidence"], start=1):
                mark = "  <== TARGET 二、Session" if _is_target(ev) else ("  <== target file, other section" if _is_file(ev) else "")
                print(f"   {i}. {ev.get('score'):>10.6f} {str(ev.get('path'))[:44]:46s} "
                      f"sec={str(ev.get('heading'))[:30]:32s} mt={ev.get('matched_terms')}{mark}")
            print(f"   candidate_files={v['files']}")

        print()
        print("=" * 78)
        print("LAYER 2  section layer (diagnosis only; scores NOT comparable to L1)")
        print("=" * 78)
        for label, query in PHRASINGS:
            s = section_view(root, query)
            print(f"\n[{label}] {query}")
            print(f"   terms={s['terms']}")
            print(f"   expanded={s['expanded']} applied={s['applied']}")
            print(f"   tokens={s['tokens']}")
            print(f"   pool={s['pool']} ranked={s['ranked']}")
            if s["rank_target"]:
                print(f"   TARGET rank={s['rank_target']} score={s['score_target']:.4f} mt={s['mt_target']}")
                print(f"   rank8={s['rank8']:.4f} gap={s['rank8'] - s['score_target']:+.4f}")
            else:
                print("   TARGET NOT in ranked rows")
            print("   same-file sections:")
            for rank, score, heading, mt in s["same_file"]:
                print(f"      #{rank:3d} {score:.4f} {str(heading)[:46]:48s} mt={mt}")
            ov = s["overlap"]
            print(f"   target={ov.get('heading')} lines={ov.get('lines')} weighted_len={ov.get('weighted_len')}")
            print(f"   heading_hit={ov.get('heading_hit')} body_hit={ov.get('body_hit')}")
            print(f"   heading_tokens={ov.get('heading_top')}")
            print(f"   body_tokens_top={ov.get('body_top')}")
            print(f"   body_head={ov.get('body_head')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
