"""Byte-exact patch: query-side concept expansion for the docs channel (M3).

Sections now carry CJK bigrams, but an English question still shares no token
with a Chinese heading. This expands the query terms with the versioned concept
map before tokenising, and passes the map version into the payload so it can be
folded into the cache key.

The expansion is deliberately conservative: it only appends concepts for terms
that are actual single-word query terms. A code question ("which function builds
the digest") expands nothing, because none of its terms are in the map -- that
is the guard the ablation measured (n_expansions = 0 on all code cases).
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = "src/ace_lite/index_stage/docs_channel.py"

IMPORT_OLD = '''from ace_lite.index_stage.docs_channel_ranking import (
    build_query_tokens as _ranking_build_query_tokens,'''

IMPORT_NEW = '''from ace_lite.index_stage.docs_concept_map import (
    MAPPING_VERSION as _CONCEPT_MAPPING_VERSION,
)
from ace_lite.index_stage.docs_concept_map import (
    expand_query_terms as _concept_expand_query_terms,
)
from ace_lite.index_stage.docs_channel_ranking import (
    build_query_tokens as _ranking_build_query_tokens,'''

TOKENS_OLD = '''    query_tokens = _build_query_tokens(query=query, terms=terms)'''

TOKENS_NEW = '''    # Cross-language bridge. Sections are indexed with CJK bigrams, but an
    # English question shares no token with a Chinese heading until the concepts
    # are mapped; both halves are required (see the M2 four-arm ablation).
    expanded_terms, concept_expansions = _concept_expand_query_terms(list(terms))
    query_tokens = _build_query_tokens(query=query, terms=expanded_terms)'''

PAYLOAD_OLD = '''        "section_count": len(evidence),'''

PAYLOAD_NEW = '''        "concept_mapping_version": _CONCEPT_MAPPING_VERSION,
        "concept_expansions": {
            str(source): list(targets)
            for source, targets in concept_expansions.items()
        },
        "section_count": len(evidence),'''


def main() -> int:
    raw = subprocess.run(
        ["git", "cat-file", "-p", f"HEAD:{TARGET}"],
        capture_output=True,
        check=True,
        cwd=ROOT,
    ).stdout
    text = raw.decode("utf-8")

    for old, new, label in (
        (IMPORT_OLD, IMPORT_NEW, "import"),
        (TOKENS_OLD, TOKENS_NEW, "tokens"),
        (PAYLOAD_OLD, PAYLOAD_NEW, "payload"),
    ):
        applied = False
        for old_c, new_c in (
            (old, new),
            (old.replace("\n", "\r\n"), new.replace("\n", "\r\n")),
        ):
            if text.count(old_c) == 1:
                text = text.replace(old_c, new_c, 1)
                applied = True
                break
        if not applied:
            raise SystemExit(f"{label}: anchor not unique ({text.count(old)} matches)")

    (ROOT / TARGET).write_bytes(text.encode("utf-8"))
    print(f"rewrote {TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
