"""Re-apply the section-evidence edits onto the exact HEAD bytes.

``core.autocrlf=true`` makes the worktree/CRLF round trip noisy: the HEAD blob of
several touched files already mixes CRLF and LF, so any text editor rewrite
shows a whole-file diff. This script restores each file from HEAD byte-for-byte
and then applies the intended changes at the byte level, inserting the same
newline sequence the surrounding lines use.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def head_bytes(path: str) -> bytes:
    return subprocess.run(
        ["git", "cat-file", "-p", f"HEAD:{path}"],
        capture_output=True,
        check=True,
        cwd=ROOT,
    ).stdout


def dominant_newline(data: bytes, near: int) -> bytes:
    """Pick the newline style used immediately before the insertion point."""
    window = data[max(0, near - 400) : near]
    if b"\r\n" in window:
        return b"\r\n"
    return b"\n"


def replace_once(
    data: bytes,
    *,
    old: bytes,
    new: bytes,
    label: str,
) -> bytes:
    if data.count(old) != 1:
        raise SystemExit(f"{label}: expected exactly one match, found {data.count(old)}")
    return data.replace(old, new, 1)


def apply_builder(data: bytes) -> bytes:
    # This file's HEAD blob mixes LF (module header, signatures) and CRLF (doc
    # bodies). Each edit therefore pins the newline style of the exact region it
    # touches instead of guessing from the whole file.
    lf = b"\n"

    anchor = b"from ace_lite.chunking.scoring import score_chunk_candidate"
    addition = lf.join(
        [
            b"from ace_lite.chunking.scoring import score_chunk_candidate",
            b"from ace_lite.chunking.section_evidence import (",
            b"    build_section_evidence_index,",
            b"    resolve_section_evidence_bonus,",
            b")",
        ]
    )
    data = replace_once(data, old=anchor, new=addition, label="builder import")

    data = replace_once(
        data,
        old=(
            b"    reference_hits_cache_key: str = \"\"," + lf
            + b"    chunk_scoring_config: Mapping[str, Any] | None = None," + lf
            + b") -> tuple[list[dict[str, Any]], dict[str, float]]:"
        ),
        new=(
            b"    reference_hits_cache_key: str = \"\"," + lf
            + b"    chunk_scoring_config: Mapping[str, Any] | None = None," + lf
            + b"    docs_payload: Mapping[str, Any] | None = None," + lf
            + b"    section_evidence_weight: float = 0.0," + lf
            + b") -> tuple[list[dict[str, Any]], dict[str, float]]:"
        ),
        label="builder signature",
    )

    data = replace_once(
        data,
        old=(
            b"    raw_chunk_candidates: list[dict[str, Any]] = []" + lf
            + b"    policy_chunk_weight = max(0.1, float(policy.get(\"chunk_weight\", 1.0) or 1.0))"
        ),
        new=(
            b"    raw_chunk_candidates: list[dict[str, Any]] = []" + lf
            + b"    policy_chunk_weight = max(0.1, float(policy.get(\"chunk_weight\", 1.0) or 1.0))" + lf
            + b"    section_evidence_index = build_section_evidence_index(docs_payload)" + lf
            + b"    section_evidence_boosted_count = 0"
        ),
        label="builder index init",
    )

    # This region of the file uses CRLF.
    crlf = b"\r\n"
    bonus_block = crlf.join(
        [
            b"",
            b"            # Section-precise docs evidence. Applied here, before the graph prior",
            b"            # and before the global preselect truncation, because that truncation",
            b"            # is the first point where this section is eliminated (rank 743 of",
            b"            # 2383 against a 192-slot preselect window). A bonus added after",
            b"            # the truncation can never resurrect the row.",
            b"            section_diagnostics = resolve_section_evidence_bonus(",
            b"                path=path,",
            b"                lineno=lineno,",
            b"                end_lineno=end_lineno,",
            b"                section_evidence=section_evidence_index,",
            b"                weight=section_evidence_weight,",
            b"            )",
            b"            section_bonus = float(section_diagnostics[\"section_evidence_bonus\"])",
            b"            if section_bonus > 0.0:",
            b"                score += section_bonus",
            b"                breakdown.update(section_diagnostics)",
            b"                section_evidence_boosted_count += 1",
        ]
    )
    data = replace_once(
        data,
        old=(
            b"            score *= policy_chunk_weight" + crlf
            + b"            breakdown[\"policy_chunk_weight\"] = round(policy_chunk_weight, 6)"
        ),
        new=(
            b"            score *= policy_chunk_weight" + crlf
            + b"            breakdown[\"policy_chunk_weight\"] = round(policy_chunk_weight, 6)"
            + bonus_block
        ),
        label="builder bonus",
    )

    data = replace_once(
        data,
        old=b"        dedup_ratio=float(dedup_ratio),",
        new=crlf.join(
            [
                b"        dedup_ratio=float(dedup_ratio),",
                b"        section_evidence_weight=float(section_evidence_weight),",
                b"        section_evidence_boosted_chunk_count=int(section_evidence_boosted_count),",
                b"        section_evidence_coverage_ratio=(",
                b"            float(section_evidence_boosted_count) / float(total_candidates)",
                b"            if total_candidates > 0",
                b"            else 0.0",
                b"        ),",
            ]
        ),
        label="builder metrics",
    )
    return data


def apply_types(data: bytes) -> bytes:
    nl = dominant_newline(data, data.index(b"    diversity_enabled: bool = False"))
    data = replace_once(
        data,
        old=b"    diversity_enabled: bool = False",
        new=nl.join(
            [
                b"    diversity_enabled: bool = False",
                b"    section_evidence_weight: float = 0.0",
                b"    section_evidence_boosted_chunk_count: int = 0",
                b"    section_evidence_coverage_ratio: float = 0.0",
            ]
        ),
        label="types fields",
    )
    data = replace_once(
        data,
        old=b'            "diversity_enabled": 1.0 if self.diversity_enabled else 0.0,',
        new=nl.join(
            [
                b'            "diversity_enabled": 1.0 if self.diversity_enabled else 0.0,',
                b'            "section_evidence_weight": float(self.section_evidence_weight),',
                b'            "section_evidence_boosted_chunk_count": float(',
                b"                self.section_evidence_boosted_chunk_count",
                b"            ),",
                b'            "section_evidence_coverage_ratio": self.section_evidence_coverage_ratio,',
            ]
        ),
        label="types to_dict",
    )
    return data


def apply_chunk_selection(data: bytes) -> bytes:
    # Signature region uses LF.
    nl = b"\n"
    data = replace_once(
        data,
        old=(
            b"    chunk_scoring_config: Mapping[str, Any] | None = None," + nl
            + b"    perf_counter_fn: Callable[[], float] = perf_counter,"
        ),
        new=(
            b"    chunk_scoring_config: Mapping[str, Any] | None = None," + nl
            + b"    docs_payload: dict[str, Any] | None = None," + nl
            + b"    section_evidence_weight: float = 0.0," + nl
            + b"    perf_counter_fn: Callable[[], float] = perf_counter,"
        ),
        label="selection signature",
    )
    data = replace_once(
        data,
        old=(
            b"        chunk_scoring_config=resolved_chunk_scoring_config," + nl
            + b"        reference_hits_cache_key=index_hash,"
        ),
        new=(
            b"        chunk_scoring_config=resolved_chunk_scoring_config," + nl
            + b"        reference_hits_cache_key=index_hash," + nl
            + b"        docs_payload=docs_payload," + nl
            + b"        section_evidence_weight=float(section_evidence_weight),"
        ),
        label="selection call",
    )
    return data


def apply_stage_runtime(data: bytes) -> bytes:
    nl = b"\n"
    data = replace_once(
        data,
        old=b"from ace_lite.scoring_config import SCIP_BASE_WEIGHT, resolve_chunk_scoring_config",
        new=nl.join(
            [
                b"from ace_lite.scoring_config import SCIP_BASE_WEIGHT, resolve_chunk_scoring_config",
                b"from ace_lite.index_stage.policy import resolve_section_evidence_weight",
            ]
        ),
        label="stage runtime import",
    )
    # This call block is CRLF up to the last anchor line, which is LF.
    data = replace_once(
        data,
        old=(
            b"        chunk_guard_compatibility_min_overlap=float(\r\n"
            b"            chunk_guard_cfg.compatibility_min_overlap\r\n"
            b"        ),\r\n"
            b"        mark_timing_fn=mark_timing,"
        ),
        new=(
            b"        chunk_guard_compatibility_min_overlap=float(\r\n"
            b"            chunk_guard_cfg.compatibility_min_overlap\r\n"
            b"        ),\r\n"
            b"        section_evidence_weight=resolve_section_evidence_weight(state.policy),\r\n"
            b"        mark_timing_fn=mark_timing,"
        ),
        label="stage runtime call",
    )
    return data


TARGETS = {
    "src/ace_lite/chunking/builder.py": apply_builder,
    "src/ace_lite/chunking/types.py": apply_types,
    "src/ace_lite/index_stage/chunk_selection.py": apply_chunk_selection,
    "src/ace_lite/index_stage/stage_runtime.py": apply_stage_runtime,
}


def main() -> int:
    for rel, fn in TARGETS.items():
        original = head_bytes(rel)
        updated = fn(original)
        (ROOT / rel).write_bytes(updated)
        print(f"rewrote {rel}: {len(original)} -> {len(updated)} bytes")
    return 0


if __name__ == "__main__":
    sys.exit(main())
