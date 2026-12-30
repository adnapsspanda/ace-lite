"""Prove the off/baseline path never reads the new index `literals` field.

Runs plan-quick with content boost explicitly off over (a) the frozen index and
(b) a copy with every `literals` key stripped, then compares the full result
payload except volatile timing/telemetry fields. Any read of the field would
change a score or a candidate ordering and break equality.
"""

from __future__ import annotations

import copy
import hashlib
import json
import sys
import tempfile
from pathlib import Path

from ace_lite.plan_quick import build_plan_quick

QUERIES = [
    "Which code expands a short exception name into the full exception vocabulary?",
    "How does the engine handle a planning error pattern such as a timeout?",
    "Where is the index cache invalidated when files change?",
    "Where does the indexer build the repository index?",
    "How does the LSP broker route requests?",
    "What controls plan quick candidate pool and truncation?",
    "How is the repository map built from the index?",
    "Which code computes benchmark scoring metrics such as precision at k?",
    "Where is schema validation of query plans implemented?",
]
VOLATILE = {
    "elapsed_ms",
    "started_at",
    "finished_at",
    "indexed_at",
    "generated_at",
    "index_hash",
    "index_cache_path",
    "total_ms",
}


def _canonical(payload: object) -> str:
    if isinstance(payload, dict):
        return json.dumps(
            {k: _canonical(v) for k, v in sorted(payload.items()) if k not in VOLATILE},
            sort_keys=True,
            ensure_ascii=False,
            separators=(",", ":"),
        )
    if isinstance(payload, list):
        return "[" + ",".join(_canonical(v) for v in payload) + "]"
    return json.dumps(payload, ensure_ascii=False, sort_keys=True)


def _run(index_path: Path, root: Path, query: str) -> dict:
    return build_plan_quick(
        query=query,
        root=root,
        languages="python,typescript,javascript,markdown",
        top_k_files=8,
        repomap_top_k=24,
        index_cache_path=str(index_path),
        index_incremental=False,
        content_boost=False,
        include_rows=True,
    )


def main() -> int:
    index_path = Path(sys.argv[1])
    root = Path(sys.argv[2])
    arm = sys.argv[3] if len(sys.argv) > 3 else "off"
    payload = json.loads(index_path.read_text(encoding="utf-8"))
    stripped = copy.deepcopy(payload)
    removed = 0
    for meta in stripped.get("files", {}).values():
        if "literals" in meta:
            del meta["literals"]
            removed += 1
    with tempfile.TemporaryDirectory() as tmp:
        stripped_path = Path(tmp) / "index-stripped.json"
        stripped_path.write_text(json.dumps(stripped, ensure_ascii=False), encoding="utf-8")
        report = {
            "arm": arm,
            "index": str(index_path),
            "files_with_literals_removed": removed,
            "queries": len(QUERIES),
            "identical": 0,
            "mismatches": [],
        }
        for query in QUERIES:
            full = _canonical(_run(index_path, root, query))
            bare = _canonical(_run(stripped_path, root, query))
            if full == bare:
                report["identical"] += 1
            else:
                report["mismatches"].append(
                    {
                        "query": query,
                        "full_sha256": hashlib.sha256(full.encode()).hexdigest(),
                        "stripped_sha256": hashlib.sha256(bare.encode()).hexdigest(),
                    }
                )
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if not report["mismatches"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
