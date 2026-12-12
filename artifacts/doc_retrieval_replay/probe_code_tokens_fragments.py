"""Does `code_tokens()` truncate real identifiers into fragments, like `stem()` did?

Context: four commits (faa2c6f..990f29d) fixed `stem()` in
`src/ace_lite/index_stage/terms.py`, which was turning real words into
non-words (`crates -> crat`, `responses -> respons`) whose substrings then
matched unrelated paths. The question here is whether `code_tokens()` in
`src/ace_lite/text_tokens.py` has the *same class* of defect.

Three measurements, because "looks fine" is not evidence:

  A. Boundary-alignment invariant. `code_tokens` is a splitter, so every token
     it emits must be a *whole* piece of its input: either a complete split
     segment (`get_user_by_id` -> `get_user_by_id`) or a complete camel
     fragment of one (`getUserById` -> `get`). A token that is a *slice* of a
     legitimate piece is a fragment. Scanned over every identifier appearing in
     src/ tests/ skills/ docs/ (41k+), not a hand-picked sample.

     NOTE on why this is not just "is it a substring": the old `stem()` defect
     produced prefixes (`crates -> crat`, `responses -> respons`), and a prefix
     is ALWAYS a substring. A substring check therefore passes the most broken
     tokenizer imaginable -- this probe's own `--self-check` first version
     proved that by scoring 0 violations on an injected fragmenting stemmer.
     Boundary alignment is the invariant that actually fires.

  B. Control table. 20+ input/output pairs covering snake_case, camelCase,
     PascalCase, kebab-case, dotted paths, digit-bearing names, and the exact
     words that broke `stem()` (`responses`, `statuses`).

  C. `min_len` asymmetry. The index side tokenizes with `min_len=2`
     (`rankers/bm25.py`) while the query side uses `min_len=3`
     (`index_stage/terms.py:765`). Whatever exists only on the index side can
     never be queried, so this counts the real loss on the 20 frozen queries.

Run:
    .\\.venv\\Scripts\\python.exe -X utf8 artifacts\\doc_retrieval_replay\\probe_code_tokens_fragments.py
    .\\.venv\\Scripts\\python.exe -X utf8 ...\\probe_code_tokens_fragments.py --self-check

`--self-check` injects a deliberately broken tokenizer to prove measurement A
actually fires, rather than returning 0 because it measures nothing.
"""

from __future__ import annotations

import argparse
import collections
import re
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

from ace_lite.text_tokens import code_tokens  # noqa: E402

# Identifier-ish runs. Deliberately loose: we want the long tail, not curated names.
_IDENT_RE = re.compile(r"[A-Za-z0-9_./\-]{2,}")
_VOWEL_RE = re.compile(r"[aeiou]")
_SPLIT_RE = re.compile(r"[^a-zA-Z0-9_]+")
_CAMEL_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z]|[0-9]|$)|[A-Z]?[a-z]+|[0-9]+")


def legitimate_pieces(text: str) -> set[str]:
    """Every whole piece the splitter is allowed to emit, lowercased."""

    out: set[str] = set()
    for part in _SPLIT_RE.split(str(text or "").strip()):
        if not part:
            continue
        out.add(part.lower())
        out.update(frag.lower() for frag in _CAMEL_RE.findall(part))
    return out

CONTROL_CASES = (
    # snake_case
    "get_user_by_id",
    "parse_utf8_stream",
    "writer_backpressure_v2",
    "read_file_2",
    # camelCase / PascalCase
    "getUserById",
    "zstdDecodeFrame",
    "XMLHttpRequest",
    "ReadFileEx",
    "myVar1",
    # kebab-case
    "legacy-zstd-decode",
    "doc-stage-gate",
    "user-id-map",
    # dotted / path
    "internal/app/api",
    "lib.rs",
    "doc-stage-gate.py",
    # digits
    "http2",
    "sha256sum",
    "x86_64",
    "utf8",
    "io_uring",
    # words that broke `stem()` -- if code_tokens repeats the bug, it shows here
    "responses",
    "statuses",
    "crates",
    "rules",
    "carried",
    "analysis",
    # degenerate
    "A",
    "x",
    "a_b",
)


def collect_identifiers(limit_files: int = 1400) -> set[str]:
    """Every identifier-ish run in the shipped corpus."""

    patterns = ("src/**/*.py", "tests/**/*.py", "skills/**/*.md", "docs/**/*.md")
    files: list[Path] = []
    for pattern in patterns:
        files.extend(sorted(ROOT.glob(pattern)))
    seen: set[str] = set()
    for path in files[:limit_files]:
        try:
            text = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        seen.update(_IDENT_RE.findall(text))
    return seen


def measure_substring_invariant(
    tokenizer=code_tokens,
    identifiers: set[str] | None = None,
    *,
    min_len: int = 2,
) -> dict[str, object]:
    """A. Every emitted token must literally occur in its input."""

    pool = identifiers if identifiers is not None else collect_identifiers()
    violations: list[tuple[str, str]] = []
    len2: collections.Counter[str] = collections.Counter()
    digits: collections.Counter[str] = collections.Counter()
    vowelless: collections.Counter[str] = collections.Counter()
    for ident in pool:
        out = tokenizer(ident, min_len=min_len, max_tokens=96)
        allowed = legitimate_pieces(ident)
        for token in out:
            if token not in allowed:
                violations.append((ident, token))
            if len(token) == 2:
                len2[token] += 1
            if token.isdigit():
                digits[token] += 1
            elif not _VOWEL_RE.search(token):
                vowelless[token] += 1
    return {
        "identifiers": len(pool),
        "violations": violations,
        "len2_distinct": len(len2),
        "digit_distinct": len(digits),
        "vowelless_distinct": len(vowelless),
        "top_len2": len2.most_common(12),
        "top_digits": digits.most_common(8),
        "top_vowelless": vowelless.most_common(12),
    }


def measure_min_len_asymmetry() -> list[dict[str, object]]:
    """C. Tokens present at min_len=2 (index side) but absent at query side's 3."""

    from cases_frozen import VERDICT_QUERIES  # noqa: PLC0415

    rows: list[dict[str, object]] = []
    for case_id, query in VERDICT_QUERIES.items():
        index_side = code_tokens(query, min_len=2, max_tokens=96)
        query_side = code_tokens(query, min_len=3, max_tokens=64)
        dropped = [t for t in index_side if t not in query_side]
        rows.append(
            {
                "case_id": case_id,
                "min2": len(index_side),
                "min3": len(query_side),
                "dropped": dropped,
            }
        )
    return rows


def self_check() -> int:
    """Prove measurement A is capable of reporting red."""

    def broken(text: str, *, min_len: int = 2, max_tokens: int = 64) -> list[str]:
        # Mimic the old `stem()` defect: truncate -es/-s to a non-word fragment.
        out = []
        for token in code_tokens(text, min_len=min_len, max_tokens=max_tokens):
            if token.endswith("es") and len(token) > 4:
                token = token[:-2]
            out.append(token)
        return out

    identifiers = {"responses", "statuses", "crates"}
    good = measure_substring_invariant(identifiers=identifiers)
    bad = measure_substring_invariant(tokenizer=broken, identifiers=identifiers)
    print("self-check: healthy tokenizer violations =", len(good["violations"]))
    print("self-check: broken  tokenizer violations =", len(bad["violations"]), bad["violations"])
    if not bad["violations"]:
        print("SELF-CHECK FAILED: detector cannot see an injected fragment")
        return 1
    if good["violations"]:
        print("SELF-CHECK FAILED: healthy tokenizer already violates invariant")
        return 1
    print("SELF-CHECK OK: detector fires on injected fragments, quiet on real code")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--self-check", action="store_true")
    args = parser.parse_args()
    if args.self_check:
        return self_check()

    print("=" * 74)
    print("A. boundary-alignment invariant over the real corpus")
    print("=" * 74)
    inv = measure_substring_invariant()
    print(f"identifiers scanned        : {inv['identifiers']}")
    print(f"tokens NOT boundary-aligned  : {len(inv['violations'])}  {inv['violations'][:8]}")
    print(f"distinct len-2 index tokens: {inv['len2_distinct']}   top={inv['top_len2']}")
    print(f"distinct pure-digit tokens : {inv['digit_distinct']}  top={inv['top_digits']}")
    print(f"distinct vowel-less tokens : {inv['vowelless_distinct']}  top={inv['top_vowelless']}")

    print()
    print("=" * 74)
    print("B. control table (index side min_len=2 / query side min_len=3)")
    print("=" * 74)
    print(f"{'input':26s} {'min_len=2 (index)':44s} {'min_len=3 (query)'}")
    for case in CONTROL_CASES:
        idx = code_tokens(case, min_len=2, max_tokens=96)
        qry = code_tokens(case, min_len=3, max_tokens=64)
        print(f"{case:26s} {str(idx):44s} {qry}")

    print()
    print("=" * 74)
    print("C. min_len asymmetry on the 20 frozen queries")
    print("=" * 74)
    rows = measure_min_len_asymmetry()
    total_dropped = 0
    for row in rows:
        total_dropped += len(row["dropped"])
        print(f"{row['case_id']:34s} min2={row['min2']:2d} min3={row['min3']:2d} dropped={row['dropped']}")
    real_loss = [
        (r["case_id"], tok)
        for r in rows
        for tok in r["dropped"]
        if tok.isalpha() and not _VOWEL_RE.search(tok)
    ]
    print()
    print(f"total tokens dropped by min_len=3 : {total_dropped}")
    print(f"of which vowel-less (real content): {real_loss}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
