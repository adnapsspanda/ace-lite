"""Byte-exact patch: symbol-name matching respects token boundaries (WS-E / M4).

Measured on the T-05 fixture, before this change:

    terms: mcp, child, process, killed, reaped, shutdown
    McpClient.Child  symbol 3.9   (`child` counted as an exact match)
    reap_child       symbol 1.4   (its own two query words only counted partial)

`term in qualified_lower` is a raw substring test, so a field named `Child`
outscores a function literally named `reap_child` on a question about reaping
children. After this patch a term counts as exact only when it is a token of the
symbol name (split on `.`, `::`, `_` and camelCase), and a name that covers
several query terms collects the partial weight for each.

Scope note: this is only root cause A. Root cause B -- a field inheriting its
parent's score and standing in for a type -- is M5 under decision D3, and is not
touched here.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = "src/ace_lite/chunking/scoring.py"

HELPER = '''def _symbol_tokens(*names: str) -> set[str]:
    """Split symbol names into lowercase word tokens.

    ``reap_child`` -> {reap, child}; ``McpClient.Child`` -> {mcpclient, child};
    ``CloseOutcome::RefusedActiveTurn`` -> {closeoutcome, refusedactiveturn}.
    ``_``, ``.``, ``::``, ``/`` and whitespace are boundaries; camelCase humps
    are boundaries too, so ``McpClient`` also yields ``mcp`` and ``client``.
    """
    tokens: set[str] = set()
    for name in names:
        for part in re.split(r"[._:/\\\\s]+", str(name or "")):
            part = part.strip().lower()
            if not part:
                continue
            tokens.add(part)
            for piece in re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])", part):
                piece = piece.lower()
                if piece:
                    tokens.add(piece)
    return tokens


'''

IMPORT_OLD = """from ace_lite.explainability import build_selection_reason
"""

IMPORT_NEW = """import re

from ace_lite.explainability import build_selection_reason
"""

MATCH_OLD = '''        # Symbol matching
        if term in (qualified_lower, name_lower):
            score += symbol_exact
            breakdown["symbol"] += symbol_exact
        elif term in qualified_lower or term in name_lower:
            score += symbol_partial
            breakdown["symbol"] += symbol_partial
'''

MATCH_NEW = '''        # Symbol matching. Exact requires the term to BE a token of the symbol
        # name, not merely a substring of it: a raw substring test let `child`
        # count as exact for `McpClient.Child` while `reap_child` -- whose name
        # is built from the query's own words -- scored below it.
        if term in symbol_tokens:
            score += symbol_exact
            breakdown["symbol"] += symbol_exact
        elif term in qualified_lower or term in name_lower:
            score += symbol_partial
            breakdown["symbol"] += symbol_partial
'''

DECL_OLD = """    signature_lower = signature.lower()
"""

DECL_NEW = """    signature_lower = signature.lower()
    symbol_tokens = _symbol_tokens(qualified_name, name)
"""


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
        (DECL_OLD, DECL_NEW, "decl"),
        (MATCH_OLD, MATCH_NEW, "match"),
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
            raise SystemExit(f"{label}: anchor not unique")

    anchor = "def score_chunk_candidate("
    index = text.find(anchor)
    if index < 0:
        raise SystemExit("score_chunk_candidate not found")
    prefix = text[max(0, index - 4) : index]
    nl = "\r\n" if prefix.endswith("\r\n") else "\n"
    text = text[:index] + HELPER.replace("\n", nl) + text[index:]

    (ROOT / TARGET).write_bytes(text.encode("utf-8"))
    print(f"rewrote {TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
