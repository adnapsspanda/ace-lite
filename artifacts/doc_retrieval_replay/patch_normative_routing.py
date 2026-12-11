"""Byte-exact patch: normative-phrasing routing, with the D2 guards built in.

This re-lands the T-02 predicate that was rolled back for a net regression
(file 14/20 -> 13/20). Two things are different this time:

1. The docs channel now actually works for Chinese sections (M3), so opening it
   can pay off -- under T-02 it could not.
2. The guards are part of the predicate rather than an afterthought: a
   definition lookup, a `where` lookup, a bugfix marker, or a word that asks
   *where* code lives all keep their previous channel.

The `.rs` trap is handled explicitly: `QUERY_CODE_INTENT_MARKERS` matches ".rs"
as a substring, so "what are the rules for lib.rs" is flagged as code intent
purely because the rules are about a file. A normative question overrides a
path-only code signal, but nothing else.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = "src/ace_lite/index_stage/policy.py"

ANCHOR = '''        where_lookup = lowered.strip().startswith("where ")
        where_lookup = where_lookup or lowered.strip().startswith(("在哪", "在哪里"))
        has_req_id = bool(query_flags.has_req_id)
        if (
            (strong_doc_markers or query_flags.doc_sync or has_req_id)
            and not query_flags.code_intent
            and not is_definition_lookup
            and not has_bugfix_markers
        ):
            selected = "doc_intent"'''

REPLACEMENT = '''        where_lookup = lowered.strip().startswith("where ")
        where_lookup = where_lookup or lowered.strip().startswith(("在哪", "在哪里"))
        has_req_id = bool(query_flags.has_req_id)
        # Normative phrasing: the question asks what a rule *says*, not where
        # code lives. These read as ordinary English questions, so without this
        # they fell through to `general`, whose profile disables the docs
        # channel -- a documentation question could never reach its document.
        #
        # Deliberately general question shapes; never a full sentence or a real
        # section title from the test set.
        normative_doc_markers = any(
            _text_contains_marker(lowered, token)
            for token in (
                "rules",
                "allowed",
                "forbidden",
                "must ",
                "should ",
                "which directory",
                "which crates",
                "what crates",
                "what are the",
                "what is the",
                "规范",
                "规则",
                "清单",
                "阶段门",
                "允许的",
                "禁止的",
                "约束",
                "约定",
                "哪些",
                "什么目录",
                "哪个目录",
                "被允许",
                "不允许",
            )
        )
        # A locator question stays on the code channel even when it contains a
        # normative word ("which rules are implemented where").
        code_locator_markers = any(
            token in lowered
            for token in (
                "where",
                "defined",
                "implemented",
                "located",
                "在哪",
                "在哪里",
                "位置",
                "位于",
                "定义",
                "实现",
            )
        )
        # `code_intent` fires on the ".rs" substring inside "lib.rs", so a
        # normative question *about* a file is flagged as a code question. A
        # path-only signal must not override the wording, but every real code
        # signal below still does.
        normative_doc_candidate = (
            normative_doc_markers
            and not is_definition_lookup
            and not where_lookup
            and not has_bugfix_markers
            and not code_locator_markers
        )
        if (
            (
                strong_doc_markers
                or normative_doc_candidate
                or query_flags.doc_sync
                or has_req_id
            )
            and not is_definition_lookup
            and not has_bugfix_markers
            and (not query_flags.code_intent or normative_doc_candidate)
        ):
            selected = "doc_intent"'''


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
        raise SystemExit("policy anchor not unique")

    (ROOT / TARGET).write_bytes(text.encode("utf-8"))
    print(f"rewrote {TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
