"""Byte-exact patch: CJK bigrams become real section tokens (M3).

`docs_channel_loading._TOKEN_RE = [a-z0-9_]+` extracts nothing from Chinese, so
1033 of 1768 CJK sections carry an empty `heading_tokens` map and cannot be
matched by any query token in any language.

This patch adds CJK bigrams (and the whole run, for short headings) to
`token_counts`, and bumps the section-cache schema so previously cached
token-less sections are rebuilt instead of silently reused.

Newlines in this file are mixed, so each region is matched byte-exactly and the
insertion reuses the newline style of the anchor.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LOADING = "src/ace_lite/index_stage/docs_channel_loading.py"
CHANNEL = "src/ace_lite/index_stage/docs_channel.py"

REGEX_OLD = '_TOKEN_RE = re.compile(r"[a-z0-9_]+")'
REGEX_NEW = (
    '_TOKEN_RE = re.compile(r"[a-z0-9_]+")\n'
    '# Chinese is written without spaces, so the ASCII token regex above yields\n'
    '# nothing for it: 1033 of 1768 CJK sections had an empty heading_tokens map\n'
    '# and could not be matched by any query token. Bigrams are the standard\n'
    '# cheap segmentation for this -- no dictionary, no external dependency -- and\n'
    '# a whole run is kept as well so short headings ("阶段") stay matchable.\n'
    '_CJK_RUN_RE = re.compile(r"[\\u4e00-\\u9fff]+")'
)

TOKENS_OLD = '''def token_counts(text: str) -> Counter[str]:
    counter: Counter[str] = Counter()
    for token in _TOKEN_RE.findall(str(text or "").lower()):
        if len(token) < 2:
            continue
        counter[token] += 1
    return counter
'''

TOKENS_NEW = '''def cjk_tokens(text: str) -> list[str]:
    """CJK bigrams plus whole runs, for text the ASCII regex cannot see."""
    terms: list[str] = []
    for run in _CJK_RUN_RE.findall(str(text or "")):
        if len(run) >= 2:
            terms.extend(run[index : index + 2] for index in range(len(run) - 1))
            terms.append(run)
        elif run:
            terms.append(run)
    return terms


def token_counts(text: str) -> Counter[str]:
    counter: Counter[str] = Counter()
    raw = str(text or "")
    for token in _TOKEN_RE.findall(raw.lower()):
        if len(token) < 2:
            continue
        counter[token] += 1
    for token in cjk_tokens(raw):
        counter[token] += 1
    return counter
'''

SCHEMA_OLD = '_DOCS_SECTION_CACHE_SCHEMA = "docs-sections-cache-v1"'
SCHEMA_NEW = (
    '# v2: sections now carry CJK bigram tokens. The schema is part of the cache\n'
    '# key, so bumping it forces a rebuild instead of reusing v1 sections whose\n'
    '# token maps are empty for Chinese text.\n'
    '_DOCS_SECTION_CACHE_SCHEMA = "docs-sections-cache-v2"'
)


def patch(path: str, pairs: tuple[tuple[str, str], ...]) -> None:
    raw = subprocess.run(
        ["git", "cat-file", "-p", f"HEAD:{path}"],
        capture_output=True,
        check=True,
        cwd=ROOT,
    ).stdout
    text = raw.decode("utf-8")
    for old, new in pairs:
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
            raise SystemExit(f"{path}: anchor not unique: {old.splitlines()[0][:60]}")
    (ROOT / path).write_bytes(text.encode("utf-8"))
    print(f"rewrote {path}")


def main() -> int:
    patch(LOADING, ((REGEX_OLD, REGEX_NEW), (TOKENS_OLD, TOKENS_NEW)))
    patch(CHANNEL, ((SCHEMA_OLD, SCHEMA_NEW),))
    return 0


if __name__ == "__main__":
    sys.exit(main())
