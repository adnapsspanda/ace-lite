"""Byte-exact patch: put snippet limits in the candidate cache key.

``chunk_disclosure`` is already part of the key, but ``snippet_max_lines`` and
``snippet_max_chars`` are not, even though both change the text a caller reads.
Changing either one used to return the previously cached snippet, which is why
a snippet fix could look like it had no effect.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = "src/ace_lite/index_stage/runtime_bootstrap.py"

OLD = """        chunk_disclosure=str(chunking_cfg.disclosure),
"""

NEW = """        chunk_disclosure=str(chunking_cfg.disclosure),
        chunk_snippet_max_lines=int(chunking_cfg.snippet_max_lines),
        chunk_snippet_max_chars=int(chunking_cfg.snippet_max_chars),
"""


def main() -> int:
    raw = subprocess.run(
        ["git", "cat-file", "-p", f"HEAD:{TARGET}"],
        capture_output=True,
        check=True,
        cwd=ROOT,
    ).stdout
    text = raw.decode("utf-8")

    # The KEY builder and the settings payload are separate call sites; only the
    # key builder takes chunk_snippet_* arguments. Locate it by the call that
    # also passes chunk_disclosure=.
    variants = [
        (OLD, NEW),
        (OLD.replace("\n", "\r\n"), NEW.replace("\n", "\r\n")),
    ]
    for old_c, new_c in variants:
        if text.count(old_c) == 1:
            text = text.replace(old_c, new_c, 1)
            break
    else:
        raise SystemExit(
            "cache-key anchor not unique: found "
            + str(sum(text.count(old_c) for old_c, _ in variants))
        )

    (ROOT / TARGET).write_bytes(text.encode("utf-8"))
    print(f"rewrote {TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
