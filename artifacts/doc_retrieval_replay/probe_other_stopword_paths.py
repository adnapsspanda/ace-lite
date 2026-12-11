"""Does the stopword defect reach the non-docs scoring paths?

The docs channel was fixed by filtering English function words out of the query
tokens that reach BM25. The obvious follow-up question is whether the *other*
scoring paths had the same defect and were simply never noticed.

Three paths matter, and they are checked separately because they fail
differently:

  A. Code channel (rankers/bm25.py). It scores `terms` directly with no stopword
     filter of its own -- so if function words ever reach it, it has the same
     defect. The only gate in front of it is `extract_terms`. Does it hold?

  B. heuristic ranker (rankers/heuristic.py). It *defines* a `_STOPWORDS`
     constant but the scoring loop never reads it. Is that dead code, and does
     it cost anything?

  C. Source-plan chunk ranking. It only accumulates upstream scores and never
     re-scores against the query, so it should be immune. Verified, not assumed.

Output is JSON so the numbers can be quoted without re-deriving them.
"""

from __future__ import annotations

import json
import re
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CORPUS_REPO = Path(r"D:\Dev\dsh-rust")
CORPUS_SHA = "5583019fc913689cfbbca9717e358d2745ca1b2c"

# The questions whose function words were polluting the docs channel.
QUERIES = {
    "doc-crate-inventory": "what crates exist in the workspace",
    "doc-dependency-direction": "which dependency directions between crates are allowed",
    "doc-stage-gate": "which directory is allowed to exist at each stage of the migration",
    "doc-lib-rs-rules": "what are the rules for lib.rs in a crate",
}

FUNCTION_WORDS = frozenset(
    "a an the and or of in on at to for with by is are was were be been being "
    "what which who whom whose how why when where that this these those it its "
    "as from into onto than then there here do does did done can could should "
    "would may might must not no yes if so such we you they he she i me my our "
    "your their also just very much many more most some any all both each few "
    "other another same own only about above below over under again further "
    "once during before after between out up down off".split()
)


def prepare(target: Path) -> Path:
    archive = target / "corpus.zip"
    proc = __import__("subprocess").run(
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
    return corpus


def check_code_channel_terms() -> dict[str, object]:
    """A: what terms actually reach the code-channel BM25?"""
    from ace_lite.index_stage.docs_concept_map import expand_query_terms
    from ace_lite.index_stage.terms import extract_terms

    out: dict[str, object] = {}
    for name, query in QUERIES.items():
        raw = extract_terms(query=query, memory_stage={})
        expanded, _ = expand_query_terms(raw)
        leaked = [t for t in expanded if t in FUNCTION_WORDS]
        out[name] = {
            "extract_terms": raw,
            "after_expansion": expanded,
            "function_words_reaching_bm25": leaked,
        }
    return out


def check_heuristic_stopwords() -> dict[str, object]:
    """B: is the heuristic `_STOPWORDS` constant read anywhere at all?"""
    from ace_lite.rankers import heuristic

    source = Path(heuristic.__file__).read_text(encoding="utf-8")
    body = source.split("__all__")[0]
    # Count references outside its own definition line.
    uses = [
        line.strip()
        for line in body.splitlines()
        if "_STOPWORDS" in line and not line.strip().startswith("_STOPWORDS")
    ]
    return {
        "defined": hasattr(heuristic, "_STOPWORDS"),
        "size": len(getattr(heuristic, "_STOPWORDS", ())),
        "references_in_scoring_body": uses,
        "is_dead_code": not uses,
    }


def check_heuristic_scores_do_not_move() -> dict[str, object]:
    """B2: measure whether heuristic ranking changes if the table were applied.

    Applies the module's own `_STOPWORDS` by hand to the terms, then compares
    the ranked top-10 paths against unfiltered ranking. If the ordering is
    identical, the dead table costs nothing measurable on these queries.
    """
    from ace_lite.rankers.heuristic import _STOPWORDS, rank_candidates_heuristic

    files_map = _build_files_map()
    out: dict[str, object] = {}
    for name, query in QUERIES.items():
        raw = re.findall(r"[a-z0-9_]+", query.lower())
        terms = [t for t in raw if len(t) >= 3]
        filtered = [t for t in terms if t not in _STOPWORDS]
        if not filtered:
            filtered = list(terms)

        base = rank_candidates_heuristic(files_map, terms, min_score=0)
        alt = rank_candidates_heuristic(files_map, filtered, min_score=0)
        base_top = [r["path"] for r in base[:10]]
        alt_top = [r["path"] for r in alt[:10]]
        out[name] = {
            "terms_raw": terms,
            "terms_filtered": filtered,
            "top10_identical": base_top == alt_top,
            "top10_before": base_top,
            "top10_after": alt_top,
        }
    return out


def _build_files_map() -> dict[str, object]:
    """Minimal files_map so the heuristic ranker can be exercised offline."""
    files: dict[str, object] = {}
    for path in (
        "docs/directory-conventions.md",
        "src/ace_lite/index_stage/docs_channel.py",
        "src/ace_lite/rankers/bm25.py",
        "src/ace_lite/rankers/heuristic.py",
        "Cargo.toml",
        "crates/core/src/lib.rs",
    ):
        stem = Path(path).stem
        files[path] = {
            "module": stem,
            "tier": "first_party",
            "language": "python",
            "symbols": [{"name": stem, "qualified_name": stem}],
            "imports": [],
        }
    return files


def check_chunk_ranking_immunity() -> dict[str, object]:
    """C: chunk ranking only accumulates upstream scores, so it is immune."""
    src = (ROOT / "src/ace_lite/source_plan/chunk_ranking.py").read_text(encoding="utf-8")
    body = src.split("def pack_source_plan_chunks")[0]
    return {
        "scores_against_query_terms": any(
            token in body for token in ("query", "terms", "bm25", "stopword")
        ),
        "note": "rank_source_plan_chunks accumulates candidate/test_signal scores only",
    }


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_other_stopword_paths.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    report = {
        "A_code_channel_terms": check_code_channel_terms(),
        "B_heuristic_dead_table": check_heuristic_stopwords(),
        "B2_heuristic_ranking_delta": check_heuristic_scores_do_not_move(),
        "C_chunk_ranking": check_chunk_ranking_immunity(),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print("== A: function words reaching the CODE channel ==")
    for name, row in report["A_code_channel_terms"].items():
        print(f"  {name:28} leaked={row['function_words_reaching_bm25']}")
        print(f"  {'':28} terms={row['after_expansion']}")
    print("== B: heuristic _STOPWORDS ==")
    b = report["B_heuristic_dead_table"]
    print(f"  defined={b['defined']} size={b['size']} dead={b['is_dead_code']}")
    print("== B2: would applying it change top-10 order? ==")
    for name, row in report["B2_heuristic_ranking_delta"].items():
        print(f"  {name:28} identical={row['top10_identical']}")
    print("== C: chunk ranking ==")
    print(f"  scores_against_query={report['C_chunk_ranking']['scores_against_query_terms']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
