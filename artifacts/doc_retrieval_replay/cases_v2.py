"""Case set v2: multi-document, so the section column stops being one document.

v1's six docs cases all point at `docs/directory-conventions.md`, which makes the
section metric a single-document measurement -- a promotion decision cannot rest
on it. v2 adds documentation questions across five further documents, plus the
paraphrase pairs WS-B needs to detect overfitting.

Every heading anchor and line range below was read from the corpus with
`list_doc_sections.py`; nothing is guessed.

Frozen once written: v2 is judged once for direction and then extended only by
adding a new supplement, never by editing these entries.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from gate import CaseTruth, SectionSpec  # noqa: E402

ARCH = "docs/dsh-rust-architecture-v2.md"
REUSE = "docs/dsh-reuse-policy.md"
CAP = "docs/capability-matrix.md"
WEB = "docs/c01-web-contract.md"

V2_CASES: tuple[CaseTruth, ...] = (
    # --- docs/dsh-rust-architecture-v2.md -------------------------------
    CaseTruth(
        case_id="v2-session-actor-owner",
        files=(ARCH,),
        sections=(
            SectionSpec(
                path=ARCH,
                heading_anchor="ADR-002",
                line_start=47,
                line_end=57,
            ),
        ),
        requirements={"owner": ("唯一所有者",)},
    ),
    CaseTruth(
        case_id="v2-dependency-direction",
        files=(ARCH,),
        sections=(
            SectionSpec(
                path=ARCH, heading_anchor="3.1 依赖方向", line_start=111, line_end=131
            ),
        ),
        requirements={"direction": ("依赖",)},
    ),
    CaseTruth(
        case_id="v2-event-envelope",
        files=(ARCH,),
        sections=(
            SectionSpec(
                path=ARCH, heading_anchor="6.1 事件封套", line_start=219, line_end=244
            ),
        ),
        requirements={"envelope": ("封套",)},
    ),
    CaseTruth(
        case_id="v2-tool-execution-flow",
        files=(ARCH,),
        sections=(
            SectionSpec(
                path=ARCH, heading_anchor="8.2 标准执行流程", line_start=389, line_end=426
            ),
        ),
        requirements={"flow": ("执行",)},
    ),
    # --- docs/dsh-reuse-policy.md ---------------------------------------
    CaseTruth(
        case_id="v2-reuse-grade-b",
        files=(REUSE,),
        sections=(
            SectionSpec(
                path=REUSE, heading_anchor="2.2 B 档", line_start=338, line_end=357
            ),
        ),
        requirements={"grade": ("B 档",)},
    ),
    CaseTruth(
        case_id="v2-reuse-forbidden",
        files=(REUSE,),
        sections=(
            SectionSpec(
                path=REUSE, heading_anchor="2.3 C 档", line_start=358, line_end=381
            ),
        ),
        requirements={"grade": ("C 档",)},
    ),
    CaseTruth(
        case_id="v2-reuse-crate-count",
        files=(REUSE,),
        sections=(
            SectionSpec(
                path=REUSE, heading_anchor="1.3 crate 数量对账", line_start=61, line_end=76
            ),
        ),
        requirements={"count": ("crate",)},
    ),
    # --- docs/capability-matrix.md --------------------------------------
    CaseTruth(
        case_id="v2-capability-session-storage",
        files=(CAP,),
        sections=(
            SectionSpec(
                path=CAP, heading_anchor="二、Session", line_start=39, line_end=57
            ),
        ),
        requirements={"session": ("Session",)},
    ),
    CaseTruth(
        case_id="v2-capability-mcp-trap",
        files=(CAP,),
        sections=(
            SectionSpec(
                path=CAP, heading_anchor="必须记录的陷阱", line_start=132, line_end=148
            ),
        ),
        requirements={"mock": ("mock",)},
    ),
    # --- docs/c01-web-contract.md ---------------------------------------
    CaseTruth(
        case_id="v2-web-auth",
        files=(WEB,),
        sections=(
            SectionSpec(
                path=WEB, heading_anchor="2. 认证方式", line_start=41, line_end=62
            ),
        ),
        requirements={"auth": ("认证",)},
    ),
    CaseTruth(
        case_id="v2-web-transport",
        files=(WEB,),
        sections=(
            SectionSpec(
                path=WEB, heading_anchor="4. 传输边界", line_start=80, line_end=102
            ),
        ),
        requirements={"transport": ("传输",)},
    ),
)

# Paraphrase pairs: the same concept asked two ways. WS-B must improve both, or
# it has learned the wording rather than the concept. The second phrasing of each
# pair is deliberately further from the heading text.
PARAPHRASE_QUERIES: dict[str, tuple[str, str]] = {
    "v2-session-actor-owner": (
        "who owns session state and events",
        "which component is the single owner of session state and the event log",
    ),
    "v2-dependency-direction": (
        "which way may crates depend on each other",
        "what is the allowed dependency direction between layers",
    ),
    "v2-event-envelope": (
        "what fields does an event envelope carry",
        "how is a persisted event wrapped before it is written",
    ),
    "v2-tool-execution-flow": (
        "what are the steps of a tool execution",
        "how does a tool call get validated, approved and executed",
    ),
    "v2-reuse-grade-b": (
        "what counts as grade B reuse",
        "when may code be reused as a read-only semantic sample",
    ),
    "v2-reuse-forbidden": (
        "which code is forbidden to reuse",
        "what must never be copied from the original project",
    ),
    "v2-reuse-crate-count": (
        "how many crates are there really",
        "why do the reported crate counts disagree",
    ),
    "v2-capability-session-storage": (
        "which session and storage capabilities are supported",
        "what does the product support for sessions and persistence",
    ),
    "v2-capability-mcp-trap": (
        "what is the mcp testing trap",
        "why do mcp tests depend on a prebuilt mock",
    ),
    "v2-web-auth": (
        "how is the web api authenticated",
        "what authentication method does the web boundary use",
    ),
    "v2-web-transport": (
        "where is the transport boundary",
        "what delimits the transport layer in the web contract",
    ),
}


def main(argv: list[str]) -> int:
    """Verify every v2 anchor against a corpus, so frozen truth stays honest."""
    if len(argv) != 2:
        print("usage: cases_v2.py <corpus-root>", file=sys.stderr)
        return 2
    root = Path(argv[1])

    problems = 0
    for case in V2_CASES:
        for spec in case.sections:
            path = root / spec.path
            if not path.is_file():
                print(f"  MISSING FILE {spec.path}")
                problems += 1
                continue
            lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
            head = lines[spec.line_start - 1] if spec.line_start <= len(lines) else ""
            ok = spec.heading_anchor in head
            status = "ok  " if ok else "FAIL"
            if not ok:
                problems += 1
            print(
                f"  {status} {case.case_id:34} {spec.line_start:4}-{spec.line_end:4} "
                f":: {head[:56]}"
            )
        if case.case_id not in PARAPHRASE_QUERIES:
            print(f"  WARN {case.case_id}: no paraphrase pair")
            problems += 1

    print(f"\n{len(V2_CASES)} cases, {problems} problem(s)")
    return 0 if problems == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
