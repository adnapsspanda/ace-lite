"""Where exactly do the two remaining Chinese cases lose their file?

Both are recall failures but they fail at different depths, and the difference
decides whether anything inside this repo can fix them.

  zh-which-directory-each-stage  -> routes to `general`, extract_terms = []
  zh-how-does-docs-channel-load  -> routes to `doc_intent`, wide rank 83

For the second one, the file IS in the pool at rank 83 when the cutoff is lifted,
so the question is what sits above it: code files scored by the code channel, or
nothing relevant. This prints the top of the wide pool with the docs channel's own
evidence count, so the gap is described rather than guessed.
"""

from __future__ import annotations

import json
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

from known_ceilings import prepare  # noqa: E402

DOCS = "docs/directory-conventions.md"
QUERIES = {
    "zh-which-directory-each-stage": "每个阶段哪些目录被允许存在",
    "zh-how-does-docs-channel-load": "文档通道如何加载章节",
}


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_zh_miss_depth.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    from ace_lite.cli_app.orchestrator_factory import run_plan

    report: dict[str, object] = {}
    with tempfile.TemporaryDirectory(prefix="depth-") as tmp:
        root = prepare(Path(tmp))
        for name, query in QUERIES.items():
            index = run_plan(
                root=str(root),
                repo="dsh-rust",
                skills_dir=str(root / "skills"),
                top_k_files=200,
                chunk_disclosure="refs",
                query=query,
            )["index"]
            files = [str(r.get("path") or "") for r in index.get("candidate_files", [])]
            docs = index.get("docs") or {}
            rank = files.index(DOCS) + 1 if DOCS in files else 0
            evidence = docs.get("evidence") or []
            report[name] = {
                "query": query,
                "docs_enabled": docs.get("enabled"),
                "docs_reason": docs.get("reason"),
                "evidence_count": len(evidence),
                "wide_rank": rank,
                "pool_size": len(files),
                "first_8": files[:8],
            }
            print(f"== {name}: {query}")
            print(f"   docs_enabled={docs.get('enabled')} reason={docs.get('reason')}")
            print(f"   evidence_count={len(evidence)}  pool={len(files)}  wide_rank={rank}")
            print(f"   first 8: {files[:8]}")
            if evidence:
                print(f"   evidence[0]: {str(evidence[0])[:160]}")
            print()

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
