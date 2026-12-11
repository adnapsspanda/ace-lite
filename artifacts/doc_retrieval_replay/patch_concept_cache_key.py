"""Byte-exact patch: the concept-map version joins the candidate cache key.

Changing the map changes which sections match, exactly as changing a weight
does, so a cached candidate payload built under a different map must not be
reused. This is the same lesson as the earlier section-evidence and snippet
limit omissions: anything that changes ranking has to be in the key.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = "src/ace_lite/index_stage/runtime_bootstrap.py"

OLD = '''            "section_evidence_weight": float(
                policy.get("chunk_section_evidence_weight", 0.0) or 0.0
            ),
        },'''

NEW = '''            "section_evidence_weight": float(
                policy.get("chunk_section_evidence_weight", 0.0) or 0.0
            ),
            # The docs concept map decides which sections match a query, so its
            # version belongs here for the same reason the weights do.
            "docs_concept_mapping_version": _concept_mapping_version(),
        },'''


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
        (OLD, NEW),
        (OLD.replace("\n", "\r\n"), NEW.replace("\n", "\r\n")),
    ):
        if text.count(old_c) == 1:
            text = text.replace(old_c, new_c, 1)
            applied = True
            break
    if not applied:
        raise SystemExit("cache key anchor not unique")

    # Add the helper next to the other module-level helpers, just before the
    # settings-payload builder.
    anchor = "def _build_index_candidate_cache_settings_payload("
    index = text.find(anchor)
    if index < 0:
        raise SystemExit("settings payload builder not found")
    prefix = text[max(0, index - 4) : index]
    nl = "\r\n" if prefix.endswith("\r\n") else "\n"
    helper = (
        "def _concept_mapping_version() -> str:"
        + nl
        + '    """Version of the docs concept map; part of the candidate cache key."""'
        + nl
        + "    from ace_lite.index_stage.docs_concept_map import ("
        + nl
        + "        MAPPING_VERSION,"
        + nl
        + "    )"
        + nl
        + nl
        + "    return str(MAPPING_VERSION)"
        + nl
        + nl
        + nl
    )
    text = text[:index] + helper + text[index:]

    (ROOT / TARGET).write_bytes(text.encode("utf-8"))
    print(f"rewrote {TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
