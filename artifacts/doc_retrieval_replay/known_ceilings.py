"""Known ceilings: one command that re-verifies every exhaustion claim.

Six rounds of experiments (T-02, M3, N2, R, S1, S2) each ruled something out.
Those rulings are only worth anything while they remain reproducible, and an
"we already tried that" note in a markdown file is not evidence. This re-measures
the load-bearing numbers and compares them against the recorded values, so a
future change that moves one of them is visible immediately.

Exit code is non-zero if any ceiling no longer holds (which is good news to
investigate, but must not pass silently).
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CORPUS_REPO = Path(r"D:\Dev\dsh-rust")
CORPUS_SHA = "5583019fc913689cfbbca9717e358d2745ca1b2c"

# The numbers this project has recorded as ceilings. Tolerance is exact for
# ranks and counts; scores drift only if the engine changes.
#
# Note on `docs_dependency_direction_full_pool_rank`: M3's Chinese tokenisation
# fix moved this from 321 to 2, and the stopword filter then moved it to 1. The
# 321 in the older T-03 write-up describes the state before either fix and is
# kept there as history, not as a live ceiling.
#
# The three docs ranks below were all moved by the stopword filter. That change
# also invalidated the recorded ruling on WS-D ("ranking quality is exhausted"):
# D3, the table/body hypothesis, was never actually implemented -- the script
# defines it in a docstring but only runs D1 and D2 -- and the M5 stemming probe
# covers the six code cases, never `doc-crate-inventory`. The real defect was
# that the query's own function words entered BM25 and outscored the content
# words. See DOC_RETRIEVAL_STOPWORD_FIX_2026-12-11.md.
#
# The stemming fix then moved two ceilings again: inventory 15 -> 8 and the
# zero-token-overlap symbol count 5 -> 3. The old stem stripped "es" from every
# plural (crates -> crat, rules -> rul, named -> nam), producing non-words that
# substring-matched unrelated paths. See DOC_RETRIEVAL_STEM_FIX_2026-12-12.md.
CEILINGS: dict[str, object] = {
    "docs_crate_inventory_full_pool_rank": 8,
    "docs_dependency_direction_full_pool_rank": 1,
    "docs_stage_gate_full_pool_rank": 3,
    "doc_lib_rs_rules_rank_under_general": 0,
    "doc_lib_rs_rules_rank_under_doc_intent": 1,
    "symbol_cases_with_zero_token_overlap": 3,
    "symbol_case_count": 6,
}


def prepare(target: Path) -> Path:
    archive = target / "c.zip"
    proc = subprocess.run(
        ["git", "-C", str(CORPUS_REPO), "archive", "-o", str(archive), CORPUS_SHA],
        capture_output=True,
        text=True,
    )
    if proc.returncode != 0:
        raise SystemExit(f"git archive failed: {proc.stderr}")
    corpus = target / "corpus"
    corpus.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(corpus)
    if not (corpus / "docs" / "directory-conventions.md").is_file():
        raise SystemExit("corpus extraction incomplete")
    return corpus


def full_pool_rank(root: Path, *, query: str, path: str, anchor: str) -> int:
    """Rank of a docs section over the whole loaded pool, production ranker."""
    import ace_lite.index_stage.docs_channel as dc
    from ace_lite.index_stage.docs_concept_map import expand_query_terms
    from ace_lite.index_stage.terms import extract_terms

    sections, *_ = dc._load_sections(
        root=root, max_files=160, max_section_chars=2600
    )
    terms = [str(t) for t in extract_terms(query=query, memory_stage={})]
    expanded, _applied = expand_query_terms(terms)
    tokens = dc._build_query_tokens(query=query, terms=expanded)
    rows = dc._rank_sections(
        sections=sections, query_tokens=tokens, intent_weight=1.0
    )
    for idx, row in enumerate(rows):
        if str(row.get("path") or "") != path:
            continue
        heading = str(row.get("heading_path") or "") + " " + str(row.get("heading") or "")
        if anchor in heading:
            return idx + 1
    return 0


def file_rank(root: Path, *, query: str, path: str, policy: str | None) -> int:
    from ace_lite.cli_app.orchestrator_factory import run_plan

    kwargs = {"retrieval_policy": policy} if policy else {}
    index = run_plan(
        root=root,
        repo="dsh-rust",
        skills_dir=str(root / "skills"),
        top_k_files=8,
        chunk_disclosure="refs",
        query=query,
        **kwargs,
    )["index"]
    files = [str(r.get("path") or "") for r in index.get("candidate_files", [])]
    return files.index(path) + 1 if path in files else 0


def symbol_token_overlap(root: Path) -> tuple[int, int]:
    """How many of the tracked symbols share no token with their question."""
    from ace_lite.chunking.scoring import _symbol_tokens
    from ace_lite.index_stage.terms import extract_terms

    cases = (
        ("enqueue_response", "where are outbound responses queued so that a full notification queue cannot block a reply"),
        ("consume", "what rejects an approval response whose argument digest changed after the request was raised"),
        ("TailPolicy", "how does the jsonl event store decide what to do with a truncated last line"),
        ("decode_zstd_file", "how are old compressed session logs decoded frame by frame"),
        ("main_with", "how does the cli wire config, profile and sessions together at startup"),
        ("ApprovalRegistry", "how long does a pending approval stay valid before it expires"),
    )
    zero = 0
    for symbol, query in cases:
        terms = {str(t) for t in extract_terms(query=query, memory_stage={})}
        if not (_symbol_tokens(symbol) & terms):
            zero += 1
    return zero, len(cases)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: known_ceilings.py <output.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    import tempfile

    measured: dict[str, object] = {}
    with tempfile.TemporaryDirectory(prefix="ceil-") as tmp:
        root = prepare(Path(tmp))
        docs_path = "docs/directory-conventions.md"

        measured["docs_crate_inventory_full_pool_rank"] = full_pool_rank(
            root, query="what crates exist in the workspace", path=docs_path, anchor="2.1"
        )
        measured["docs_dependency_direction_full_pool_rank"] = full_pool_rank(
            root,
            query="which dependency directions between crates are allowed",
            path=docs_path,
            anchor="3. 依赖方向",
        )
        measured["docs_stage_gate_full_pool_rank"] = full_pool_rank(
            root,
            query="which directory is allowed to exist at each stage of the migration",
            path=docs_path,
            anchor="7. 阶段门",
        )
        q_lib = "what are the rules for lib.rs in a crate"
        measured["doc_lib_rs_rules_rank_under_general"] = file_rank(
            root, query=q_lib, path=docs_path, policy="general"
        )
        measured["doc_lib_rs_rules_rank_under_doc_intent"] = file_rank(
            root, query=q_lib, path=docs_path, policy="doc_intent"
        )
        zero, total = symbol_token_overlap(root)
        measured["symbol_cases_with_zero_token_overlap"] = zero
        measured["symbol_case_count"] = total

    mismatches = {
        key: (CEILINGS[key], measured.get(key))
        for key in CEILINGS
        if measured.get(key) != CEILINGS[key]
    }

    report = {"recorded": CEILINGS, "measured": measured, "mismatches": mismatches}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"{'ceiling':44} {'recorded':>9} {'measured':>9}")
    for key in CEILINGS:
        flag = "" if key not in mismatches else "   <<< CHANGED"
        print(f"{key:44} {str(CEILINGS[key]):>9} {str(measured.get(key)):>9}{flag}")

    if mismatches:
        print("\nCEILINGS CHANGED -- re-check the ruling that depended on them")
        return 1
    print("\nall recorded ceilings still hold")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
