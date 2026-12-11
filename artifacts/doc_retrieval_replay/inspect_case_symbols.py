"""Show what the pipeline returns for one case, so truth can be checked against
what the chunker can actually emit under the real query.

Prints the returned chunk symbols and whether each truth symbol appears among
the file's indexable symbols at all -- distinguishing "we asked for something
that does not exist as a chunk" from "the chunk exists but did not make topK".
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any


def safe_call(fn: Any, **kwargs: Any) -> Any:
    import inspect

    params = inspect.signature(fn).parameters
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return fn(**kwargs)
    return fn(**{k: v for k, v in kwargs.items() if k in params})


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: inspect_case_symbols.py <corpus-root> <case_id>", file=sys.stderr)
        return 2
    root, case_id = argv[1], argv[2]

    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from cases_frozen import ALL_CASES, VERDICT_QUERIES

    truth = next(c for c in ALL_CASES if c.case_id == case_id)
    query = VERDICT_QUERIES[case_id]

    from ace_lite.cli_app.orchestrator_factory import run_plan

    index = run_plan(
        root=root,
        repo="dsh-rust",
        skills_dir=str(Path(root) / "skills"),
        top_k_files=8,
        chunk_disclosure="refs",
        query=query,
    )["index"]

    print(f"query: {query}")
    print(f"files: {[str(r.get('path')) for r in index.get('candidate_files', [])]}")
    print("\nreturned chunk symbols:")
    for chunk in index.get("candidate_chunks", []) or []:
        print(
            f"  {str(chunk.get('path')):40} {chunk.get('lineno')}-{chunk.get('end_lineno')}"
            f"  {chunk.get('qualified_name')}"
        )

    # Do the truth symbols exist among indexable symbols for their file?
    from ace_lite.indexer import build_index

    built = safe_call(build_index, root_dir=root, root=root)
    files_map = built.get("files", built) if isinstance(built, dict) else built
    print("\ntruth symbol availability in index:")
    for spec in truth.symbols:
        entry = files_map.get(spec.path) if isinstance(files_map, dict) else None
        names = []
        if isinstance(entry, dict):
            for sym in entry.get("symbols") or []:
                qualified = str(sym.get("qualified_name") or sym.get("name") or "")
                names.append(qualified)
        present = any(n.split("::")[-1] == spec.symbol for n in names)
        print(f"  {spec.path}::{spec.symbol} -> indexable={present}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
