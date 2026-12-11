"""Reproduce the snippet answer-coverage gap on the tracked question.

Runs the public ``run_plan`` entry twice on the same cold corpus copy -- once
with the default ``refs`` disclosure, once with ``snippet`` -- and reports what
the caller can actually read for section 1.1.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

QUERY = "why can the core crate not be named core and what package name is used instead"
TARGET_PATH = "docs/directory-conventions.md"

# Two facts the question asks for. Anchors rather than line numbers, so they
# survive line moves in a refreshed corpus.
FACT_ANCHORS = {
    "shadow_reason": ("sysroot",),
    "package_name": ("dsh-core",),
}


def _find_target_chunk(chunks: list[dict[str, Any]]) -> dict[str, Any] | None:
    for item in chunks:
        if str(item.get("path") or "") != TARGET_PATH:
            continue
        if "1.1" not in str(item.get("qualified_name") or ""):
            continue
        return item
    return None


def _visible_text(chunk: dict[str, Any] | None, root: str) -> str:
    """Everything a caller of the index payload can read for this chunk."""
    if not isinstance(chunk, dict):
        return ""
    parts = [
        str(chunk.get(key) or "")
        for key in ("snippet", "signature")
    ]
    text = "\n".join(part for part in parts if part)
    disclosure = str(chunk.get("disclosure") or "")
    if disclosure == "refs" and not text.strip():
        # refs mode returns a line range; a caller must read it to get answer.
        start = int(chunk.get("lineno") or 0)
        end = int(chunk.get("end_lineno") or start)
        path = Path(root) / TARGET_PATH
        if path.is_file() and start > 0:
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            text = "\n".join(lines[start - 1 : end])
    return text


def run_mode(root: str, disclosure: str) -> dict[str, Any]:
    from ace_lite.cli_app.orchestrator_factory import run_plan

    index = run_plan(
        root=root,
        repo="dsh-rust",
        skills_dir=str(Path(root) / "skills"),
        top_k_files=8,
        chunk_disclosure=disclosure,
        query=QUERY,
    )["index"]

    chunks = index.get("candidate_chunks", []) or []
    target = _find_target_chunk(chunks)
    visible = _visible_text(target, root)

    facts = {
        name: any(anchor in visible for anchor in anchors)
        for name, anchors in FACT_ANCHORS.items()
    }
    position = None
    if target is not None:
        for idx, item in enumerate(chunks):
            if item is target:
                position = idx + 1
                break

    return {
        "disclosure": disclosure,
        "n_chunks": len(chunks),
        "target_position": position,
        "target_lineno": int((target or {}).get("lineno") or 0),
        "target_end_lineno": int((target or {}).get("end_lineno") or 0),
        "visible_chars": len(visible),
        "facts": facts,
        "answer_complete": all(facts.values()),
        "visible_text": visible,
    }


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: snippet_answer_probe.py <corpus-root> <output.json>", file=sys.stderr)
        return 2
    root, out_path = argv[1], Path(argv[2])

    report = {"query": QUERY, "modes": {}}
    for disclosure in ("refs", "snippet"):
        report["modes"][disclosure] = run_mode(root, disclosure)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    for name, data in report["modes"].items():
        facts = data["facts"]
        print(
            f"{name:8} pos={data['target_position']} lines={data['target_lineno']}-"
            f"{data['target_end_lineno']} chars={data['visible_chars']:4} "
            f"shadow={facts['shadow_reason']} pkg={facts['package_name']} "
            f"complete={data['answer_complete']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
