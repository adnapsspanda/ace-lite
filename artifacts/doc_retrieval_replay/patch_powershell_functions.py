"""Byte-exact patch: teach the symbol extractor about PowerShell functions.

Measured: `scripts/check-layout.ps1` is indexed with 61 symbols, none of which
is a function -- only `CmdletBinding`, `ValidateSet`, `string`, `scriptblock`.
The file defines two real functions (`Fail`, `Check`) and the grammar does
expose them, as:

    function_statement
      function
      function_name        <- "Fail"
      function_parameter_declaration
      ...

The extractor only recognises `function_definition` / `function_declaration`, so
every PowerShell function was dropped. Because the extractor then fell through
to generic named declarations, the *type annotations* inside `param(...)` became
the file's symbols -- which is why the file could never match a natural question.

This adds `function_statement` (and `function_definition`-equivalent handling
for the `function_name` child) to the scope and symbol walk.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = "src/ace_lite/parsers/treesitter_engine.py"

SCOPE_OLD = """            if lowered == "function_definition":
                return "function"
"""
SCOPE_NEW = """            if lowered == "function_definition":
                return "function"
            # PowerShell / PowerShell-like grammars name a function
            # `function_statement` with the name in a `function_name` child.
            if lowered in {"function_statement", "function_definition_statement"}:
                return "function"
"""

# The name lookup has to know where PowerShell keeps the name.
NAME_OLD = """                name_node = node.child_by_field_name("name") if hasattr(node, "child_by_field_name") else None
                name = self._node_text(name_node).strip() if name_node is not None else ""
                if node_type == "constructor_definition":
                    name = "constructor"
"""
NAME_NEW = """                name_node = node.child_by_field_name("name") if hasattr(node, "child_by_field_name") else None
                name = self._node_text(name_node).strip() if name_node is not None else ""
                if not name and node_type == str(getattr(node, "type", "") or "") and \\
                        node_type.lower() in {"function_statement", "function_definition_statement"}:
                    # `child_by_field_name("name")` is empty for PowerShell; the
                    # name lives in a `function_name` child node.
                    name = self._child_text_by_type(node, "function_name")
                if node_type == "constructor_definition":
                    name = "constructor"
"""

HELPER_ANCHOR = "    def _find_identifier_like("
HELPER = '''    def _child_text_by_type(self, node: Any, child_type: str) -> str:
        """Text of the first descendant whose node type matches."""
        if not hasattr(node, "children"):
            return ""
        for child in node.children:
            if str(getattr(child, "type", "") or "") == child_type:
                return self._node_text(child).strip()
            found = self._child_text_by_type(child, child_type)
            if found:
                return found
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

    for old, new, label in (
        (SCOPE_OLD, SCOPE_NEW, "scope"),
        (NAME_OLD, NAME_NEW, "name"),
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

    if HELPER_ANCHOR not in text:
        raise SystemExit("helper anchor not found")
    prefix = text[max(0, text.find(HELPER_ANCHOR) - 4) : text.find(HELPER_ANCHOR)]
    nl = "\r\n" if prefix.endswith("\r\n") else "\n"
    text = text.replace(
        HELPER_ANCHOR, HELPER.replace("\n", nl) + HELPER_ANCHOR, 1
    )

    (ROOT / TARGET).write_bytes(text.encode("utf-8"))
    print(f"rewrote {TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
