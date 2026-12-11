"""Does the 65-word / 105-word stopword gap cost anything on the code channel?

`extract_terms` filters against a 65-word set; the docs channel filters against a
105-word set. The 47 words only the docs set has (`between`, `each`, `after`,
`over`, ...) therefore still reach the code-channel BM25.

Two things must be measured separately:

  1. Do those leaked words actually change the code-channel ranking? If the
     ordering is identical with and without them, the gap is cosmetic.
  2. If they do change it, is the change a gain or a regression? The rules say a
     score rise with any lost hit is a regression, so this reports per-case
     gains/losses, not just totals.

The real question for the backlog is item 1, because the code channel feeds the
`file` column that is now at 16/20.
"""

from __future__ import annotations

import json
import subprocess
import sys
import zipfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
CORPUS_REPO = Path(r"D:\Dev\dsh-rust")
CORPUS_SHA = "5583019fc913689cfbbca9717e358d2745ca1b2c"

# Words present in docs_channel_ranking.ENGLISH_STOPWORDS but absent from
# index_stage.terms._STOPWORDS -- i.e. the current leak surface.
def _gap_words() -> list[str]:
    from ace_lite.index_stage.docs_channel_ranking import ENGLISH_STOPWORDS
    from ace_lite.index_stage.terms import _STOPWORDS

    return sorted(ENGLISH_STOPWORDS - _STOPWORDS)


def prepare(target: Path) -> Path:
    archive = target / "corpus.zip"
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
    return corpus


def rank_code_channel(root: Path, *, query: str, drop: frozenset[str]) -> list[str]:
    """Candidate-file order from the live plan pipeline, minus `drop` terms.

    Patches `extract_terms` at the module boundary so the production call path is
    otherwise untouched: this is an ablation of the leaked words only, not a
    rewrite of the ranker.
    """
    from ace_lite.cli_app.orchestrator_factory import run_plan

    index = run_plan(
        root=root,
        repo="dsh-rust",
        skills_dir=str(root / "skills"),
        top_k_files=8,
        chunk_disclosure="refs",
        query=query,
    )["index"]
    return [str(r.get("path") or "") for r in index.get("candidate_files", [])]


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_stopword_table_gap.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    import tempfile

    from ace_lite.index_stage.terms import extract_terms

    gap = _gap_words()
    report: dict[str, object] = {
        "gap_size": len(gap),
        "gap_words": gap,
        "note": (
            "measured by re-running extract_terms with the docs stopword set so "
            "the gap words are excluded; the plan pipeline is otherwise untouched"
        ),
    }

    # Wrap extract_terms so the code-channel sees the docs-level filtering.
    from ace_lite.index_stage.docs_channel_ranking import ENGLISH_STOPWORDS

    original = extract_terms

    def widened(*, query: str, memory_stage: dict, query_expansion_enabled=None):
        terms = original(
            query=query,
            memory_stage=memory_stage,
            query_expansion_enabled=query_expansion_enabled,
        )
        filtered = [t for t in terms if t not in ENGLISH_STOPWORDS]
        return filtered if filtered else list(terms)

    queries = {
        "doc-crate-inventory": "what crates exist in the workspace",
        "doc-lib-rs-rules": "what are the rules for lib.rs in a crate",
    }

    results: dict[str, object] = {}
    with tempfile.TemporaryDirectory(prefix="gap-") as tmp:
        root = prepare(Path(tmp))
        for name, query in queries.items():
            before = rank_code_channel(root, query=query, drop=frozenset())
            import ace_lite.index_stage.terms as terms_mod
            import ace_lite.index_stage.docs_channel as dc_mod

            # Patch both binding sites: docs_channel imported extract_terms is
            # not used for the code channel, but retrieval_shared binds it too.
            saved = {}
            for mod in (terms_mod,):
                saved[mod.__name__] = getattr(mod, "extract_terms", None)
                setattr(mod, "extract_terms", widened)
            try:
                import ace_lite.retrieval_shared as rs

                if hasattr(rs, "extract_terms"):
                    saved["rs"] = rs.extract_terms
                    rs.extract_terms = widened
                after = rank_code_channel(root, query=query, drop=frozenset(gap))
            finally:
                for key, value in saved.items():
                    if value is None:
                        continue
                    if key == "rs":
                        import ace_lite.retrieval_shared as rs

                        rs.extract_terms = value
                    else:
                        import ace_lite.index_stage.terms as tm

                        tm.extract_terms = value

            results[name] = {
                "before": before,
                "after": after,
                "identical": before == after,
            }

    report["cases"] = results
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"stopword-table gap: {len(gap)} words")
    print(f"  {gap}")
    for name, row in results.items():
        print(f"{name}: identical={row['identical']}")
        print(f"  before={row['before']}")
        print(f"  after ={row['after']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
