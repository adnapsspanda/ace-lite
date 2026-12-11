"""Report the emitted qualified name and kind for each protected symbol.

D3 makes (qualified_name, kind) the symbol identity, so the truth table has to
name both exactly. This prints what the chunker can actually emit, so the truth
is copied from evidence rather than guessed -- and it shows every same-tail
candidate, which is precisely the confusion the decision forbids.
"""

from __future__ import annotations

import inspect
import sys
from pathlib import Path
from typing import Any

PROTECTED: tuple[tuple[str, str], ...] = (
    ("writer-backpressure", "crates/app-server/src/writer.rs"),
    ("approval-digest-enforced", "crates/tools/src/approval.rs"),
    ("jsonl-tail-policy", "crates/session-store/src/jsonl/mod.rs"),
    ("subagent-delegation-digest", "crates/core/src/session/subagent.rs"),
    ("mcp-child-reaping", "crates/tools/src/mcp.rs"),
    ("legacy-zstd-decode", "crates/session-store/src/legacy_zstd.rs"),
    ("cli-entry-assembly", "crates/cli/src/entry.rs"),
    ("approval-registry-ttl", "crates/tools/src/approval.rs"),
)

TERMS: dict[str, list[str]] = {
    "writer-backpressure": ["outbound", "responses", "queued", "notification", "queue", "reply"],
    "approval-digest-enforced": ["approval", "response", "argument", "digest", "changed"],
    "jsonl-tail-policy": ["jsonl", "event", "store", "truncated", "last", "line"],
    "subagent-delegation-digest": ["delegation", "digest", "subagent", "summary", "workspace"],
    "mcp-child-reaping": ["mcp", "child", "process", "killed", "reaped", "shutdown"],
    "legacy-zstd-decode": ["compressed", "session", "logs", "decoded", "frame"],
    "cli-entry-assembly": ["cli", "config", "profile", "sessions", "startup"],
    "approval-registry-ttl": ["pending", "approval", "valid", "expires"],
}

WANTED: dict[str, str] = {
    "writer-backpressure": "enqueue_response",
    "approval-digest-enforced": "consume",
    "jsonl-tail-policy": "TailPolicy",
    "subagent-delegation-digest": "delegation_digest_input",
    "mcp-child-reaping": "reap_child",
    "legacy-zstd-decode": "decode_zstd_file",
    "cli-entry-assembly": "main_with",
    "approval-registry-ttl": "ApprovalRegistry",
}


def safe_call(fn: Any, **kwargs: Any) -> Any:
    params = inspect.signature(fn).parameters
    if any(p.kind is inspect.Parameter.VAR_KEYWORD for p in params.values()):
        return fn(**kwargs)
    return fn(**{k: v for k, v in kwargs.items() if k in params})


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: report_symbol_identity.py <corpus-root>", file=sys.stderr)
        return 2
    root = argv[1]

    from ace_lite.chunking.builder import build_candidate_chunks
    from ace_lite.indexer import build_index

    built = safe_call(build_index, root_dir=root, root=root)
    files_map = built.get("files", built) if isinstance(built, dict) else built

    for case_id, path in PROTECTED:
        wanted = WANTED[case_id]
        chunks, _ = safe_call(
            build_candidate_chunks,
            root=root,
            files_map=files_map,
            candidates=[{"path": path, "score": 20.0}],
            terms=TERMS[case_id],
            top_k_files=8,
            top_k_chunks=400,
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
        same_tail = [
            (str(c.get("qualified_name")), str(c.get("kind")))
            for c in chunks
            if str(c.get("qualified_name") or "").split("::")[-1].split(".")[-1] == wanted
        ]
        print(f"=== {case_id}  (want {wanted})")
        if not same_tail:
            print("    NO same-tail chunk emitted")
        for name, kind in same_tail:
            mark = "  <-- exact" if name == wanted else ""
            print(f"    kind={kind:10} qn={name}{mark}")
        print()
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
