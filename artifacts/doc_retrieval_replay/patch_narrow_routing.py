"""Byte-exact patch: a narrow docs route for "rules about a named file" (N2).

Two earlier attempts at widening the docs route were rolled back for net
regressions (T-02: file 14->13; M3 global predicate: 15->14), because they
flipped many questions at once.

This one is narrow on purpose. A question joins the docs channel only when it
BOTH
  * uses normative wording (rules / convention / standard / 规范 / 规则 / 约定),
  * AND names a concrete file (`lib.rs`, `foo.py`, ...).

Measured blast radius over all 42 frozen queries: exactly 1 flips, and it is
`doc-lib-rs-rules`. Measured effect on the public entry: file 15 -> 16,
section 2 -> 3, no regressions.

Definition lookups, `where` lookups and bugfix markers keep their existing
precedence -- the new branch only fires after all of those have been excluded.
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
        # (".rs" is a substring of "lib.rs"). Kept deliberately narrow: two
        # earlier attempts that flipped many questions at once each caused a net
        # regression, so this one requires both signals and nothing else.
        normative_file_question = bool(
            any(
                _text_contains_marker(lowered, token)
                for token in ("rules", "rule", "convention", "standard")
            )
            or any(token in lowered for token in ("规范", "规则", "约定"))
        ) and bool(_FILE_MENTION_RE.search(lowered))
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
