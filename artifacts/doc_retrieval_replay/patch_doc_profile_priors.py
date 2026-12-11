"""Byte-exact patch: a docs profile must not receive the code-oriented priors.

This is the second half of the pair. Measured chain:

    routing alone                        -> doc_intent, but target still absent
    routing + source="configured"        -> target RANK 1

The blocker is the three code-oriented priors in priors.py, which only fire when
`source == "auto"`. That field records *who chose* the policy; what matters is
*which* policy was chosen. A `doc_intent` profile is a documentation profile, and
applying code-file heuristics on top makes the same profile behave differently
depending on how it was reached.

R round measured the risk: applying this without the routing fix cost
`legacy-zstd-decode` its file hit, because that code question had been
mislabelled `doc_intent` and the priors were the only thing keeping its source
file in the window. The routing rule that ships alongside this one is
`rules + named file`, which by measurement flips exactly one query, so it does
not change which questions are mislabelled -- and the regression gate is the
check on that claim, not this reasoning.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = "src/ace_lite/index_stage/priors.py"

SOURCE_DECL_OLD = '''    policy_source = str(policy.get("source") or "").strip().lower()
'''
SOURCE_DECL_NEW = '''    policy_source = str(policy.get("source") or "").strip().lower()
    # The three heuristics below are code-file heuristics (penalise tests/,
    # reward implementation dirs, favour "candidate rank" phrasing). They belong
    # to code-seeking profiles and not to a documentation profile, so they key
    # on the chosen profile rather than on who chose it -- otherwise the same
    # profile behaves differently depending on how it was reached.
    code_prior_eligible = (
        policy_source == "auto" and policy_name not in _DOC_POLICY_NAMES
    )
'''

DOC_NAMES_ANCHOR = "def apply_candidate_priors("
DOC_NAMES = '''# Profiles whose job is to surface documentation rather than code.
_DOC_POLICY_NAMES = frozenset({"doc_intent"})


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
        (SOURCE_DECL_OLD, SOURCE_DECL_NEW),
        (SOURCE_DECL_OLD.replace("\n", "\r\n"), SOURCE_DECL_NEW.replace("\n", "\r\n")),
    ):
        if text.count(old_c) == 1:
            text = text.replace(old_c, new_c, 1)
            applied = True
            break
    if not applied:
        raise SystemExit("source decl anchor not unique")

    gate_old = '        and policy_source == "auto"\n'
    gate_new = "        and code_prior_eligible\n"
    replaced = 0
    for old_c, new_c in (
        (gate_old, gate_new),
        (gate_old.replace("\n", "\r\n"), gate_new.replace("\n", "\r\n")),
    ):
        count = text.count(old_c)
        if count:
            text = text.replace(old_c, new_c)
            replaced = count
            break
    if replaced != 3:
        raise SystemExit(f"expected 3 gate occurrences, replaced {replaced}")

    if DOC_NAMES_ANCHOR not in text:
        raise SystemExit("apply_candidate_priors anchor not found")
    index = text.find(DOC_NAMES_ANCHOR)
    prefix = text[max(0, index - 4) : index]
    nl = "\r\n" if prefix.endswith("\r\n") else "\n"
    text = text[:index] + DOC_NAMES.replace("\n", nl) + text[index:]

    (ROOT / TARGET).write_bytes(text.encode("utf-8"))
    print(f"rewrote {TARGET}: 3 gates keyed on profile")
    return 0


if __name__ == "__main__":
    sys.exit(main())
