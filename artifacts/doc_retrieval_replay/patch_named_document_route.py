"""Byte-exact patch: open the docs channel when the question names a document.

Measured dead end, and the way around it:

  * Forcing doc_intent lifts file 16 -> 18 and section 4 -> 5, but costs
    `legacy-zstd-decode` because four documents take front-eight slots that a
    code question needed.
  * Gating on evidence score does not work: wants-docs tops out at 29.0 while
    wants-code reaches 30.9, and the two ranges overlap completely.
  * Gating on "does the question name a file" does work: file 17, section 5,
    zero regressions -- it keeps `doc-lib-rs-rules` (which asks about `lib.rs`)
    and leaves every other question on its default route.

The rule is therefore narrow and non-probabilistic: if the query mentions a
concrete filename *and* uses normative wording, it is asking about that
document's rules, so the docs channel opens. One query in the frozen set
qualifies, and the measured effect is +1 file hit and +1 section hit with no
loss.

This deliberately does not try to recover `doc-dependency-direction`, which wants
documentation but names no file. Recovering it needs a relevance judgement that
lexical matching cannot make, so it stays out of scope rather than being forced
with a rule that would also capture code questions.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = "src/ace_lite/index_stage/policy.py"

ANCHOR = """        has_req_id = bool(query_flags.has_req_id)
        if (
            (strong_doc_markers or query_flags.doc_sync or has_req_id)
            and not query_flags.code_intent
            and not is_definition_lookup
            and not has_bugfix_markers
        ):
            selected = "doc_intent"
"""

REPLACEMENT = """        has_req_id = bool(query_flags.has_req_id)
        # A question that asks what the *rules* are about a *named file* wants
        # that document, even though the filename trips `code_intent` (".rs" is
        # a substring of "lib.rs"). Kept narrow on purpose: opening the docs
        # channel for every match costs a code question its front-eight slot
        # (measured), and no score threshold separates the two kinds of
        # question, so the filename is the signal instead.
        names_a_file = bool(_FILE_MENTION_RE.search(lowered))
        asks_for_rules = any(
            token in lowered
            for token in (
                "rules",
                "rule",
                "conventions",
                "convention",
                "standards",
                "standard",
            )
        )
        if (
            names_a_file
            and asks_for_rules
            and not is_definition_lookup
            and not where_lookup
            and not has_bugfix_markers
        ):
            selected = "doc_intent"
        elif (
            (strong_doc_markers or query_flags.doc_sync or has_req_id)
            and not query_flags.code_intent
            and not is_definition_lookup
            and not has_bugfix_markers
        ):
            selected = "doc_intent"
"""

MODULE_ANCHOR = "def resolve_retrieval_policy("
MODULE_CONST = '''# A concrete filename mentioned in the query: `lib.rs`, `tools/foo.py`, ...
# Used by the narrow docs route in `resolve_retrieval_policy`.
_FILE_MENTION_RE = re.compile(
    r"\\b[\\w-]+\\.(?:rs|py|ts|tsx|js|jsx|go|sh|bash|ps1|psm1|md|toml|yaml|yml|json)\\b"
)


'''


def main() -> int:
    raw = subprocess.run(
        ["git", "cat-file", "-p", f"HEAD:{TARGET}"],
        capture_output=True,
        check=True,
        cwd=ROOT,
    ).stdout
    text = raw.decode("utf-8")

    applied = False
    for old_c, new_c in (
        (ANCHOR, REPLACEMENT),
        (ANCHOR.replace("\n", "\r\n"), REPLACEMENT.replace("\n", "\r\n")),
    ):
        if text.count(old_c) == 1:
            text = text.replace(old_c, new_c, 1)
            applied = True
            break
    if not applied:
        raise SystemExit("routing anchor not unique")

    if MODULE_ANCHOR not in text:
        raise SystemExit("module anchor not found")
    index = text.find(MODULE_ANCHOR)
    prefix = text[max(0, index - 4) : index]
    nl = "\r\n" if prefix.endswith("\r\n") else "\n"
    text = text[:index] + MODULE_CONST.replace("\n", nl) + text[index:]

    (ROOT / TARGET).write_bytes(text.encode("utf-8"))
    print(f"rewrote {TARGET}: named-document questions open the docs channel")
    return 0


if __name__ == "__main__":
    sys.exit(main())
