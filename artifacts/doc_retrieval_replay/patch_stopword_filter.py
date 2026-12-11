"""Byte-exact patch: drop English stopwords from the docs query token stream.

Measured defect, not a tuning knob. The whole-pool ranking was dominated by
function words:

    rank 1  matched ['exist', 'in', 'the']      score 21.593
    target  matched ['crates', 'workspace']     score  4.956   (rank 41)

A section matching only `in` and `the` beat the section matching the question's
two content words by four times. That is BM25's IDF behaving as designed: a
stopword that happens to be rare in this corpus gets a large weight despite
carrying no information.

Filtering stopwords from the token list moves every tracked question:
    doc-crate-inventory        41 -> 15
    doc-dependency-direction    2 ->  1
    doc-stage-gate             15 ->  4
    core-crate-naming           7 ->  1

This is why fourteen downstream experiments found nothing: they all adjusted
ranking *after* the query was tokenised, and the query carried its own noise in.

Guard: if filtering would leave no tokens at all (a query made only of function
words), the unfiltered list is returned so the channel still has something to
match. An empty token list silently disables the docs channel.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = "src/ace_lite/index_stage/docs_channel_ranking.py"

STOPWORDS_ANCHOR = "def build_query_tokens("
STOPWORDS_BLOCK = '''# English function words carry no retrieval signal, and BM25's IDF actively
# rewards them when they are rare in the corpus: a section matching only
# "in" and "the" outscored the section matching the question's two content
# words by 4x. Kept as a module constant so the set is auditable.
ENGLISH_STOPWORDS: frozenset[str] = frozenset(
    """a an the and or of in on at to for with by is are was were be been being
    what which who whom whose how why when where that this these those it its
    as from into onto than then there here do does did done can could should
    would may might must not no yes if so such we you they he she i me my our
    your their also just very much many more most some any all both each few
    other another same own only own about above below over under again further
    once during before after between out up down off then once""".split()
)


'''

HELPER_ANCHOR = "\n\ndef build_query_tokens("
HELPER = '''

def _drop_stopwords(tokens: list[str]) -> list[str]:
    """Remove function words, keeping the original list if nothing survives.

    An empty token list would silently disable the docs channel for a query made
    entirely of function words, which is worse than a weak but non-empty match.
    """
    kept = [token for token in tokens if token not in ENGLISH_STOPWORDS]
    return kept if kept else list(tokens)
'''


def main() -> int:
    raw = subprocess.run(
        ["git", "cat-file", "-p", f"HEAD:{TARGET}"],
        capture_output=True,
        check=True,
        cwd=ROOT,
    ).stdout
    text = raw.decode("utf-8")

    if STOPWORDS_ANCHOR not in text:
        raise SystemExit("build_query_tokens anchor not found")
    index = text.find(STOPWORDS_ANCHOR)
    prefix = text[max(0, index - 4) : index]
    nl = "\r\n" if prefix.endswith("\r\n") else "\n"
    text = text[:index] + STOPWORDS_BLOCK.replace("\n", nl) + text[index:]

    # Insert the helper before build_query_tokens (after the constant block).
    anchor = HELPER_ANCHOR.replace("\n", nl)
    if anchor not in text:
        raise SystemExit("helper anchor not found")
    text = text.replace(anchor, HELPER.replace("\n", nl) + anchor, 1)

    # Route the return value through the filter.
    old_return = "    return tokens\n"
    new_return = "    return _drop_stopwords(tokens)\n"
    replaced = 0
    for old_c, new_c in (
        (old_return, new_return),
        (old_return.replace("\n", "\r\n"), new_return.replace("\n", "\r\n")),
    ):
        count = text.count(old_c)
        if count:
            text = text.replace(old_c, new_c, 1)
            replaced = count
            break
    if replaced != 1:
        raise SystemExit(f"expected 1 return to rewrite, found {replaced}")

    (ROOT / TARGET).write_bytes(text.encode("utf-8"))
    print(f"rewrote {TARGET}: stopwords filtered from query tokens")
    return 0


if __name__ == "__main__":
    sys.exit(main())
