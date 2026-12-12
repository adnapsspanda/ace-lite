"""Layered diagnosis for `v2-dependency-direction` (round 18, diagnosis only).

Target: docs/dsh-rust-architecture-v2.md :: "3.1 依赖方向" (lines 111-131).

Questions answered with the REAL pipeline (`run_plan`), never a re-implemented
ranker for the user-visible verdict:
  1. Is the miss RECALL_MISS (target file never delivered), EVIDENCE_LOST
     (right section missing from evidence), or intra-file section competition?
  2. Which same-file sections outrank the target, with what matched_terms and
     what score gap to rank 8?
  3. Is it ZERO_OVERLAP? (query tokens vs target section tokens)

`_rank_sections` is used only for same-file relative rank / matched_terms;
absolute scores there are NOT comparable to the real pipeline's evidence.

Run:
    .\\.venv\\Scripts\\python.exe -X utf8 artifacts\\doc_retrieval_replay\\probe_dependency_direction.py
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
TARGET_ANCHOR = "3.1"
TOP_K = 8
PHRASINGS = (
    ("A", "which way may crates depend on each other"),
    ("B", "what is the allowed dependency direction between layers"),
)


def _is_target(ev) -> bool:
    return str(ev.get("path") or "") == TARGET_FILE and str(
        ev.get("heading") or ""
    ).startswith(TARGET_ANCHOR)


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
    rank_31 = next((i for i, e in enumerate(evidence, 1) if _is_target(e)), None)
    rank_file = next((i for i, e in enumerate(evidence, 1) if _is_file(e)), None)
    files = [str(r.get("path") or "") for r in index.get("candidate_files", [])]
    return {
        "enabled": docs.get("enabled"),
        "reason": docs.get("reason"),
        "pool": docs.get("section_pool_size"),
        "evidence": evidence,
        "rank_31": rank_31,
        "rank_file": rank_file,
        "in_files": TARGET_FILE in files,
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
    tokens = dc._build_query_tokens(query=query, terms=expanded)
    rows = dc._rank_sections(sections=sections, query_tokens=tokens, intent_weight=1.0)

    rank_31 = score_31 = mt_31 = None
    same_file = []
    for rank, row in enumerate(rows, start=1):
        if str(row.get("path") or "") != TARGET_FILE:
            continue
        heading = str(row.get("heading") or "")
        same_file.append((rank, float(row.get("score") or 0.0), heading, row.get("matched_terms")))
        if heading.startswith(TARGET_ANCHOR):
            rank_31, score_31, mt_31 = rank, float(row.get("score") or 0.0), row.get("matched_terms")

    # target section raw tokens for the ZERO_OVERLAP question
    overlap: dict[str, object] = {}
    for sec in sections:
        if str(sec.get("path") or "") == TARGET_FILE and str(sec.get("heading") or "").startswith(TARGET_ANCHOR):
            ht = sec.get("heading_tokens") or {}
            bt = sec.get("body_tokens") or {}
            qset = set(tokens) if not hasattr(tokens, "keys") else set(tokens.keys())
            overlap = {
                "heading_tokens_top": ht.most_common(15) if hasattr(ht, "most_common") else dict(ht),
                "body_tokens_top": bt.most_common(20) if hasattr(bt, "most_common") else dict(bt),
                "heading_hit": sorted(qset & set(ht.keys())),
                "body_hit": sorted(qset & set(bt.keys())),
                "weighted_len": sec.get("weighted_len"),
                "body_head": str(sec.get("body") or "")[:160],
            }
            break

    return {
        "terms": terms,
        "expanded": expanded,
        "applied": applied,
        "tokens": list(tokens) if not hasattr(tokens, "keys") else dict(tokens),
        "pool": len(sections),
        "ranked": len(rows),
        "rank_31": rank_31,
        "score_31": score_31,
        "mt_31": mt_31,
        "rank8": float(rows[TOP_K - 1].get("score") or 0.0) if len(rows) >= TOP_K else None,
        "same_file": sorted(same_file, key=lambda r: r[0]),
        "overlap": overlap,
    }


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="depdir-") as tmp:
        root = prepare(Path(tmp))
        print("=" * 78)
        print("LAYER 1  real pipeline evidence (user-visible)")
        print("=" * 78)
        for label, query in PHRASINGS:
            v = pipeline_view(root, query)
            print(f"\n[{label}] {query}")
            print(f"   enabled={v['enabled']} reason={v['reason']} pool={v['pool']} "
                  f"target_section_rank={v['rank_31']} file_first={v['rank_file']} in_files={v['in_files']}")
            for i, ev in enumerate(v["evidence"], start=1):
                mark = "  <== TARGET 3.1" if _is_target(ev) else ("  <== target file, other section" if _is_file(ev) else "")
                print(f"   {i}. {ev.get('score'):>10.6f} {str(ev.get('path'))[:44]:46s} "
                      f"sec={str(ev.get('heading'))[:30]:32s} mt={ev.get('matched_terms')}{mark}")

        print()
        print("=" * 78)
        print("LAYER 2/3  section layer + overlap (relative; scores not comparable to L1)")
        print("=" * 78)
        for label, query in PHRASINGS:
            s = section_view(root, query)
            print(f"\n[{label}] {query}")
            print(f"   terms={s['terms']}")
            print(f"   expanded={s['expanded']} applied={s['applied']}")
            print(f"   tokens={s['tokens']}")
            print(f"   pool={s['pool']} ranked={s['ranked']}")
            if s["rank_31"]:
                print(f"   TARGET 3.1 rank={s['rank_31']} score={s['score_31']:.4f} mt={s['mt_31']}")
                print(f"   rank8={s['rank8']:.4f} gap={s['rank8'] - s['score_31']:+.4f}")
            else:
                print("   TARGET 3.1 NOT in ranked rows (zero/near-zero?)")
            print("   same-file sections:")
            for rank, score, heading, mt in s["same_file"]:
                print(f"      #{rank:3d} {score:.4f} {heading[:46]:48s} mt={mt}")
            ov = s["overlap"]
            print(f"   overlap heading_hit={ov.get('heading_hit')} body_hit={ov.get('body_hit')} "
                  f"weighted_len={ov.get('weighted_len')}")
            print(f"   heading_tokens={ov.get('heading_tokens_top')}")
            print(f"   body_tokens_top={ov.get('body_tokens_top')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
