"""Measure the real noise face of the `rs` token on the pinned cold corpus.

Lead's correction: my earlier 25/120 figure was measured on the *working repo*
(which mixes in our own `artifacts/` probe files and only sees 120 doc/skill
files). The gate corpus is `git archive 5583019`, which has ~300 markdown files.
This re-measures on that corpus, reusing `known_ceilings.prepare()` so the
number is produced the same way the gate produces it.

Also answers the question that actually decides the experiment: does `rs` reach
`extract_terms` at all, and if not, which line eats it?

Run:
    .\\.venv\\Scripts\\python.exe -X utf8 artifacts\\doc_retrieval_replay\\probe_rs_noise_face.py
"""

from __future__ import annotations

import collections
import re
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

_WS_RE = re.compile(r"\brs\b", re.IGNORECASE)


def token_has_rs(text: str) -> bool:
    """True when `code_tokens` (index side, min_len=2) yields a literal `rs`."""

    from ace_lite.text_tokens import code_token_set  # noqa: PLC0415

    return "rs" in code_token_set(text, min_len=2, max_tokens=4096)


def word_boundary_rs(text: str) -> bool:
    """True when `rs` appears as a standalone word (lead's measurement)."""

    return bool(_WS_RE.search(text))


def main() -> int:
    from known_ceilings import prepare  # noqa: PLC0415

    if len(sys.argv) > 1 and sys.argv[1] == "--help":
        print(__doc__)
        return 0

    with tempfile.TemporaryDirectory(prefix="rs-noise-") as tmp:
        corpus = prepare(Path(tmp))

        md = sorted(corpus.rglob("*.md"))
        src = sorted(
            p
            for p in corpus.rglob("*")
            if p.is_file() and p.suffix.lower() in {".py", ".rs", ".toml", ".json", ".yaml", ".yml"}
        )

        md_hit_b = [p for p in md if word_boundary_rs(p.read_text(encoding="utf-8", errors="ignore"))]
        md_hit_t = [p for p in md if token_has_rs(p.read_text(encoding="utf-8", errors="ignore"))]
        src_hit = [p for p in src if token_has_rs(p.read_text(encoding="utf-8", errors="ignore"))]

        print("=" * 70)
        print(f"corpus root            : {corpus}")
        print(f"markdown files         : {len(md)}")
        print(f"  standalone-word 'rs' : {len(md_hit_b)}  ({100.0*len(md_hit_b)/max(1,len(md)):.0f}%)")
        print(f"  token 'rs' (min_len2): {len(md_hit_t)}  ({100.0*len(md_hit_t)/max(1,len(md)):.0f}%)")
        print(f"source/config files    : {len(src)}")
        print(f"  token 'rs'           : {len(src_hit)}")
        print()
        print("sample markdown hits (token semantics):")
        for p in md_hit_t[:12]:
            print("   ", p.relative_to(corpus).as_posix())

        names = collections.Counter(p.name for p in md_hit_t)
        print()
        print("most common hit filenames:", names.most_common(8))

    print()
    print("=" * 70)
    print("Does `rs` reach extract_terms, and which line drops it?")
    print("=" * 70)
    from ace_lite.index_stage.terms import (  # noqa: PLC0415
        _STOPWORDS,
        extract_terms,
    )

    q = "what are the rules for lib.rs in a crate"
    terms = extract_terms(query=q, memory_stage={})
    print(f"extract_terms({q!r})")
    print(f"   -> {terms}")
    print(f"   'rs' present: {'rs' in terms}")
    print(f"   'rs' in _STOPWORDS: {'rs' in _STOPWORDS}")
    print()
    print("entries that carry 'rs' into the loop at line 767:")
    qlow = q.lower()
    hits = [t for t in re.findall(r"[a-z0-9_]+", qlow) if t == "rs"]
    print(f"   re.findall (line 764) yields 'rs': {bool(hits)}")
    print("   => line 768 `add_variants(raw, min_len=3)` drops len<3, NOT line 765.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
