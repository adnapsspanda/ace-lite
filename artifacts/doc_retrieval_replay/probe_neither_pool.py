"""Are the `neither` targets even in the section pool the channel ranks over?

`SECTION_GAP` from the previous probe says the channel ran, produced 8 evidence
entries, and the target document was not among them. Two mechanisms produce that
same symptom and they need different fixes:

  * the target document was never *loaded* into the section pool
    (`_load_sections` has `max_files=160`, so a document beyond the cap is
    invisible no matter how well it would score)
  * the document was loaded but none of its sections matched the query

So this asks only the pool-membership question, which is a factual question about
the loader -- not a ranking reconstruction. To stay consistent with the rule that
learned three times over ("never re-implement ranking"), it reads the pooled
section list and checks membership; it does **not** re-rank anything.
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

TARGETS = (
    "docs/dsh-rust-architecture-v2.md",
    "docs/dsh-reuse-policy.md",
    "docs/capability-matrix.md",
)


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: probe_neither_pool.py <out.json>", file=sys.stderr)
        return 2
    out_path = Path(argv[1])

    from ace_lite.index_stage import docs_channel as dc

    report: dict[str, object] = {}
    with tempfile.TemporaryDirectory(prefix="pool-") as tmp:
        root = prepare(Path(tmp))
        sections, *_ = dc._load_sections(
            root=root, max_files=160, max_section_chars=2600
        )

        pooled_paths = [str(s.get("path") or "") for s in sections]
        unique_docs = sorted(set(pooled_paths))
        report["pool"] = {
            "n_sections": len(sections),
            "n_documents": len(unique_docs),
        }
        print(f"section pool: {len(sections)} sections over {len(unique_docs)} documents")

        for target in TARGETS:
            present = pooled_paths.count(target)
            row = {
                "in_pool": present > 0,
                "n_sections_loaded": present,
                "exists_on_disk": (root / target).is_file(),
            }
            if present:
                # Show the headings so it is visible whether any of them could
                # plausibly match a question about the topic.
                heads = [
                    str(s.get("heading") or "")
                    for s in sections
                    if str(s.get("path") or "") == target
                ]
                row["headings_sample"] = heads[:12]
            report[target] = row
            print(f"  {'IN ' if present else 'OUT'} {target}  sections={present}")

        # How many documents were dropped by the cap?
        on_disk = sorted(
            p.relative_to(root).as_posix()
            for p in root.glob("docs/**/*.md")
            if p.is_file()
        )
        report["docs_on_disk"] = len(on_disk)
        report["docs_pooled"] = len(unique_docs)
        missing = [d for d in on_disk if d not in unique_docs]
        report["n_docs_not_pooled"] = len(missing)
        report["docs_not_pooled_sample"] = missing[:15]
        print(
            f"\ndocs on disk={len(on_disk)}  pooled={len(unique_docs)}  "
            f"not pooled={len(missing)}"
        )
        for d in missing[:10]:
            print(f"   not pooled: {d}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
