"""M5: is the symbol gap a morphology problem rather than a scoring one?

The M5 classification showed every unmet symbol sits deep in its file pool. The
next question is why: `enqueue_response` does not contain the query's `queued`
or `enqueue`; `main_with` shares no token with "how does the cli wire config,
profile and sessions together at startup".

This measures a cheap, reversible morphology step -- strip a trailing plural
`s` / `es` and match the stem -- and reports whether it lifts the unmet symbols
into the delivered set. It is a probe for a decision, not a proposal to ship a
particular stemmer.
"""

from __future__ import annotations

import inspect
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

from m5_symbol_classify import TARGETS, safe_call  # noqa: E402

TOP_K_CHUNKS = 24
PER_FILE_LIMIT = 3


def stem(token: str) -> str:
    """Very small English plural/verb-form normaliser."""
    word = str(token or "").strip().lower()
    if len(word) <= 3:
        return word
    for suffix in ("ies", "es", "ed", "ing", "s"):
        if word.endswith(suffix) and len(word) - len(suffix) >= 3:
            base = word[: -len(suffix)]
            if suffix == "ies":
                base += "y"
            return base
    return word


def stemmed_symbol_tokens(qualified_name: str, name: str) -> set[str]:
    from ace_lite.chunking.scoring import _symbol_tokens

    return {stem(t) for t in _symbol_tokens(qualified_name, name)}


def rescore_with_stems(
    *, chunks: list[dict[str, Any]], terms: list[str], scoring_config: dict[str, Any] | None
) -> list[dict[str, Any]]:
    """Re-score symbol credit using stems, leaving other components alone."""
    from ace_lite.chunking.scoring import score_chunk_candidate

    stem_terms = [stem(t) for t in terms]
    out = []
    for chunk in chunks:
        qualified = str(chunk.get("qualified_name") or "")
        plain = str(qualified.split("::")[-1].split(".")[-1])
        base_score, breakdown = score_chunk_candidate(
            path=str(chunk.get("path") or ""),
            module="",
            qualified_name=qualified,
            name=plain,
            signature="",
            terms=terms,
            file_score=0.0,
            reference_hits={},
            scoring_config=scoring_config,
        )
        tokens = stemmed_symbol_tokens(qualified, plain)
        stem_hits = sum(1 for t in stem_terms if t in tokens)
        # value = what the chunk scored minus its symbol component, plus a
        # symbol component recomputed over stems.
        file_prior = float(chunk.get("score") or 0.0) - float(
            breakdown.get("symbol") or 0.0
        )
        clone = dict(chunk)
        clone["adjusted"] = file_prior + 3.0 * stem_hits
        clone["stem_hits"] = stem_hits
        out.append(clone)
    out.sort(key=lambda c: -c["adjusted"])
    return out


def delivered(adjusted: list[dict[str, Any]], symbol: str) -> int:
    kept: list[dict[str, Any]] = []
    per_file: dict[str, int] = {}
    for chunk in adjusted:
        if len(kept) >= TOP_K_CHUNKS:
            break
        path = str(chunk.get("path") or "")
        if per_file.get(path, 0) >= PER_FILE_LIMIT:
            continue
        per_file[path] = per_file.get(path, 0) + 1
        kept.append(chunk)
    names = [str(c.get("qualified_name")) for c in kept]
    return names.index(symbol) + 1 if symbol in names else 0


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: m5_morphology_probe.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    from ace_lite.chunking.builder import build_candidate_chunks
    from ace_lite.indexer import build_index
    from ace_lite.index_stage.terms import extract_terms

    built = safe_call(build_index, root_dir=root, root=root)
    files_map = built.get("files", built) if isinstance(built, dict) else built

    rows = []
    for target in TARGETS:
        terms = [str(t) for t in extract_terms(query=target["query"], memory_stage={})]
        chunks, _ = safe_call(
            build_candidate_chunks,
            root=root,
            files_map=files_map,
            candidates=[{"path": target["path"], "score": 20.0}],
            terms=terms,
            top_k_files=8,
            top_k_chunks=400,
            per_file_limit=400,
            token_budget=10_000_000,
            disclosure_mode="refs",
            snippet_max_lines=18,
            snippet_max_chars=1200,
            policy={},
            tokenizer_model="gpt-4o",
            diversity_enabled=False,
            diversity_path_penalty=0.0,
            diversity_symbol_family_penalty=0.0,
            diversity_kind_penalty=0.0,
            diversity_locality_penalty=0.0,
            diversity_locality_window=24,
        )
        adjusted = rescore_with_stems(chunks=chunks, terms=terms, scoring_config=None)
        pos = delivered(adjusted, target["symbol"])
        target_hits = next(
            (
                c["stem_hits"]
                for c in adjusted
                if str(c.get("qualified_name")) == target["symbol"]
            ),
            None,
        )
        rows.append(
            {
                "case_id": target["case_id"],
                "symbol": target["symbol"],
                "stem_terms": [stem(t) for t in terms],
                "target_stem_hits": target_hits,
                "position_after_stem": pos,
                "delivered": pos > 0,
                "top_after": [str(c.get("qualified_name")) for c in adjusted[:6]],
            }
        )

    report = {"rows": rows}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    for row in rows:
        print(
            f"{row['case_id']:30} stem_hits={str(row['target_stem_hits']):>4} "
            f"pos={row['position_after_stem'] or 'not delivered'}"
        )
        if not row["delivered"]:
            print(f"    top: {row['top_after'][:4]}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
