"""Migrate the frozen case symbols to (qualified_name, kind) — decision D3.

Every qualified name and kind below was read off `report_symbol_identity.py`,
which prints what the chunker actually emits. Nothing is guessed.

The one that matters most is `jsonl-tail-policy`: the pipeline emits both

    kind=type  qn=TailPolicy                     <- the type the question asks about
    kind=type  qn=JsonlEventStore.TailPolicy     <- a field sharing the tail
    kind=type  qn=JsonlConfig.TailPolicy         <- another field

Under the old tail rule any of the three scored a hit, so a field could stand
in for the type. Under D3 only the exact qualified name counts.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = "artifacts/doc_retrieval_replay/cases_frozen.py"

REPLACEMENTS: tuple[tuple[str, str], ...] = (
    (
        '''        symbols=(
            SymbolSpec(
                path="crates/app-server/src/writer.rs", symbol="enqueue_response"
            ),
        ),''',
        '''        symbols=(
            SymbolSpec(
                path="crates/app-server/src/writer.rs",
                symbol="enqueue_response",
                qualified_name="enqueue_response",
                kind="function",
            ),
        ),''',
    ),
    (
        '''        symbols=(
            SymbolSpec(path="crates/tools/src/approval.rs", symbol="consume"),
        ),''',
        '''        symbols=(
            SymbolSpec(
                path="crates/tools/src/approval.rs",
                symbol="consume",
                qualified_name="consume",
                kind="function",
            ),
        ),''',
    ),
    (
        '''        symbols=(
            SymbolSpec(
                path="crates/session-store/src/jsonl/mod.rs", symbol="TailPolicy"
            ),
        ),''',
        '''        # D3: the type itself, not JsonlEventStore.TailPolicy or
        # JsonlConfig.TailPolicy -- both of which are fields sharing the tail.
        symbols=(
            SymbolSpec(
                path="crates/session-store/src/jsonl/mod.rs",
                symbol="TailPolicy",
                qualified_name="TailPolicy",
                kind="type",
            ),
        ),''',
    ),
    (
        '''        symbols=(
            SymbolSpec(
                path="crates/core/src/session/subagent.rs",
                symbol="delegation_digest_input",
            ),
        ),''',
        '''        symbols=(
            SymbolSpec(
                path="crates/core/src/session/subagent.rs",
                symbol="delegation_digest_input",
                qualified_name="delegation_digest_input",
                kind="function",
            ),
        ),''',
    ),
    (
        '''        symbols=(SymbolSpec(path="crates/tools/src/mcp.rs", symbol="reap_child"),),''',
        '''        symbols=(
            SymbolSpec(
                path="crates/tools/src/mcp.rs",
                symbol="reap_child",
                qualified_name="reap_child",
                kind="function",
            ),
        ),''',
    ),
    (
        '''        symbols=(
            SymbolSpec(
                path="crates/session-store/src/legacy_zstd.rs",
                symbol="decode_zstd_file",
            ),
        ),''',
        '''        symbols=(
            SymbolSpec(
                path="crates/session-store/src/legacy_zstd.rs",
                symbol="decode_zstd_file",
                qualified_name="decode_zstd_file",
                kind="function",
            ),
        ),''',
    ),
    (
        '''        symbols=(SymbolSpec(path="crates/cli/src/entry.rs", symbol="main_with"),),''',
        '''        symbols=(
            SymbolSpec(
                path="crates/cli/src/entry.rs",
                symbol="main_with",
                qualified_name="main_with",
                kind="function",
            ),
        ),''',
    ),
    (
        '''        symbols=(
            SymbolSpec(path="crates/tools/src/approval.rs", symbol="ApprovalRegistry"),
        ),''',
        '''        symbols=(
            SymbolSpec(
                path="crates/tools/src/approval.rs",
                symbol="ApprovalRegistry",
                qualified_name="ApprovalRegistry",
                kind="type",
            ),
        ),''',
    ),
    (
        '''        symbols=(SymbolSpec(path="crates/tools/src/approval.rs", symbol="consume"),),''',
        '''        symbols=(
            SymbolSpec(
                path="crates/tools/src/approval.rs",
                symbol="consume",
                qualified_name="consume",
                kind="function",
            ),
        ),''',
    ),
)


def main() -> int:
    raw = subprocess.run(
        ["git", "cat-file", "-p", f"HEAD:{TARGET}"],
        capture_output=True,
        check=True,
        cwd=ROOT,
    ).stdout
    text = raw.decode("utf-8")

    applied = 0
    for old, new in REPLACEMENTS:
        done = False
        for old_c, new_c in (
            (old, new),
            (old.replace("\n", "\r\n"), new.replace("\n", "\r\n")),
        ):
            if text.count(old_c) == 1:
                text = text.replace(old_c, new_c, 1)
                done = True
                applied += 1
                break
        if not done:
            print(f"  skip (not unique): {old.strip().splitlines()[0][:60]}")

    (ROOT / TARGET).write_bytes(text.encode("utf-8"))
    print(f"rewrote {TARGET}: {applied}/{len(REPLACEMENTS)} replacements")
    return 0


if __name__ == "__main__":
    sys.exit(main())
