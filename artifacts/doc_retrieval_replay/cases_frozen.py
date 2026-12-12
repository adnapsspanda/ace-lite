"""Frozen gate cases: code symbols, docs sections, mixed, and hard negatives.

Frozen before any scoring was run, per the handoff's card B. Every truth value
below was verified to exist in the DSH ``5583019`` archive by grepping the
corpus copy; the ``symbol`` entries name a real declaration, not an inferred
one. When the corpus is refreshed, re-verify by symbol name and text anchor
rather than by line number.

Case groups:

``code``      the 9 held-out code questions, now carrying a symbol truth in
              addition to the file truth, so a regression that keeps the file
              but loses the exact symbol is visible.
``docs``      6 new documentation questions across 3+ documents. These were
              never used to tune the weight.
``mixed``     3 questions that need both a normative answer and its
              implementation.
``negative``  the two hard negatives the review named: a weak-relevance
              document with a single evidence row, and an adjacent-section
              overlap. Both are expected to score ``partial_overlap`` at most.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gate import CaseTruth, SectionSpec, SymbolSpec  # noqa: E402

DOCS = "docs/directory-conventions.md"
CRATE_NAMING_QUERY = (
    "why can the core crate not be named core and what package name is used instead"
)

CODE_CASES: tuple[CaseTruth, ...] = (
    CaseTruth(
        case_id="writer-backpressure",
        files=("crates/app-server/src/writer.rs",),
        # The question is "where are outbound *responses* queued so that a full
        # notification queue cannot block a reply". The answer is the response
        # enqueue path, not the parse-error sender: send_parse_error only emits
        # an error frame and never touches the queue-full behaviour. The chunker
        # emits both `send_response` (210-242) and `enqueue_response` (255-303);
        # the latter is the bounded-wait implementation the question describes,
        # so it is the exact symbol. Verified present in the 5583019 snapshot.
        symbols=(
            SymbolSpec(
                path="crates/app-server/src/writer.rs",
                symbol="enqueue_response",
                qualified_name="enqueue_response",
                kind="function",
            ),
        ),
    ),
    CaseTruth(
        case_id="approval-digest-enforced",
        files=("crates/tools/src/approval.rs", "crates/app-server/src/approval.rs"),
        symbols=(
            SymbolSpec(
                path="crates/tools/src/approval.rs",
                symbol="consume",
                qualified_name="consume",
                kind="function",
            ),
        ),
    ),
    CaseTruth(
        case_id="jsonl-tail-policy",
        files=("crates/session-store/src/jsonl/mod.rs",),
        # D3: the type itself, defined in verify.rs (used by jsonl/mod.rs),
        # not JsonlEventStore.TailPolicy or JsonlConfig.TailPolicy in
        # jsonl/mod.rs -- both of which are fields sharing the tail.
        symbols=(
            SymbolSpec(
                path="crates/session-store/src/verify.rs",
                symbol="TailPolicy",
                qualified_name="TailPolicy",
                kind="type",
            ),
        ),
    ),
    CaseTruth(
        case_id="subagent-delegation-digest",
        files=("crates/core/src/session/subagent.rs",),
        symbols=(
            SymbolSpec(
                path="crates/core/src/session/subagent.rs",
                symbol="delegation_digest_input",
                qualified_name="delegation_digest_input",
                kind="function",
            ),
        ),
    ),
    CaseTruth(
        case_id="mcp-child-reaping",
        files=("crates/tools/src/mcp.rs",),
        symbols=(
            SymbolSpec(
                path="crates/tools/src/mcp.rs",
                symbol="reap_child",
                qualified_name="reap_child",
                kind="function",
            ),
        ),
    ),
    CaseTruth(
        case_id="legacy-zstd-decode",
        files=("crates/session-store/src/legacy_zstd.rs",),
        symbols=(
            SymbolSpec(
                path="crates/session-store/src/legacy_zstd.rs",
                symbol="decode_zstd_file",
                qualified_name="decode_zstd_file",
                kind="function",
            ),
        ),
    ),
    CaseTruth(
        case_id="layout-stage-gate",
        files=("scripts/check-layout.ps1",),
    ),
    CaseTruth(
        case_id="cli-entry-assembly",
        files=("crates/cli/src/entry.rs", "crates/cli/src/assembly.rs"),
        # The process entry `fn main()` lives in main.rs:21, which is NOT in the
        # truth file list. entry.rs exposes `pub fn main_with` (line 45), so
        # requiring `main` under entry.rs asked for a symbol that cannot exist
        # there. Keep the truth inside the declared files: main_with.
        symbols=(
            SymbolSpec(
                path="crates/cli/src/entry.rs",
                symbol="main_with",
                qualified_name="main_with",
                kind="function",
            ),
        ),
    ),
    CaseTruth(
        case_id="approval-registry-ttl",
        files=("crates/tools/src/approval.rs",),
        symbols=(
            SymbolSpec(
                path="crates/tools/src/approval.rs",
                symbol="ApprovalRegistry",
                qualified_name="ApprovalRegistry",
                kind="type",
            ),
        ),
    ),
)

# New documentation questions. Truth = section heading anchor + range.
DOCS_CASES: tuple[CaseTruth, ...] = (
    CaseTruth(
        case_id="core-crate-naming",
        files=(DOCS,),
        sections=(
            SectionSpec(path=DOCS, heading_anchor="1.1 `core`", line_start=26, line_end=49),
        ),
        requirements={
            "shadow_reason": ("sysroot",),
            "package_name": ("dsh-core",),
        },
    ),
    CaseTruth(
        case_id="doc-session-store-naming",
        files=(DOCS,),
        sections=(
            SectionSpec(
                path=DOCS, heading_anchor="1.2 `session-store`", line_start=50, line_end=55
            ),
        ),
        requirements={"separates": ("session-store",)},
    ),
    CaseTruth(
        case_id="doc-crate-inventory",
        files=(DOCS,),
        sections=(
            SectionSpec(
                path=DOCS, heading_anchor="2.1", line_start=58, line_end=74
            ),
        ),
        requirements={"lists": ("crate",)},
    ),
    CaseTruth(
        case_id="doc-dependency-direction",
        files=(DOCS,),
        sections=(
            SectionSpec(
                path=DOCS, heading_anchor="3. 依赖方向", line_start=90, line_end=126
            ),
        ),
        requirements={"direction": ("依赖",)},
    ),
    CaseTruth(
        case_id="doc-lib-rs-rules",
        files=(DOCS,),
        sections=(
            SectionSpec(
                path=DOCS, heading_anchor="4.1 `lib.rs`", line_start=172, line_end=177
            ),
        ),
        requirements={"lib": ("lib.rs",)},
    ),
    CaseTruth(
        case_id="doc-stage-gate",
        files=(DOCS,),
        sections=(
            SectionSpec(
                path=DOCS, heading_anchor="7. 阶段门", line_start=317, line_end=354
            ),
        ),
        requirements={"stage": ("阶段",)},
    ),
)

MIXED_CASES: tuple[CaseTruth, ...] = (
    CaseTruth(
        case_id="mixed-core-naming-and-impl",
        files=(DOCS, "crates/core/Cargo.toml"),
        sections=(
            SectionSpec(path=DOCS, heading_anchor="1.1 `core`", line_start=26, line_end=49),
        ),
        requirements={"package_name": ("dsh-core",)},
    ),
    CaseTruth(
        case_id="mixed-layout-gate-and-script",
        files=(DOCS, "scripts/check-layout.ps1"),
        sections=(
            SectionSpec(
                path=DOCS, heading_anchor="7. 阶段门", line_start=317, line_end=354
            ),
        ),
        requirements={"stage": ("阶段",)},
    ),
    CaseTruth(
        case_id="mixed-approval-doc-and-code",
        files=("crates/tools/src/approval.rs",),
        sections=(),
        symbols=(
            SymbolSpec(
                path="crates/tools/src/approval.rs",
                symbol="consume",
                qualified_name="consume",
                kind="function",
            ),
        ),
    ),
)

# Deliberately hostile shapes. Neither may score a section hit.
NEGATIVE_CASES: tuple[CaseTruth, ...] = (
    CaseTruth(
        case_id="negative-weak-doc-single-evidence",
        files=("docs/development/ace-lite-usage.md",),
        sections=(
            SectionSpec(
                path="docs/development/ace-lite-usage.md",
                heading_anchor="\u0000never-matches",
                line_start=1,
                line_end=5,
            ),
        ),
        requirements={"unreachable": ("\u0000never-present",)},
    ),
    CaseTruth(
        case_id="negative-adjacent-section-overlap",
        files=(DOCS,),
        sections=(
            # The sibling section that must NOT be credited for 1.1's answer.
            SectionSpec(
                path=DOCS, heading_anchor="2.2", line_start=75, line_end=81
            ),
        ),
        requirements={"package_name": ("dsh-core",)},
    ),
)

ALL_CASES: tuple[CaseTruth, ...] = (
    *CODE_CASES,
    *DOCS_CASES,
    *MIXED_CASES,
    *NEGATIVE_CASES,
)

VERDICT_QUERIES: dict[str, str] = {
    # code
    "writer-backpressure": (
        "where are outbound responses queued so that a full notification queue "
        "cannot block a reply"
    ),
    "approval-digest-enforced": (
        "what rejects an approval response whose argument digest changed after "
        "the request was raised"
    ),
    "jsonl-tail-policy": (
        "how does the jsonl event store decide what to do with a truncated last line"
    ),
    "subagent-delegation-digest": (
        "which function builds the digest that binds a subagent delegation to its "
        "summary and workspace"
    ),
    "mcp-child-reaping": (
        "how is the mcp child process killed and reaped when the server shuts down"
    ),
    "legacy-zstd-decode": "how are old compressed session logs decoded frame by frame",
    "layout-stage-gate": (
        "which script enforces that only the allowed crates exist in each stage"
    ),
    "cli-entry-assembly": (
        "how does the cli wire config, profile and sessions together at startup"
    ),
    "approval-registry-ttl": (
        "how long does a pending approval stay valid before it expires"
    ),
    # docs
    "core-crate-naming": CRATE_NAMING_QUERY,
    "doc-session-store-naming": (
        "why is the session-store directory name different from its package name"
    ),
    "doc-crate-inventory": "what crates exist in the workspace",
    "doc-dependency-direction": (
        "which dependency directions between crates are allowed"
    ),
    "doc-lib-rs-rules": "what are the rules for lib.rs in a crate",
    "doc-stage-gate": (
        "which directory is allowed to exist at each stage of the migration"
    ),
    # mixed
    "mixed-core-naming-and-impl": (
        "why is the core crate packaged as dsh-core rather than core"
    ),
    "mixed-layout-gate-and-script": (
        "which stage enforces the allowed crate layout and how is it checked"
    ),
    "mixed-approval-doc-and-code": (
        "how does an approval digest mismatch get rejected in the code"
    ),
    # negatives
    "negative-weak-doc-single-evidence": "what is ace-lite usage",
    "negative-adjacent-section-overlap": CRATE_NAMING_QUERY,
}

GROUPS: dict[str, tuple[CaseTruth, ...]] = {
    "code": CODE_CASES,
    "docs": DOCS_CASES,
    "mixed": MIXED_CASES,
    "negative": NEGATIVE_CASES,
}

__all__ = [
    "ALL_CASES",
    "CODE_CASES",
    "DOCS_CASES",
    "GROUPS",
    "MIXED_CASES",
    "NEGATIVE_CASES",
    "VERDICT_QUERIES",
]
