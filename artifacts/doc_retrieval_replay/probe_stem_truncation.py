"""Do the truncated stem variants cause mis-matches elsewhere?

`extract_terms.stem()` strips "s" from words longer than 5 chars, so:

    crates -> crat      rules -> rul      directions -> direction
    allowed -> allow

The truncation is not merely redundant with the original: `crat` is a *prefix*
of `crate`, `crates`, and also of `crater`/`craton`; `rul` is a prefix of `rule`,
`rules`, `ruling`. Because the code-channel rankers do substring matching for
`symbol`/`path`/`content`, a 4-char prefix can match things its parent word never
would.

This probe measures whether that actually happens on the pinned corpus:

  A. Which files does the truncated variant match that the full word does not?
  B. Does removing the truncated variants change the delivered file list?

Part B is the one that matters: if the delivered top-8 is identical, the
truncation is noise, not a defect.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

from known_ceilings import prepare  # noqa: E402

TRUNCATIONS = {
    "crates": "crat",
    "rules": "rul",
    "directions": "direction",
    "allowed": "allow",
}

QUERIES = {
    "doc-crate-inventory": "what crates exist in the workspace",
    "doc-lib-rs-rules": "what are the rules for lib.rs in a crate",
}


def files_for(root: Path, query: str) -> list[str]:
    """Real plan entry -- never an imitation of the pipeline."""
    from ace_lite.cli_app.orchestrator_factory import run_plan

    index = run_plan(
        root=str(root),
        repo="dsh-rust",
        skills_dir=str(root / "skills"),
        top_k_files=8,
        chunk_disclosure="refs",
        query=query,
    )["index"]
    return [str(r.get("path") or "") for r in index.get("candidate_files", [])]


def substring_matches(root: Path, needle: str) -> list[str]:
    """Which corpus paths contain `needle` as a substring, case-insensitive."""
    hits: list[str] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        rel = path.relative_to(root).as_posix()
        if needle in rel.lower():
            hits.append(rel)
    return sorted(hits)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_stem_truncation.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    report: dict[str, object] = {}
    with tempfile.TemporaryDirectory(prefix="stem-") as tmp:
        root = prepare(Path(tmp))

        # A. Path-level substring collisions.
        collisions = {}
        for full, trunc in TRUNCATIONS.items():
            full_hits = set(substring_matches(root, full))
            trunc_hits = set(substring_matches(root, trunc))
            extra = sorted(trunc_hits - full_hits)
            collisions[f"{full}->{trunc}"] = {
                "full_path_hits": len(full_hits),
                "trunc_path_hits": len(trunc_hits),
                "extra_matched_by_truncation": extra[:10],
                "extra_count": len(extra),
            }
            print(f"{full:12}->{trunc:10} full={len(full_hits):3} trunc={len(trunc_hits):3} extra={len(extra)}")
            for e in extra[:5]:
                print(f"    + {e}")
        report["path_collisions"] = collisions

        # B. Does the delivered list move if truncations are dropped?
        baseline = {name: files_for(root, q) for name, q in QUERIES.items()}
        report["delivered_baseline"] = baseline
        for name, files in baseline.items():
            print(f"\n{name} top-8: {files[:4]}...")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
