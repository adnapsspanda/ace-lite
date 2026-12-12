"""Isolate jsonl-tail-policy: index identity vs wide rank vs final selection."""
from __future__ import annotations

import inspect
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

from cases_frozen import VERDICT_QUERIES  # noqa: E402
from known_ceilings import prepare  # noqa: E402

TARGET = "crates/session-store/src/jsonl/mod.rs"
QUERY = VERDICT_QUERIES["jsonl-tail-policy"]


def safe_call(fn, **kwargs):
    params = inspect.signature(fn).parameters
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return fn(**kwargs)
    return fn(**{k: v for k, v in kwargs.items() if k in params})


def tail(name: str) -> str:
    return str(name or "").split("::")[-1].split(".")[-1]


def main() -> int:
    from ace_lite.chunking.builder import build_candidate_chunks
    from ace_lite.cli_app.orchestrator_factory import run_plan
    from ace_lite.indexer import build_index
    from ace_lite.index_stage.terms import extract_terms

    with tempfile.TemporaryDirectory(prefix="tailpol-") as td:
        root = prepare(Path(td))
        built = safe_call(build_index, root_dir=str(root), root=root)
        files_map = built.get("files", built) if isinstance(built, dict) else built
        entry = files_map.get(TARGET, {}) if isinstance(files_map, dict) else {}
        symbols = entry.get("symbols", []) if isinstance(entry, dict) else []
        print(f"query={QUERY!r}")
        print(f"indexed symbols in target file: {len(symbols)}")
        print("--- same-tail TailPolicy entries in index ---")
        for s in symbols:
            qn = str(s.get("qualified_name") or s.get("name") or "")
            if tail(qn) == "TailPolicy":
                print(f"  kind={s.get('kind')} lineno={s.get('lineno')}-{s.get('end_lineno')} qn={qn!r} name={s.get('name')!r}")

        terms = [str(t) for t in extract_terms(query=QUERY, memory_stage={})]
        print(f"terms={terms}")

        print("\n--- single-file wide build_candidate_chunks (top500, no cap) ---")
        rows, _ = safe_call(
            build_candidate_chunks,
            root=str(root),
            files_map=files_map,
            candidates=[{"path": TARGET, "score": 20.0}],
            terms=terms,
            top_k_files=8,
            top_k_chunks=500,
            per_file_limit=400,
            token_budget=10_000_000,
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
        print(f"n={len(rows)}")
        for i, c in enumerate(rows, 1):
            qn = str(c.get("qualified_name") or "")
            if tail(qn) == "TailPolicy":
                bd = c.get("score_breakdown") or {}
                print(f"  rank={i} kind={c.get('kind')} score={c.get('score')} qn={qn!r} bd={ {k: bd.get(k) for k in ('file_prior','path','module','symbol','signature','reference') if k in bd} }")
        print(f"  top5: {[(str(c.get('qualified_name')), c.get('score')) for c in rows[:5]]}")

        print("\n--- real pipeline (top8 files) ---")
        idx = run_plan(
            root=str(root), repo="dsh-rust", skills_dir=str(root / "skills"),
            top_k_files=8, chunk_disclosure="refs", query=QUERY,
        )["index"]
        files = [str(r.get("path") or "") for r in idx.get("candidate_files", [])]
        print(f"policy={idx.get('policy_name')} files={files}")
        chunks = idx.get("candidate_chunks") or []
        print(f"nchunks={len(chunks)}")
        for i, c in enumerate(chunks, 1):
            qn = str(c.get("qualified_name") or "")
            print(f"  {i}. path={c.get('path')} kind={c.get('kind')} score={c.get('score')} qn={qn!r}")
        print("\n--- real pipeline (wide top400 files) ---")
        wide = run_plan(
            root=str(root), repo="dsh-rust", skills_dir=str(root / "skills"),
            top_k_files=400, chunk_disclosure="refs", query=QUERY,
        )["index"]
        wfiles = [str(r.get("path") or "") for r in wide.get("candidate_files", [])]
        print(f"target file_rank={(wfiles.index(TARGET) + 1) if TARGET in wfiles else 0} nfiles={len(wfiles)}")
        wchunks = wide.get("candidate_chunks") or []
        for i, c in enumerate(wchunks, 1):
            if str(c.get("path") or "") == TARGET and tail(str(c.get("qualified_name") or "")) == "TailPolicy":
                print(f"  WIDE {i}. kind={c.get('kind')} score={c.get('score')} qn={c.get('qualified_name')!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
