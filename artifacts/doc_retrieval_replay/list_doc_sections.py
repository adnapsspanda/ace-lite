"""List real sections from candidate documents, so v2 truth is read off the corpus.

The v1 docs cases all point at one file, which makes the section column a
single-document measurement. v2 needs sections from at least three different
documents; this prints the actual heading and line range so the truth is copied
from evidence.
"""

from __future__ import annotations

import sys
from pathlib import Path

DOCS = (
    "docs/dsh-rust-architecture-v2.md",
    "docs/dsh-reuse-policy.md",
    "docs/capability-matrix.md",
    "docs/c01-web-contract.md",
    "docs/dsh-rust-architecture-review.md",
    "docs/entry-parity.md",
)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: list_doc_sections.py <corpus-root>", file=sys.stderr)
        return 2
    root = Path(argv[1])

    for rel in DOCS:
        path = root / rel
        if not path.is_file():
            print(f"{rel}: MISSING")
            continue
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        heads = [
            (i + 1, line)
            for i, line in enumerate(lines)
            if line.startswith("## ") or line.startswith("### ")
        ]
        print(f"=== {rel}  ({len(lines)} lines, {len(heads)} headings)")
        for idx, (lineno, text) in enumerate(heads):
            end = heads[idx + 1][0] - 1 if idx + 1 < len(heads) else len(lines)
            print(f"  {lineno:4}-{end:4}  {text[:78]}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
