"""Byte-exact patch: a docs route for "rules about a named file".

Measured basis (S round):

    doc-crate-inventory        general absent  doc_intent absent  -> recall gap
    doc-dependency-direction   general absent  doc_intent absent  -> recall gap
    doc-lib-rs-rules           general absent  doc_intent RANK 1  -> route only
    doc-stage-gate             general RANK 5  doc_intent RANK 8  -> route hurts

Only `doc-lib-rs-rules` is recoverable by routing, so the rule is deliberately
narrow: normative wording AND a concrete filename. Over all frozen queries it
flips exactly one question, so nothing else can be disturbed by construction.

Note this does NOT relax the code-oriented priors. The R round established that
doing both at once costs `legacy-zstd-decode` its file hit; this patch takes only
the routing half, whose blast radius is one query.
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
        # A question that asks what the *rules* are about a *named file* is a
        # documentation question even though the filename trips `code_intent`
        # (".rs" is a substring of "lib.rs"). Measured to flip exactly one query
        # across the frozen set, so the blast radius is closed by construction.
        normative_file_question = (
            any(token in lowered for token in ("rules", "rule", "conventions",
                                               "convention", "standards", "standard"))
            and bool(_FILE_MENTION_RE.search(lowered))
        )
        if normative_file_question and not (
            is_definition_lookup or where_lookup or has_bugfix_markers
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
    r"\\b[\\w./-]+\\.(?:rs|py|ts|tsx|js|jsx|go|sh|bash|ps1|psm1|md|toml|yaml|yml|json)\\b"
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
    print(f"rewrote {TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
