"""Prove the D4 guard fires by temporarily injecting a violation.

A guard that has never been observed to fail is not a guard. This writes a
frozen question fragment into the concept map file, runs the guard test, then
restores the original bytes in a finally block.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = ROOT / "src/ace_lite/index_stage/docs_concept_map.py"
MARKER = '    ("inventory", ("清单",), "repo"),\n'
INJECT = '    ("which directory is allowed to exist at each stage", ("x",), "generic"),\n'

PYTEST = str(ROOT / ".venv/Scripts/python.exe")
TEST = "tests/unit/test_docs_concept_map.py::test_concept_map_contains_no_frozen_question_text"


def run_guard() -> tuple[int, str]:
    proc = subprocess.run(
        [PYTEST, "-m", "pytest", "-q", TEST],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    return proc.returncode, (proc.stdout or "") + (proc.stderr or "")


def main() -> int:
    original = TARGET.read_bytes()
    text = original.decode("utf-8")
    anchor = MARKER
    if anchor not in text:
        alt = MARKER.replace("\n", "\r\n")
        if alt not in text:
            print("anchor not found")
            return 2
        anchor = alt
        inject = INJECT.replace("\n", "\r\n")
    else:
        inject = INJECT

    try:
        TARGET.write_bytes(text.replace(anchor, anchor + inject, 1).encode("utf-8"))
        code, output = run_guard()
        if code == 0:
            print("GUARD IS USELESS: it passed with a frozen question in the map")
            return 1
        print("guard fired as intended (exit", code, ")")
        for line in output.splitlines():
            if "frozen" in line or "answer key" in line or "assert" in line:
                print("   ", line.strip()[:150])
    finally:
        TARGET.write_bytes(original)
        print("restored", TARGET.name)

    code, output = run_guard()
    print("after restore: exit", code, "->", output.strip().splitlines()[-1][:80])
    return 0


if __name__ == "__main__":
    sys.exit(main())
