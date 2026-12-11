"""M2: is the real WS-B blocker Chinese tokenization rather than translation?

The plan assumed the gap was en->zh *semantics* ("stage" vs "阶段"). Measurement
says something more basic: the section tokenizer is

    _TOKEN_RE = [a-z0-9_]+

which extracts nothing at all from Chinese text. Consequences in the loaded pool
of 1825 sections (1768 with a CJK heading):

    1033 / 1768 CJK sections have EMPTY heading_tokens   (58%)
     147 / 1768 CJK sections have EMPTY body_tokens

So a Chinese section cannot be matched by *any* query token, in any language.
`doc-stage-gate` scoring 0 is not a translation problem; the section was never
indexed.

This experiment adds CJK bigrams as extra tokens on the section side, entirely
inside the probe, and re-ranks. Nothing is merged.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))

MAX_SECTIONS = 8
CJK = re.compile(r"[\u4e00-\u9fff]+")
ASCII_TOKEN = re.compile(r"[a-z0-9_]+")

CASES: tuple[tuple[str, str, str, str], ...] = (
    (
        "doc-stage-gate",
        "docs/directory-conventions.md",
        "7. 阶段门",
        "which directory is allowed to exist at each stage of the migration",
    ),
    (
        "doc-dependency-direction",
        "docs/directory-conventions.md",
        "3. 依赖方向",
        "which dependency directions between crates are allowed",
    ),
    (
        "doc-crate-inventory",
        "docs/directory-conventions.md",
        "2.1",
        "what crates exist in the workspace",
    ),
    (
        "core-crate-naming (control)",
        "docs/directory-conventions.md",
        "1.1 `core`",
        "why can the core crate not be named core and what package name is used instead",
    ),
    (
        "v2-reuse-grade-b",
        "docs/dsh-reuse-policy.md",
        "2.2 B 档",
        "what counts as grade B reuse",
    ),
    (
        "v2-web-auth",
        "docs/c01-web-contract.md",
        "2. 认证方式",
        "how is the web api authenticated",
    ),
    (
        "v2-capability-mcp-trap",
        "docs/capability-matrix.md",
        "必须记录的陷阱",
        "why do mcp tests depend on a prebuilt mock",
    ),
)


def cjk_terms(text: str) -> list[str]:
    """CJK bigrams plus the whole run, for token-free Chinese text."""
    terms: list[str] = []
    for run in CJK.findall(str(text or "")):
        if len(run) >= 2:
            terms.extend(run[i : i + 2] for i in range(len(run) - 1))
            terms.append(run)
    return terms


def with_cjk_tokens(sections: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Return copies whose heading/body token maps also carry CJK bigrams."""
    out: list[dict[str, Any]] = []
    for section in sections:
        clone = dict(section)
        heading = str(section.get("heading") or "") + " " + str(
            section.get("heading_path") or ""
        )
        body = str(section.get("body") or "")

        heading_tokens = dict(section.get("heading_tokens") or {})
        for term in cjk_terms(heading):
            heading_tokens[term] = heading_tokens.get(term, 0) + 1
        body_tokens = dict(section.get("body_tokens") or {})
        for term in cjk_terms(body):
            body_tokens[term] = body_tokens.get(term, 0) + 1

        clone["heading_tokens"] = heading_tokens
        clone["body_tokens"] = body_tokens
        clone["heading_path_tokens"] = dict(section.get("heading_path_tokens") or {})
        clone["weighted_len"] = max(
            1, int(section.get("weighted_len", 1) or 1) + len(heading_tokens) // 4
        )
        out.append(clone)
    return out


def query_terms_expanded(query: str) -> list[str]:
    """ASCII tokens of the query plus their CJK mappings (concept map)."""
    from ace_lite.index_stage.terms import extract_terms
    from concept_map import expand_terms

    base = [str(t) for t in extract_terms(query=query, memory_stage={})]
    ascii_tokens = ASCII_TOKEN.findall(query.lower())
    _expanded, applied = expand_terms(base, extra_per_term=2)
    injected = [t for targets in applied.values() for t in targets]
    # Bigram the injected Chinese so it lines up with the section side.
    injected_bigrams: list[str] = []
    for term in injected:
        injected_bigrams.append(term)
        injected_bigrams.extend(cjk_terms(term))
    return list(dict.fromkeys([*ascii_tokens, *base, *injected_bigrams]))


def rank(
    *,
    sections: list[dict[str, Any]],
    tokens: list[str],
    path: str,
    anchor: str,
) -> tuple[int, float | None]:
    import ace_lite.index_stage.docs_channel as dc

    rows = dc._rank_sections(
        sections=sections, query_tokens=tokens, intent_weight=1.0
    )
    for idx, row in enumerate(rows):
        if str(row.get("path") or "") != path:
            continue
        heading = str(row.get("heading_path") or "") + " " + str(row.get("heading") or "")
        if anchor in heading:
            return idx + 1, float(row.get("score") or 0.0)
    return 0, None


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(
            "usage: m2_cjk_tokenization.py <corpus-root> <output.json>",
            file=sys.stderr,
        )
        return 2
    root, out_path = argv[1], Path(argv[2])

    import ace_lite.index_stage.docs_channel as dc

    sections, *_ = dc._load_sections(
        root=Path(root), max_files=160, max_section_chars=2600
    )
    sections_cjk = with_cjk_tokens(sections)

    rows = []
    for case_id, path, anchor, query in CASES:
        base_tokens = dc._build_query_tokens(
            query=query,
            terms=[str(t) for t in __import__(
                "ace_lite.index_stage.terms", fromlist=["extract_terms"]
            ).extract_terms(query=query, memory_stage={})],
        )
        expanded_tokens = query_terms_expanded(query)

        b_rank, b_score = rank(
            sections=sections, tokens=base_tokens, path=path, anchor=anchor
        )
        a_rank, a_score = rank(
            sections=sections_cjk, tokens=expanded_tokens, path=path, anchor=anchor
        )
        rows.append(
            {
                "case_id": case_id,
                "anchor": anchor,
                "rank_before": b_rank,
                "rank_after": a_rank,
                "score_before": b_score,
                "score_after": a_score,
                "in_window_before": 0 < b_rank <= MAX_SECTIONS,
                "in_window_after": 0 < a_rank <= MAX_SECTIONS,
                "expanded_token_count": len(expanded_tokens),
            }
        )

    report = {"rows": rows}
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )

    print(f"{'case':32} {'before':>10} {'after':>10}  window  tokens")
    for row in rows:
        b = row["rank_before"] or "absent"
        a = row["rank_after"] or "absent"
        print(
            f"{row['case_id']:32} {str(b):>10} {str(a):>10}  "
            f"{'Y' if row['in_window_after'] else 'N':>6}  {row['expanded_token_count']}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
