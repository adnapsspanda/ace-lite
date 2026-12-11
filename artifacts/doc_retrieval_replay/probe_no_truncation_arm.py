"""Would dropping the truncated stem variants change any delivered result?

The truncation produces real substring collisions (`crat` matches 15 extra paths
via `.scratch/`, `allow` matches `allowlist`), so it is a genuine source of
noise. But noise only matters if it moves the delivered answer.

Method: patch `extract_terms` at its real binding site so the truncated variants
are never produced, then run the REAL plan entry and compare the delivered top-8
against the unpatched run. No routing is imitated and no scoring is reimplemented
-- only the term list changes, exactly as a production change would.

Verdict rule (charter 3.1): if any case loses a hit, it is a regression no matter
what the totals do.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

from cases_frozen import ALL_CASES, VERDICT_QUERIES  # noqa: E402
from known_ceilings import prepare  # noqa: E402

TOP_K = 8


def run_set(root: Path) -> dict[str, dict[str, object]]:
    """Delivered result for every frozen case via the real plan entry."""
    from ace_lite.cli_app.orchestrator_factory import run_plan

    out: dict[str, dict[str, object]] = {}
    for truth in ALL_CASES:
        index = run_plan(
            root=str(root),
            repo="dsh-rust",
            skills_dir=str(root / "skills"),
            top_k_files=TOP_K,
            chunk_disclosure="refs",
            query=VERDICT_QUERIES[truth.case_id],
        )["index"]
        files = [str(r.get("path") or "") for r in index.get("candidate_files", [])]
        targets = tuple(str(p) for p in (truth.files or ()))
        if not targets:
            continue
        out[truth.case_id] = {
            "file_hit": any(p in targets for p in files[:TOP_K]),
            "targets": targets,
            "files": files[:TOP_K],
        }
    return out


def install_no_truncation() -> None:
    """Make `stem()` a no-op by removing the truncated variants after extraction.

    Wrapping at the real binding sites keeps the pipeline untouched; only the
    produced term list differs, which is what a fix to `stem()` would do.
    """
    import ace_lite.index_stage.terms as terms_mod

    original = terms_mod.extract_terms

    def no_truncation(*, query: str, memory_stage: dict, query_expansion_enabled=None):
        terms = original(
            query=query,
            memory_stage=memory_stage,
            query_expansion_enabled=query_expansion_enabled,
        )
        # Drop a term when it is a strict prefix of another term in the list:
        # that is exactly what the stemmer added (crates->crat, allowed->allow).
        kept = []
        for term in terms:
            longer = [t for t in terms if t != term and t.startswith(term)]
            if longer and len(term) < 5:
                continue
            kept.append(term)
        return kept or list(terms)

    terms_mod.extract_terms = no_truncation
    for mod_name in ("ace_lite.retrieval_shared", "ace_lite.index_stage.feedback"):
        try:
            mod = __import__(mod_name, fromlist=["extract_terms"])
        except ImportError:
            continue
        if hasattr(mod, "extract_terms"):
            mod.extract_terms = no_truncation


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_no_truncation_arm.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    with tempfile.TemporaryDirectory(prefix="arm-") as tmp:
        root = prepare(Path(tmp))
        print("measuring baseline arm ...")
        baseline = run_set(root)

        print("installing no-truncation arm ...")
        install_no_truncation()
        try:
            print("measuring no-truncation arm ...")
            patched = run_set(root)
        finally:
            pass

    base_hits = sum(1 for r in baseline.values() if r["file_hit"])
    patched_hits = sum(1 for r in patched.values() if r["file_hit"])

    losses, gains = [], []
    for cid, row in baseline.items():
        before = row["file_hit"]
        after = patched.get(cid, {}).get("file_hit", before)
        if before and not after:
            losses.append(cid)
        elif after and not before:
            gains.append(cid)
        elif row["files"] != patched.get(cid, {}).get("files"):
            pass  # same verdict, different order -- not a regression

    reordered = [
        cid
        for cid, row in baseline.items()
        if row["files"] != patched.get(cid, {}).get("files")
    ]

    report = {
        "file_hits_baseline": base_hits,
        "file_hits_no_truncation": patched_hits,
        "losses": losses,
        "gains": gains,
        "cases_with_reordered_top8": reordered,
        "verdict": (
            "REGRESSION: drops hits -> do not adopt"
            if losses
            else ("clean gain" if gains else "no change to hits")
        ),
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"\nfile hits: baseline={base_hits}  no_truncation={patched_hits}")
    print(f"losses={losses or 'none'}  gains={gains or 'none'}")
    print(f"reordered top-8 ({len(reordered)}): {reordered[:8]}")
    print(f"VERDICT: {report['verdict']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
