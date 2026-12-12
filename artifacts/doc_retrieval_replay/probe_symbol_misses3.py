"""Read-only check: three symbol-miss cases with token overlap (round 35).

Cases (frozen truth):
  legacy-zstd-decode   how are old compressed session logs decoded frame by frame
                       -> crates/session-store/src/legacy_zstd.rs :: decode_zstd_file (function)
  approval-registry-ttl how long does a pending approval stay valid before it expires
                       -> crates/tools/src/approval.rs :: ApprovalRegistry (type)
  writer-backpressure  where are outbound responses queued so that a full notification queue cannot block a reply
                       -> crates/app-server/src/writer.rs :: enqueue_response (function)

For each, on an independent cold corpus (git archive 5583019) via the REAL
pipeline (`run_plan`):
  * target symbol in the wide pool (top_k=400): rank / score
  * target symbol in the final top-8 chunks (refs + snippet): present?
  * first-loss layer: not selected into pool / suppressed by same-file symbols
    / token overlap ineffective

Diagnosis only. No production code is changed; no quota/weight probes.

Run:
    .\\.venv\\Scripts\\python.exe -X utf8 artifacts\\doc_retrieval_replay\\probe_symbol_misses3.py
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "src"))

from known_ceilings import prepare  # noqa: E402

CASES = (
    ("legacy-zstd-decode",
     "how are old compressed session logs decoded frame by frame",
     "crates/session-store/src/legacy_zstd.rs", "decode_zstd_file", "function"),
    ("approval-registry-ttl",
     "how long does a pending approval stay valid before it expires",
     "crates/tools/src/approval.rs", "ApprovalRegistry", "type"),
    ("writer-backpressure",
     "where are outbound responses queued so that a full notification queue cannot block a reply",
     "crates/app-server/src/writer.rs", "enqueue_response", "function"),
)


def _sym_hits(rows, path: str, symbol: str):
    hits = []
    for i, ch in enumerate(rows, 1):
        if str(ch.get("path") or "") != path:
            continue
        syms = ch.get("symbols") or ch.get("matched_symbols") or []
        names = []
        for s in syms:
            if isinstance(s, dict):
                names.append(str(s.get("name") or s.get("symbol") or s.get("qualified_name") or ""))
            else:
                names.append(str(s))
        if any(symbol in n or n == symbol for n in names):
            hits.append((i, names))
    return hits


def _all_sym_names(rows, path: str):
    out = []
    for ch in rows:
        if str(ch.get("path") or "") != path:
            continue
        for s in (ch.get("symbols") or []):
            out.append(s.get("name") if isinstance(s, dict) else str(s))
    return out


def run_case(root: Path, label: str, query: str, path: str, symbol: str, kind: str) -> None:
    from ace_lite.cli_app.orchestrator_factory import run_plan  # noqa: PLC0415

    print("=" * 78)
    print(f"CASE {label}  file={path} symbol={symbol} ({kind})")
    print(f"query: {query}")

    wide = run_plan(root=str(root), repo="dsh-rust", skills_dir=str(root / "skills"),
                    top_k_files=400, chunk_disclosure="refs", query=query)["index"]
    wrows = wide.get("candidate_files") or []
    wpaths = [str(r.get("path") or "") for r in wrows]
    wrank = (wpaths.index(path) + 1) if path in wpaths else None
    wrow = next((r for r in wrows if str(r.get("path") or "") == path), None)
    # wide pool chunk-level: candidate_files rows carry symbols? fall back to chunks if present
    wchunks = wide.get("chunks") or wide.get("candidate_chunks") or []
    whits = _sym_hits(wchunks, path, symbol) if wchunks else []
    print(f"[wide400] file_rank={wrank} file_score={wrow.get('score') if wrow else None} "
          f"breakdown={wrow.get('score_breakdown') if wrow else None} n={len(wpaths)}")
    print(f"[wide400] symbol_in_chunks={bool(whits)} hits={whits[:3]} chunk_rows={len(wchunks)}")
    if wrow:
        print(f"[wide400] file symbols(sample)={_all_sym_names(wrows, path)[:12]}")

    for mode in ("refs", "snippet"):
        idx = run_plan(root=str(root), repo="dsh-rust", skills_dir=str(root / "skills"),
                       top_k_files=8, chunk_disclosure=mode, query=query)["index"]
        rows = idx.get("candidate_files") or []
        paths = [str(r.get("path") or "") for r in rows]
        chunks = idx.get("chunks") or idx.get("candidate_chunks") or []
        hits = _sym_hits(chunks, path, symbol)
        print(f"[top8/{mode}] file_rank={(paths.index(path)+1) if path in paths else None} "
              f"symbol_present={bool(hits)} hits={hits[:2]} chunk_rows={len(chunks)}")
        if chunks:
            same = [c for c in chunks if str(c.get("path") or "") == path]
            print(f"           same-file chunks={len(same)} symbols={_all_sym_names(same, path)[:14]}")


def main() -> int:
    with tempfile.TemporaryDirectory(prefix="sym3-") as tmp:
        root = prepare(Path(tmp))
        for args in CASES:
            run_case(root, *args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
