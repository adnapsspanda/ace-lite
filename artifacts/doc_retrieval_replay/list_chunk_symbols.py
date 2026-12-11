"""List the chunk symbols the builder actually produces for a given file.

Truth values must be checked against what the pipeline can emit, not against
what the source file contains: a private helper never becomes a chunk of its
own, so naming it in the case set would make the case unpassable.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any


def safe_call(fn: Any, **kwargs: Any) -> Any:
    import inspect

    params = inspect.signature(fn).parameters
    has_var_kw = any(
        p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()
    )
    if has_var_kw:
        return fn(**kwargs)
    filtered = {k: v for k, v in kwargs.items() if k in params}
    return fn(**filtered)


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: list_chunk_symbols.py <corpus-root> <rel/path.rs>", file=sys.stderr)
        return 2
    root, rel = argv[1], argv[2]

    from ace_lite.chunking.builder import build_candidate_chunks
    from ace_lite.indexer import build_index  # type: ignore[attr-defined]

    index = safe_call(build_index, root_dir=root, root=root)
    files_map = index.get("files", index) if isinstance(index, dict) else index
    if isinstance(files_map, list):
        files_map = {str(row.get("path")): row for row in files_map}

    entry = files_map.get(rel) if isinstance(files_map, dict) else None
    if not isinstance(entry, dict):
        print(f"{rel}: not in index")
        return 1

    symbols = entry.get("symbols") or []
    print(f"{rel}: {len(symbols)} symbols")
    for sym in symbols:
        print(
            f"  {sym.get('kind'):16} {str(sym.get('qualified_name') or sym.get('name'))}"
            f"  lines {sym.get('lineno')}-{sym.get('end_lineno')}"
        )

    chunks, metrics = safe_call(
        build_candidate_chunks,
        root=root,
        files_map=files_map,
        candidates=[{"path": rel, "score": 20.0}],
        terms=[],
        top_k_files=8,
        top_k_chunks=40,
        per_file_limit=40,
        token_budget=100000,
        disclosure_mode="refs",
        snippet_max_lines=18,
        snippet_max_chars=1200,
        policy={},
        tokenizer_model="gpt-4o",
        diversity_enabled=False,
        diversity_path_penalty=0.0,
        diversity_symbol_family_penalty=0.0,
        diversity_kind_penalty=0.0,
        diversity_locality_penalty=0.0,
        diversity_locality_window=24,
    )
    print(f"\nchunks emitted: {len(chunks)}")
    for chunk in chunks:
        print(
            f"  {chunk.get('kind'):16} {chunk.get('qualified_name')}"
            f"  lines {chunk.get('lineno')}-{chunk.get('end_lineno')}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
