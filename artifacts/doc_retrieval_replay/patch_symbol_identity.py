"""Byte-exact patch: symbol identity becomes qualified name + kind (D3).

Current rule: a symbol matches when ``qualified_name.split("::")[-1] == spec.symbol``.
That is what lets ``JsonlEventStore.TailPolicy`` -- a field -- stand in for the
type ``TailPolicy``: both end in ``TailPolicy``, so the case scores a hit while
the type was never delivered.

After this patch a ``SymbolSpec`` may declare:

* ``qualified_name`` -- the exact name the pipeline should return,
* ``kind`` -- the expected kind when it matters,
* ``legacy_tail`` -- keep the old last-segment rule for specs that have not been
  migrated yet, so the change is additive rather than a flag day.

A spec that declares ``qualified_name`` matches only on exact equality (and on
``kind`` when given). ``try_match`` returns a diagnostic reason so a red test
can say *why* it failed instead of just "no hit".
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = "artifacts/doc_retrieval_replay/gate.py"

SPEC_OLD = '''@dataclass(frozen=True)
class SymbolSpec:
    """A code answer identified by path and symbol name."""

    path: str
    symbol: str
'''

SPEC_NEW = '''@dataclass(frozen=True)
class SymbolSpec:
    """A code answer identified by path and symbol name.

    ``qualified_name`` is the authoritative identity (decision D3): a field
    ``JsonlEventStore.TailPolicy`` and the type ``TailPolicy`` are two different
    symbols and neither may stand in for the other. ``symbol`` is kept as the
    short name for diagnostics and for the legacy path.

    ``legacy_tail=True`` keeps the old "same last segment" rule for a spec that
    has not been migrated to a qualified name yet, so this change can land
    incrementally instead of requiring every case to move at once.
    """

    path: str
    symbol: str
    qualified_name: str = ""
    kind: str = ""
    legacy_tail: bool = False

    def try_match(self, *, path: str, qualified_name: str, kind: str) -> str:
        """Return ``""`` on a match, otherwise a diagnostic reason."""
        if str(path or "") != self.path:
            return "path_mismatch"
        got_name = str(qualified_name or "")
        got_kind = str(kind or "")

        if self.qualified_name:
            if got_name != self.qualified_name:
                # Same last segment but a different fully-qualified symbol is
                # exactly the confusion D3 exists to forbid.
                if got_name.split("::")[-1].split(".")[-1] == self.symbol:
                    return f"same_tail_different_symbol:{got_name}"
                return f"name_mismatch:{got_name}"
            if self.kind and got_kind != self.kind:
                return f"kind_mismatch:{got_kind}"
            return ""

        tail = got_name.split("::")[-1].split(".")[-1]
        if tail != self.symbol:
            return f"tail_mismatch:{got_name}"
        if self.kind and got_kind != self.kind:
            return f"kind_mismatch:{got_kind}"
        if not self.legacy_tail:
            return f"legacy_tail_not_allowed:{got_name}"
        return ""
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
        (SPEC_OLD, SPEC_NEW),
        (SPEC_OLD.replace("\n", "\r\n"), SPEC_NEW.replace("\n", "\r\n")),
    ):
        if text.count(old_c) == 1:
            text = text.replace(old_c, new_c, 1)
            applied = True
            break
    if not applied:
        raise SystemExit("SymbolSpec anchor not unique")

    (ROOT / TARGET).write_bytes(text.encode("utf-8"))
    print(f"rewrote {TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
