"""Is `1.6` the ONLY thing blocking `1.3` in `reuse-crate-count`?

Round 16 found the miss is at the section layer: the target section `1.3` has
`matched_terms=['crate']` (so it is not a zero-overlap case), but the SAME file's
`1.6 "199 个 crate" 的真实规模` outranks it (#10 vs #20) because `crate` occurs 10
times there versus 4 times in `1.3`, at nearly identical length.

That raises a falsifiable prediction. If `1.6` is the only thing ahead of `1.3`,
then deleting just that one section should move `1.3` into the top 8. If `1.3`
still misses, then `1.9` (#17) and `1.4` (#19) also compete for the same token
and removing one section cannot help.

Design (per the charter and the lead's instruction):
  * TWO independent cold corpora, each from its own `git archive 5583019`
    extraction. Never touch the working tree; never reuse one corpus for both
    arms (candidate caches would cross-contaminate).
  * arm A = pristine. arm B = pristine minus exactly lines 105-127 of
    `docs/dsh-reuse-policy.md` (the `### 1.6` heading through the line before
    `### 1.7`). Nothing else changes.
  * Read the result the way a user does: the production `run_plan` evidence
    list. `_rank_sections` is used only for same-file relative rank, and its
    absolute scores are never compared with the pipeline's.

Run:
    .\\.venv\\Scripts\\python.exe -X utf8 artifacts\\doc_retrieval_replay\\probe_remove_16_section.py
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

TARGET_FILE = "docs/dsh-reuse-policy.md"
TARGET_ANCHOR = "1.3"
REMOVED_ANCHOR = "1.6"
# `### 1.6` at line 105 through line 127 (the line before `### 1.7` at 128).
REMOVE_START = 105
REMOVE_END = 127
TOP_K = 8
PHRASINGS = (
    ("A", "how many crates are there really"),
    ("B", "why do the reported crate counts disagree"),
)


def build_corpus(tmpdir: str, *, remove_16: bool) -> Path:
    """Fresh, independent cold corpus. arm B deletes exactly one section."""

    root = prepare(Path(tmpdir))
    path = root / TARGET_FILE
    if remove_16:
        lines = path.read_text(encoding="utf-8").splitlines(keepends=True)
        before = len(lines)
        removed = lines[REMOVE_START - 1 : REMOVE_END]
        head = "".join(lines[: REMOVE_START - 1])
        tail = "".join(lines[REMOVE_END:])
        path.write_text(head + tail, encoding="utf-8")
        after = len(tail and (head + tail).splitlines())
        print(f"   [arm B] {TARGET_FILE}: {before} lines -> {after} lines "
              f"(removed {len(removed)} lines: {REMOVE_START}-{REMOVE_END})")
        assert any(REMOVED_ANCHOR in ln for ln in removed), "1.6 heading not in removed range"
        assert not any(f"### {REMOVED_ANCHOR}" in ln for ln in (head + tail).splitlines()), \
            "1.6 heading still present after removal"
        assert any(f"### {TARGET_ANCHOR} " in ln for ln in (head + tail).splitlines()), \
            "1.3 heading was removed by mistake"
    return root


def pipeline_view(root: Path, query: str) -> dict[str, object]:
    """What the user receives: production evidence with heading visible."""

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

    rank_13 = None
    rank_16 = None
    rank_file = None
    for i, ev in enumerate(evidence, start=1):
        if str(ev.get("path") or "") != TARGET_FILE:
            continue
        if rank_file is None:
            rank_file = i
        heading = str(ev.get("heading") or "")
        if heading.startswith(TARGET_ANCHOR):
            rank_13 = i
        if heading.startswith(REMOVED_ANCHOR):
            rank_16 = i

    return {
        "evidence": evidence,
        "rank_13": rank_13,
        "rank_16": rank_16,
        "rank_file": rank_file,
        "in_candidate_files": TARGET_FILE in [
            str(r.get("path") or "") for r in index.get("candidate_files", [])
        ],
    }


def section_view(root: Path, query: str) -> dict[str, object]:
    """Same-file relative rank only. Absolute scores are not comparable."""

    from ace_lite.index_stage import docs_channel as dc  # noqa: PLC0415
    from ace_lite.index_stage.docs_concept_map import expand_query_terms  # noqa: PLC0415
    from ace_lite.index_stage.terms import extract_terms  # noqa: PLC0415

    loaded = dc._load_sections(root=root, max_files=160, max_section_chars=2600)
    sections = loaded[0] if isinstance(loaded, tuple) else loaded
    expanded, _ = expand_query_terms(
        [str(t) for t in extract_terms(query=query, memory_stage={})]
    )
    tokens = dc._build_query_tokens(query=query, terms=expanded)
    rows = dc._rank_sections(sections=sections, query_tokens=tokens, intent_weight=1.0)

    rank_13 = None
    score_13 = None
    same_file: list[tuple[int, float, str, object]] = []
    for rank, row in enumerate(rows, start=1):
        if str(row.get("path") or "") != TARGET_FILE:
            continue
        heading = str(row.get("heading") or "")
        same_file.append((rank, float(row.get("score") or 0.0), heading, row.get("matched_terms")))
        if heading.startswith(TARGET_ANCHOR):
            rank_13 = rank
            score_13 = float(row.get("score") or 0.0)

    return {
        "rank_13": rank_13,
        "score_13": score_13,
        "rank8_score": float(rows[TOP_K - 1].get("score") or 0.0) if len(rows) >= TOP_K else None,
        "same_file": sorted(same_file, key=lambda r: r[0]),
        "pool_size": len(sections),
    }


def main() -> int:
    print("=" * 78)
    print("Building TWO independent cold corpora (git archive 5583019)")
    print("=" * 78)
    verdict_rows: list[dict[str, object]] = []
    with tempfile.TemporaryDirectory(prefix="arm-base-") as t1, \
         tempfile.TemporaryDirectory(prefix="arm-no16-") as t2:
        print("   [arm A] pristine")
        base_root = build_corpus(t1, remove_16=False)
        no16_root = build_corpus(t2, remove_16=True)

        print()
        print("=" * 78)
        print("REAL PIPELINE: where does 1.3 land in evidence (top 8)?")
        print("=" * 78)
        for label, query in PHRASINGS:
            a = pipeline_view(base_root, query)
            b = pipeline_view(no16_root, query)
            verdict_rows.append({"label": label, "query": query, "a": a, "b": b})
            print(f"\n[{label}] {query}")
            print(f"   arm A (pristine): 1.3_rank={a['rank_13']}  1.6_rank={a['rank_16']}  "
                  f"file_first_rank={a['rank_file']}  in_candidates={a['in_candidate_files']}")
            print(f"   arm B (no 1.6)  : 1.3_rank={b['rank_13']}  1.6_rank={b['rank_16']}  "
                  f"file_first_rank={b['rank_file']}  in_candidates={b['in_candidate_files']}")
            print("   arm B evidence:")
            for i, ev in enumerate(b["evidence"], start=1):
                hit = str(ev.get("path") or "") == TARGET_FILE
                mark = "  <== TARGET FILE" if hit else ""
                print(f"      {i}. {ev.get('score'):>10.6f} {str(ev.get('path'))[:44]:46s} "
                      f"sec={str(ev.get('heading'))[:26]:28s} mt={ev.get('matched_terms')}{mark}")

        print()
        print("=" * 78)
        print("SECTION LAYER: same-file competition before/after (relative only)")
        print("=" * 78)
        for label, query in PHRASINGS:
            a = section_view(base_root, query)
            b = section_view(no16_root, query)
            print(f"\n[{label}] {query}   pool={a['pool_size']}->{b['pool_size']}")
            ta, tb = a["rank_13"], b["rank_13"]
            print(f"   1.3 rank: {ta} -> {tb}")
            print(f"   1.3 score: {a['score_13']:.4f} -> {b['score_13']:.4f}")
            print(f"   rank8 threshold score: {a['rank8_score']:.4f} -> {b['rank8_score']:.4f}")
            if tb and b["rank8_score"]:
                gap = b["rank8_score"] - (b["score_13"] or 0.0)
                print(f"   after removal, 1.3 vs rank8 gap = {gap:+.4f}")
            print("   same-file sections in arm B (rank, score, heading):")
            for rank, score, heading, mt in b["same_file"][:6]:
                print(f"      #{rank:3d} {score:.4f} {heading[:44]:46s} mt={mt}")

    print()
    print("=" * 78)
    print("VERDICT (computed, not filled in by hand)")
    print("=" * 78)
    any_entered = False
    for row in verdict_rows:
        a, b = row["a"], row["b"]
        entered = b["rank_13"] is not None
        any_entered = any_entered or entered
        print(f"   [{row['label']}] 1.3 in top8 after removing 1.6: {entered}"
              f"   (evidence rank: {a['rank_13']} -> {b['rank_13']})")
    print()
    if any_entered:
        print("   => 1.6 was the blocker (at least for the phrasing that entered).")
    else:
        print("   => 1.6 was NOT the only blocker: removing it did not deliver 1.3.")
        print("      Same-file sections that took over are visible in the arm B listing")
        print("      above (1.9 / 1.4 / 0. 一句话结论 all carry the same 'crate' token).")
        print("      CONCLUSION: section-internal term-frequency competition is not a")
        print("      single-section problem, so a 'dedupe same-file sections' fix (D1)")
        print("      cannot help this case.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
