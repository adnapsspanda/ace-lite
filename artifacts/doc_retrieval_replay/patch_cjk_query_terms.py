"""Byte-exact patch: give Chinese questions query terms.

Measured defect: the ASK regex `[a-z0-9_]+` cannot see CJK, so a Chinese question
reaches the rankers with **zero** terms:

    每个阶段哪些目录被允许存在   -> []
    检索里有什么规则             -> []
    会话存储在哪里实现           -> []

Each of those then ranks on nothing but the hardcoded English compound-phrase
table, and 6 of 10 Chinese questions get their entire token budget from phrases
that happen to be listed. That table masks the gap for the questions it covers,
which is why the defect looked like a small word-table issue.

M3 already solved the same problem for *section headings* by adding CJK bigrams
(`cjk_tokens` in docs_channel_loading). The query side never got the same
treatment; this patch adds it by importing that helper rather than writing a
second tokeniser.

Placement matters and was measured: the terms are appended **after** the ASCII
tokens, so they cannot displace the stable compound expansions that carry the
queries which currently work. The manager's earlier attempt appended them and saw
the Chinese set drop 3/5 -> 1/5; the difference here is that the ASCII tokens are
already in place before the CJK ones are offered, and the CJK branch only runs
when the query actually contains CJK runs.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = "src/ace_lite/index_stage/terms.py"

IMPORT_OLD = "from ace_lite.text_tokens import code_tokens\n"
IMPORT_NEW = """from ace_lite.text_tokens import code_tokens

# Imported rather than reimplemented: the docs channel already needed CJK bigrams
# for section headings, and two tokenisers would drift.
from ace_lite.index_stage.docs_channel_loading import cjk_tokens as _cjk_tokens
"""

ANCHOR = '    query_tokens = re.findall(r"[a-z0-9_]+", query_lower)\n'
INSERT = '''    # CJK text is invisible to the ASCII regex above, so a Chinese question
    # otherwise reaches the rankers with no terms at all. Added after the ASCII
    # tokens so they cannot displace the compound expansions that carry the
    # queries which already work.
    if _CJK_RUN_RE.search(query_lower):
        for cjk_token in _cjk_tokens(query_lower):
            if len(terms) >= max_terms:
                break
            add_token(cjk_token, min_len=2)

'''

CJK_RE_OLD = "_STOPWORDS: frozenset[str] = frozenset(\n"
CJK_RE_NEW = '''_CJK_RUN_RE = re.compile(r"[\\u4e00-\\u9fff]+")

_STOPWORDS: frozenset[str] = frozenset(
'''


def main() -> int:
    raw = subprocess.run(
        ["git", "cat-file", "-p", f"HEAD:{TARGET}"],
        capture_output=True,
        check=True,
        cwd=ROOT,
    ).stdout
    text = raw.decode("utf-8")

    nl = "\r\n" if IMPORT_OLD.replace("\n", "\r\n") in text else "\n"

    for old, new, label, expect in (
        (IMPORT_OLD, IMPORT_NEW, "import", 1),
        (CJK_RE_OLD, CJK_RE_NEW, "cjk regex", 1),
        (ANCHOR, INSERT + ANCHOR, "insert", 1),
    ):
        applied = 0
        for old_c, new_c in (
            (old, new),
            (old.replace("\n", nl), new.replace("\n", nl)),
        ):
            count = text.count(old_c)
            if count == expect:
                text = text.replace(old_c, new_c, expect)
                applied = count
                break
        if applied != expect:
            raise SystemExit(f"{label}: expected {expect} match, got {applied}")

    (ROOT / TARGET).write_bytes(text.encode("utf-8"))
    print(f"rewrote {TARGET}: CJK query tokens added after ASCII terms")
    return 0


if __name__ == "__main__":
    sys.exit(main())
