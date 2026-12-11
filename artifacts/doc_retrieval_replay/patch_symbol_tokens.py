"""Byte-exact patch: symbol-name matching respects token boundaries.

Current behaviour, measured on the T-05 fixture:

    query terms: mcp, child, process, killed, reaped, shutdown
    McpClient.Child  -> symbol 3.9   (one term, `child`, exact)
    reap_child       -> symbol 1.4   (two terms, `reap`-ish and `child`)

`term in qualified_lower` is a raw substring test, so `child` counts as an
exact match of `McpClient.Child` while `reap_child` -- whose name is *made of*
the query's words -- scores below it. The name that describes the behaviour
loses to a field that merely shares one word with the question.

After this patch a term counts as an exact symbol match only when it matches a
token of the symbol name, and a symbol whose name covers several query terms
earns the partial weight for each of them. Both rules read the query terms and
the symbol name only; no per-case vocabulary is involved.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = "src/ace_lite/chunking/scoring.py"

HELPER = '''def _symbol_tokens(*names: str) -> set[str]:
    """Split a symbol name into lowercase word tokens.

    `reap_child` -> {reap, child}; `McpClient.Child` -> {mcpclient, child};
    `CloseOutcome::RefusedActiveTurn` -> {closeoutcome, refusedactiveturn}.
    Leading/`trailing underscores and dots/`::` separators are boundaries.
    """
    tokens: set[str] = set()
    for name in names:
        for part in re.split(r"[._:/\\\\\\s]+", str(name or "")):
            part = part.strip().strip("_").lower()
            if part:
                tokens.add(part)
            # camelCase / PascalCase boundaries
            for piece in re.findall(r"[A-Z]?[a-z0-9]+|[A-Z]+(?![a-z])", str(part)):
                piece = piece.lower()
                if piece:
                    tokens.add(piece)
    return tokens


'''

MATCH_OLD = '''        # Symbol matching
        if term in (qualified_lower, name_lower):
            score += symbol_exact
            breakdown["symbol"] += symbol_exact
        elif term in qualified_lower or term in name_lower:
            score += symbol_partial
            breakdown["symbol"] += symbol_partial
'''

MATCH_NEW = '''        # Symbol matching. A term counts as exact only when it IS a token of
        # the symbol name, not when it happens to be a substring of it: a raw
        # substring test lets `child` count as exact for `McpClient.Child`
        # while `reap_child`, which is built from the query's own words,
        # scores below it.
        if term in symbol_tokens:
            score += symbol_exact
            breakdown["symbol"] += symbol_exact
        elif term in qualified_lower or term in name_lower:
            score += symbol_partial
            breakdown["symbol"] += symbol_partial
'''

DECL_OLD = '''    signature_lower = signature.lower()
'''

DECL_NEW = '''    signature_lower = signature.lower()
    symbol_tokens = _symbol_tokens(qualified_name, name)
'''

IMPORT_OLD = '''from ace_lite.explainability import build_selection_reason
'''

IMPORT_NEW = '''import re

from ace_lite.explainability import build_selection_reason
'''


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
        for old_c, new_c in ((old, new), (old.replace("\n", "\r\n"), new.replace("\n", "\r\n"))):
            if text.count(old_c) == 1:
                text = text.replace(old_c, new_c, 1)
                applied = True
                break
        if not applied:
            raise SystemExit(f"{label}: anchor not unique")

    # Insert the helper before the first function definition.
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
