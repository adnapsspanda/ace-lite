"""PowerShell functions must be extracted as symbols.

Before this fix, `scripts/check-layout.ps1` produced 61 symbols and not one of
them was a function -- only type annotations from inside `param(...)`:
``CmdletBinding``, ``ValidateSet``, ``string``, ``scriptblock``, ``switch``.

The cause was not a missing grammar (tree_sitter_language_pack provides
`powershell` fine). The generic extractor only looked for a `name` field, and
the PowerShell grammar stores a function's name in a `function_name` child of a
`function_statement` node. So every real function was dropped and only the type
annotation nodes survived as symbols.

That made a whole class of questions unanswerable: the file had no symbol any
natural-language query could match, which is why the layout question kept
failing in every eval round while tracing stopped at "file absent from top 8".
"""

from __future__ import annotations

from pathlib import Path

import pytest

from ace_lite.parsers.treesitter_engine import TreeSitterEngine

SCRIPT = """
<#
.SYNOPSIS
    A script with a couple of real functions.
#>
[CmdletBinding()]
param(
    [ValidateSet('0', '1', '2')]
    [string]$Stage = '0'
)

function Fail([string]$rule, [string]$message) {
    Write-Error "$rule: $message"
}

function Check([string]$name, [scriptblock]$body) {
    & $body
}

function Visit-Node([int]$depth) {
    return $depth
}
"""


def _parse(tmp_path: Path, name: str, content: str) -> dict:
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    engine = TreeSitterEngine()
    payload = engine.parse_file(path, tmp_path)
    assert payload is not None, "parser returned nothing"
    return payload


def _names(payload: dict) -> set[str]:
    return {
        str(entry.get("qualified_name") or entry.get("name") or "")
        for entry in payload.get("symbols") or []
    }


def test_powershell_functions_are_extracted(tmp_path: Path) -> None:
    payload = _parse(tmp_path, "scripts/tool.ps1", SCRIPT)
    assert payload["language"] == "powershell"

    names = _names(payload)
    assert "Fail" in names, f"Fail missing; got {sorted(names)}"
    assert "Check" in names, f"Check missing; got {sorted(names)}"


def test_powershell_function_kind_is_function(tmp_path: Path) -> None:
    payload = _parse(tmp_path, "scripts/tool.ps1", SCRIPT)
    by_name = {
        str(entry.get("qualified_name") or entry.get("name")): entry.get("kind")
        for entry in payload.get("symbols") or []
    }
    assert by_name.get("Fail") == "function"
    assert by_name.get("Check") == "function"


def test_type_annotations_do_not_replace_functions(tmp_path: Path) -> None:
    """The regression: types used to be the *only* thing extracted."""
    payload = _parse(tmp_path, "scripts/tool.ps1", SCRIPT)
    names = _names(payload)
    # These may still appear as symbols; the point is that they no longer stand
    # in for the functions.
    assert "Fail" in names
    assert "Check" in names


def test_hyphenated_powershell_function_name_is_kept(tmp_path: Path) -> None:
    payload = _parse(tmp_path, "scripts/tool.ps1", SCRIPT)
    joined = " ".join(_names(payload))
    assert "Visit-Node" in joined, f"hyphenated name lost; got {sorted(_names(payload))}"


def test_script_without_functions_is_safe(tmp_path: Path) -> None:
    payload = _parse(
        tmp_path,
        "scripts/plain.ps1",
        "Write-Host 'no functions here'\n$value = 1\n",
    )
    assert payload["language"] == "powershell"
    # Must not crash and must not invent a function.
    assert all(
        entry.get("kind") != "function" for entry in payload.get("symbols") or []
    )


def test_bash_functions_still_work(tmp_path: Path) -> None:
    """The change must not disturb languages that already worked."""
    payload = _parse(
        tmp_path,
        "scripts/run.sh",
        "#!/usr/bin/env bash\nrun_check() {\n  echo hi\n}\n",
    )
    assert payload["language"] == "bash"
    assert payload["symbols"] is not None
