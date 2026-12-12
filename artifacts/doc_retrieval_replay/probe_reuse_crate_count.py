"""Why does `v2-reuse-crate-count` never deliver its target section?

The case wants `docs/dsh-reuse-policy.md :: 1.3 crate 数量对账`. The file itself
surfaces, but the section does not. This probe answers the layering question the
way the charter demands: **read what the real pipeline reports**, then use the
channel internals only to get `matched_terms` and same-file relative rank.

Measurement rules learned the hard way in this project:
  * never re-implement ranking -- `run_plan` is the source of truth for what a
    user actually gets;
  * a file-level verdict (`target in evidence`) hides a section-level miss, so
    every evidence hit is printed with its `heading` for inspection;
  * scores from the two read paths are NOT comparable (the real pipeline adds
    intent weighting and section evidence); only relative conclusions transfer.

Run:
    .\\.venv\\Scripts\\python.exe -X utf8 artifacts\\doc_retrieval_replay\\probe_reuse_crate_count.py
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

TARGET = "docs/dsh-reuse-policy.md"
TARGET_ANCHOR = "1.3"
TOP_K = 8
PHRASINGS = (
    ("A", "how many crates are there really"),
    ("B", "why do the reported crate counts disagree"),
)


def real_pipeline(root: Path, query: str) -> dict[str, object]:
    """What a user actually receives, per the production orchestrator."""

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
    return {
        "enabled": docs.get("enabled"),
        "reason": docs.get("reason"),
        "section_pool_size": docs.get("section_pool_size"),
        "evidence": evidence,
        "candidate_files": [str(r.get("path") or "") for r in index.get("candidate_files", [])],
    }


def section_layer(root: Path, query: str) -> dict[str, object]:
    """Same-file relative rank + matched_terms. Used for diagnosis only."""

    from ace_lite.index_stage import docs_channel as dc  # noqa: PLC0415
    from ace_lite.index_stage.docs_concept_map import expand_query_terms  # noqa: PLC0415
    from ace_lite.index_stage.terms import extract_terms  # noqa: PLC0415

    # `_load_sections` is a small internal helper with three positional results.
    loaded = dc._load_sections(root=root, max_files=160, max_section_chars=2600)
    sections = loaded[0] if isinstance(loaded, tuple) else loaded

    terms = [str(t) for t in extract_terms(query=query, memory_stage={})]
    expanded, applied = expand_query_terms(terms)
    tokens = dc._build_query_tokens(query=query, terms=expanded)
    rows = dc._rank_sections(sections=sections, query_tokens=tokens, intent_weight=1.0)

    target_sections: list[dict[str, object]] = []
    for rank, row in enumerate(rows, start=1):
        if str(row.get("path") or "") != TARGET:
            continue
        heading_path = str(row.get("heading_path") or "") + " " + str(row.get("heading") or "")
        target_sections.append(
            {
                "rank": rank,
                "score": row.get("score"),
                "heading": row.get("heading"),
                "heading_path": row.get("heading_path"),
                "matched_terms": row.get("matched_terms"),
                "is_target": TARGET_ANCHOR in heading_path,
            }
        )
    return {
        "terms": terms,
        "expanded": expanded,
        "applied": applied,
        "tokens": list(tokens) if not hasattr(tokens, "keys") else dict(tokens),
        "pool_size": len(sections),
        "ranked_rows": len(rows),
        "top8": [
            {
                "rank": i + 1,
                "score": r.get("score"),
                "path": r.get("path"),
                "heading": r.get("heading"),
                "matched_terms": r.get("matched_terms"),
            }
            for i, r in enumerate(rows[:TOP_K])
        ],
        "rank8_score": rows[TOP_K - 1].get("score") if len(rows) >= TOP_K else None,
        "target_file_sections": sorted(target_sections, key=lambda r: r["rank"]),
    }


def token_density(root: Path) -> dict[str, object]:
    """Why does 1.6 beat 1.3? Compare same-file sections on the shared token."""

    from ace_lite.index_stage import docs_channel as dc  # noqa: PLC0415

    loaded = dc._load_sections(root=root, max_files=160, max_section_chars=2600)
    sections = loaded[0] if isinstance(loaded, tuple) else loaded
    out: dict[str, object] = {}
    for sec in sections:
        if str(sec.get("path") or "") != TARGET:
            continue
        heading = str(sec.get("heading") or "")
        if not (heading.startswith("1.3") or heading.startswith("1.6")):
            continue
        body_tokens = sec.get("body_tokens") or {}
        out[heading] = {
            "weighted_len": sec.get("weighted_len"),
            "crate_count": body_tokens.get("crate") if hasattr(body_tokens, "get") else None,
            "body": str(sec.get("body") or "")[:80],
        }
    return out


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="reuse-diag-") as tmp:
        root = prepare(Path(tmp))

        print("=" * 78)
        print("LAYER 1/2  real pipeline (this is what a user receives)")
        print("=" * 78)
        for label, query in PHRASINGS:
            rp = real_pipeline(root, query)
            print(f"\n[{label}] {query}")
            print(f"   docs.enabled={rp['enabled']} reason={rp['reason']} "
                  f"section_pool_size={rp['section_pool_size']}")
            for i, ev in enumerate(rp["evidence"], start=1):
                is_file = str(ev.get("path") or "") == TARGET
                is_section = is_file and TARGET_ANCHOR in (
                    str(ev.get("heading_path") or "") + str(ev.get("heading") or "")
                )
                mark = "  <== TARGET SECTION" if is_section else ("  <== target file, WRONG section" if is_file else "")
                print(
                    f"   {i}. {ev.get('score'):>10.6f} {str(ev.get('path'))[:44]:46s} "
                    f"sec={str(ev.get('heading'))[:26]:28s} mt={ev.get('matched_terms')}{mark}"
                )
            in_files = TARGET in rp["candidate_files"]
            print(f"   target file in candidate_files: {in_files}")

        print()
        print("=" * 78)
        print("LAYER 3  section layer (diagnosis only -- scores NOT comparable to above)")
        print("=" * 78)
        for label, query in PHRASINGS:
            sl = section_layer(root, query)
            target = next((r for r in sl["target_file_sections"] if r["is_target"]), None)
            print(f"\n[{label}] {query}")
            print(f"   terms   : {sl['terms']}")
            print(f"   tokens  : {sl['tokens']}")
            print(f"   pool={sl['pool_size']} ranked={sl['ranked_rows']}")
            if target:
                gap = float(sl["rank8_score"]) - float(target["score"])
                print(
                    f"   TARGET 1.3 -> rank {target['rank']}/{sl['ranked_rows']} "
                    f"score={target['score']:.4f} mt={target['matched_terms']}"
                )
                print(f"   rank8 score={sl['rank8_score']:.4f}  gap={gap:+.4f}")
            else:
                print("   TARGET 1.3 not found in ranked rows at all")
            print("   same-file sections ahead of / near target:")
            for row in sl["target_file_sections"]:
                if row["is_target"]:
                    continue
                if row["rank"] <= (target["rank"] if target else 0):
                    print(f"      #{row['rank']:3d} {row['score']:.4f} {str(row['heading'])[:44]:46s} mt={row['matched_terms']}")

        print()
        print("=" * 78)
        print("LAYER 4  term frequency: why 1.6 outranks 1.3 on the shared token")
        print("=" * 78)
        for heading, info in token_density(root).items():
            print(f"   {heading[:46]:48s} weighted_len={info['weighted_len']} crate_count={info['crate_count']}")
            print(f"      body: {info['body']!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
