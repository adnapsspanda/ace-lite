"""Byte-exact patch: snippet limits become part of the cache key payload.

Two edits in ``cache.py``: accept the two new keyword arguments, and include
them in the hashed payload. Both are given defaults so existing callers that do
not pass them keep working.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = "src/ace_lite/index_stage/cache.py"

SIG_OLD = """    chunk_disclosure: str,
    exact_search_enabled: bool,"""
SIG_NEW = """    chunk_disclosure: str,
    chunk_snippet_max_lines: int = 0,
    chunk_snippet_max_chars: int = 0,
    exact_search_enabled: bool = False,"""

PAYLOAD_OLD = """        "chunk_disclosure": str(chunk_disclosure or ""),
        "exact_search_enabled": bool(exact_search_enabled),"""
PAYLOAD_NEW = """        "chunk_disclosure": str(chunk_disclosure or ""),
        # The snippet limits decide the text a caller reads, so they belong in
        # the key: changing either one must produce a cache miss, not the old
        # snippet back.
        "chunk_snippet_max_lines": int(chunk_snippet_max_lines),
        "chunk_snippet_max_chars": int(chunk_snippet_max_chars),
        "exact_search_enabled": bool(exact_search_enabled),"""


def main() -> int:
    raw = subprocess.run(
        ["git", "cat-file", "-p", f"HEAD:{TARGET}"],
        capture_output=True,
        check=True,
        cwd=ROOT,
    ).stdout
    text = raw.decode("utf-8")

    for old, new, label in (
        (SIG_OLD, SIG_NEW, "signature"),
        (PAYLOAD_OLD, PAYLOAD_NEW, "payload"),
    ):
        applied = False
        for old_c, new_c in ((old, new), (old.replace("\n", "\r\n"), new.replace("\n", "\r\n"))):
            if text.count(old_c) == 1:
                text = text.replace(old_c, new_c, 1)
                applied = True
                break
        if not applied:
            raise SystemExit(f"{label}: anchor not unique")

    (ROOT / TARGET).write_bytes(text.encode("utf-8"))
    print(f"rewrote {TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
