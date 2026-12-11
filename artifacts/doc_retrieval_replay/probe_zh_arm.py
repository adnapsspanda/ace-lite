"""Compare an arm against the current Chinese baseline, using the real runner.

Establishes the zh baseline on the pinned corpus, then (optionally) re-measures
after a production change, so a Chinese regression is visible as a number. The
gate already does this after the change is committed; this is the same comparison
made before committing, on the same corpus and the same entry point.

Usage:
    probe_zh_arm.py <out.json>            # baseline only
"""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))

from known_ceilings import prepare  # noqa: E402


def run_zh(corpus: Path, out: Path) -> dict:
    proc = subprocess.run(
        [sys.executable, "-X", "utf8", str(HERE / "run_zh_cases.py"), str(corpus), str(out)],
        capture_output=True,
        text=True,
        cwd=ROOT,
    )
    if not out.is_file():
        raise SystemExit(f"zh run failed:\n{proc.stdout[-1500:]}\n{proc.stderr[-1500:]}")
    return json.loads(out.read_text(encoding="utf-8"))


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_zh_arm.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    with tempfile.TemporaryDirectory(prefix="zh-") as tmp:
        corpus = prepare(Path(tmp))
        doc = run_zh(corpus, Path(tmp) / "zh.json")

    rows = doc["rows"]
    print(f"{'case':36} {'route':11} {'file':>5}  query")
    for r in rows:
        print(
            f"{r['case_id']:36} {r['route']:11} "
            f"{('Y' if r['file_hit'] else '-'):>5}  {r['query']}"
        )
    print()
    print(f"summary: {doc['summary']}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(doc, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    print(f"file_hits = {doc['summary']['file_hits']}/{doc['summary']['file_n']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
