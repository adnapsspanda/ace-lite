"""Retrieval gate scoring: separate the three things "hit" used to conflate.

The old probes answered one boolean per question, and that boolean was computed
from the target *path* alone. A result that returned the wrong section of the
right document, or the right document with no readable answer in it, still
scored a hit. This module splits the verdict into the columns the review asked
for, each with its own definition:

``file_hit``
    The expected path appears within the file window (``top_k_files``).
``section_hit``
    The expected prose section appears in the returned chunks, matched by
    heading anchor and a line-range overlap -- not by path.
``symbol_hit``
    The expected code symbol appears in the returned chunks.
``answer_visible``
    The text the caller can actually read for that section contains every
    required fact anchor.

Misses contribute zero reciprocal rank (convention, not 1/99).

Everything here is pure: callers pass already-materialised payload rows. That
keeps the gate runnable without a corpus, and lets the tests feed it the exact
negative fixtures the review specified.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Mapping, Sequence

DEFAULT_TOP_K_FILES = 8


@dataclass(frozen=True)
class SectionSpec:
    """A prose answer region identified by heading anchor and line range."""

    path: str
    heading_anchor: str
    line_start: int
    line_end: int

    def matches(self, qualified_name: str) -> bool:
        return (
            qualified_name.startswith(f"{self.path}#")
            and self.heading_anchor in qualified_name
        )


@dataclass(frozen=True)
class SymbolSpec:
    """A code answer identified by path and symbol name.

    ``qualified_name`` is the authoritative identity (decision D3): a field
    ``JsonlEventStore.TailPolicy`` and the type ``TailPolicy`` are two different
    symbols and neither may stand in for the other. ``symbol`` is kept as the
    short name for diagnostics and for the legacy path.

    ``legacy_tail=True`` keeps the old "same last segment" rule for a spec that
    has not been migrated to a qualified name yet, so this change can land
    incrementally instead of requiring every case to move at once.
    """

    path: str
    symbol: str
    qualified_name: str = ""
    kind: str = ""
    legacy_tail: bool = False

    def try_match(self, *, path: str, qualified_name: str, kind: str) -> str:
        """Return ``""`` on a match, otherwise a diagnostic reason."""
        if str(path or "") != self.path:
            return "path_mismatch"
        got_name = str(qualified_name or "")
        got_kind = str(kind or "")

        if self.qualified_name:
            if got_name != self.qualified_name:
                # Same last segment but a different fully-qualified symbol is
                # exactly the confusion D3 exists to forbid.
                if got_name.split("::")[-1].split(".")[-1] == self.symbol:
                    return f"same_tail_different_symbol:{got_name}"
                return f"name_mismatch:{got_name}"
            if self.kind and got_kind != self.kind:
                return f"kind_mismatch:{got_kind}"
            return ""

        tail = got_name.split("::")[-1].split(".")[-1]
        if tail != self.symbol:
            return f"tail_mismatch:{got_name}"
        if self.kind and got_kind != self.kind:
            return f"kind_mismatch:{got_kind}"
        # A spec with no qualified_name is a pre-D3 spec: it was written under
        # the tail rule, so it keeps that rule. Migrating it to a qualified name
        # is what makes it strict.
        return ""


@dataclass(frozen=True)
class CaseTruth:
    """What the question actually requires.

    ``requirements`` is a mapping of fact-name to a tuple of accepted anchors.
    A fact counts as delivered only when one of its anchors is present in the
    visible text. Listing several anchors per fact is how a case tolerates
    wording drift without accepting a near-miss.
    """

    case_id: str
    files: Sequence[str] = ()
    sections: Sequence[SectionSpec] = ()
    symbols: Sequence[SymbolSpec] = ()
    requirements: Mapping[str, Sequence[str]] = field(default_factory=dict)


@dataclass(frozen=True)
class CaseResult:
    case_id: str
    file_hit: bool
    file_rank: int
    section_hit: bool
    section_rank: int
    symbol_hit: bool
    symbol_rank: int
    answer_visible: bool
    missing_facts: tuple[str, ...]
    notes: tuple[str, ...]
    # Which columns this case actually declares. A pure code question has no
    # section to find and no prose fact to read, so requiring those columns
    # would fail it by construction rather than by result. The same logic
    # applies to symbols: a case with no symbol truth must not report a hit.
    requires_section: bool = True
    requires_answer: bool = True
    requires_symbol: bool = False
    symbol_diagnostics: tuple[str, ...] = ()

    @property
    def pass_(self) -> bool:
        """A case passes when every column it declares is satisfied."""
        if not self.file_hit:
            return False
        if self.requires_section and not self.section_hit:
            return False
        if self.requires_symbol and not self.symbol_hit:
            return False
        if self.requires_answer and not self.answer_visible:
            return False
        return True

    def as_dict(self) -> dict[str, Any]:
        return {
            "case_id": self.case_id,
            "file_hit": self.file_hit,
            "file_rank": self.file_rank,
            "section_hit": self.section_hit,
            "section_rank": self.section_rank,
            "symbol_hit": self.symbol_hit,
            "symbol_rank": self.symbol_rank,
            "answer_visible": self.answer_visible,
            "missing_facts": list(self.missing_facts),
            "notes": list(self.notes),
            "requires_section": self.requires_section,
            "requires_answer": self.requires_answer,
            "requires_symbol": self.requires_symbol,
            "symbol_diagnostics": list(self.symbol_diagnostics),
            "pass": self.pass_,
        }


_WHITESPACE = re.compile(r"\s+")


def _normalised(text: str) -> str:
    return _WHITESPACE.sub(" ", str(text or "")).strip().lower()


def _fact_present(text: str, anchors: Iterable[str]) -> bool:
    haystack = _normalised(text)
    if not haystack:
        return False
    return any(_normalised(anchor) in haystack for anchor in anchors if str(anchor))


def _first_rank(
    *,
    rows: Sequence[Mapping[str, Any]],
    predicate: Any,
    limit: int | None = None,
) -> int:
    """1-based position of the first matching row, or 0 when absent."""
    for index, row in enumerate(rows):
        if limit is not None and index >= limit:
            break
        if predicate(row):
            return index + 1
    return 0


def _chunk_visible_text(chunk: Mapping[str, Any]) -> str:
    """What a caller can read from this chunk without another round trip.

    Only fields present on the payload count. ``refs`` disclosure deliberately
    exposes a line range instead of prose, so it yields no text here -- the
    caller has to fetch that range. That is scored separately by
    :func:`evaluate_refs_readback`.
    """
    parts = [
        str(chunk.get(key) or "")
        for key in ("snippet", "signature", "content", "text")
    ]
    return "\n".join(part for part in parts if part.strip())


def evaluate(
    *,
    truth: CaseTruth,
    candidate_files: Sequence[Mapping[str, Any]],
    candidate_chunks: Sequence[Mapping[str, Any]],
    top_k_files: int = DEFAULT_TOP_K_FILES,
) -> CaseResult:
    """Score one question against the row-separated columns."""
    files = [str(row.get("path") or "") for row in candidate_files]

    file_rank = 0
    for index, path in enumerate(files[:top_k_files]):
        if path in truth.files:
            file_rank = index + 1
            break

    section_rank = 0
    matched_section: Mapping[str, Any] | None = None
    if truth.sections:
        for index, chunk in enumerate(candidate_chunks):
            name = str(chunk.get("qualified_name") or "")
            path = str(chunk.get("path") or "")
            for spec in truth.sections:
                if path != spec.path:
                    continue
                if not spec.matches(name):
                    continue
                # Anchor matched; require the returned range to be that region,
                # so a sibling section with a similar title cannot stand in.
                start = int(chunk.get("lineno") or 0)
                end = int(chunk.get("end_lineno") or start)
                if start <= spec.line_start and end >= spec.line_end:
                    section_rank = index + 1
                    matched_section = chunk
                    break
            if section_rank:
                break

    symbol_rank = 0
    symbol_diagnostics: list[str] = []
    if truth.symbols:
        symbol_rank = _first_rank(
            rows=candidate_chunks,
            predicate=lambda row: any(
                spec.try_match(
                    path=str(row.get("path") or ""),
                    qualified_name=str(row.get("qualified_name") or ""),
                    kind=str(row.get("kind") or ""),
                )
                == ""
                for spec in truth.symbols
            ),
        )
        if not symbol_rank:
            # Record why, so a red case can distinguish "field stood in for the
            # type" from "the symbol never appeared".
            for row in candidate_chunks:
                for spec in truth.symbols:
                    reason = spec.try_match(
                        path=str(row.get("path") or ""),
                        qualified_name=str(row.get("qualified_name") or ""),
                        kind=str(row.get("kind") or ""),
                    )
                    if reason.startswith("same_tail_different_symbol"):
                        symbol_diagnostics.append(
                            f"{spec.symbol}: {reason}"
                        )
                        break

    missing: list[str] = []
    notes: list[str] = []
    if truth.requirements:
        if matched_section is None:
            missing = sorted(truth.requirements)
            notes.append("no_matching_section_for_answer_check")
        else:
            visible = _chunk_visible_text(matched_section)
            if not visible.strip():
                missing = sorted(truth.requirements)
                notes.append(
                    f"no_visible_text_in_mode_{matched_section.get('disclosure', 'unknown')}"
                )
            else:
                missing = sorted(
                    name
                    for name, anchors in truth.requirements.items()
                    if not _fact_present(visible, anchors)
                )

    return CaseResult(
        case_id=truth.case_id,
        file_hit=bool(file_rank),
        file_rank=file_rank,
        section_hit=bool(section_rank),
        section_rank=section_rank,
        symbol_hit=bool(symbol_rank),
        symbol_rank=symbol_rank,
        answer_visible=bool(truth.requirements) and not missing,
        missing_facts=tuple(missing),
        notes=tuple(notes),
        requires_section=bool(truth.sections),
        requires_answer=bool(truth.requirements),
        requires_symbol=bool(truth.symbols),
        symbol_diagnostics=tuple(symbol_diagnostics),
    )


def evaluate_refs_readback(
    *,
    truth: CaseTruth,
    chunk: Mapping[str, Any] | None,
    file_lines: Sequence[str],
) -> CaseResult:
    """Score a ``refs`` result by following the returned range, as a caller would.

    ``refs`` mode is only useful if reading the advertised range yields the
    answer, so the gate reads exactly the range the chunk returned.
    """
    if not isinstance(chunk, Mapping):
        return CaseResult(
            case_id=truth.case_id,
            file_hit=False,
            file_rank=0,
            section_hit=False,
            section_rank=0,
            symbol_hit=False,
            symbol_rank=0,
            answer_visible=False,
            missing_facts=tuple(sorted(truth.requirements)),
            notes=("no_chunk",),
        )

    start = int(chunk.get("lineno") or 0)
    end = int(chunk.get("end_lineno") or start)
    if start <= 0 or end < start or end > len(file_lines):
        visible = ""
        notes = ("refs_range_out_of_bounds",)
    else:
        visible = "\n".join(file_lines[start - 1 : end])
        notes = ("refs_range_read",)

    missing = tuple(
        name
        for name, anchors in truth.requirements.items()
        if not _fact_present(visible, anchors)
    )
    return CaseResult(
        case_id=truth.case_id,
        file_hit=True,
        file_rank=0,
        section_hit=True,
        section_rank=0,
        symbol_hit=True,
        symbol_rank=0,
        answer_visible=bool(truth.requirements) and not missing,
        missing_facts=missing,
        notes=notes,
        requires_section=False,
        requires_answer=bool(truth.requirements),
        requires_symbol=bool(truth.symbols),
    )


def summarise(results: Sequence[CaseResult]) -> dict[str, Any]:
    """Per-column numerators with the denominators they should be read against.

    A bare "3 symbol hits" is meaningless without knowing how many cases declare
    a symbol at all -- the earlier reports compared a symbol count against the
    total case count, which understates every per-column rate. ``*_n`` is the
    number of cases that declare that column; ``*_rate`` is the numerator over
    that denominator, and is ``None`` when no case declares it.
    """
    total = len(results)
    if not total:
        return {"n_cases": 0}

    section_n = sum(1 for row in results if row.requires_section)
    symbol_n = sum(1 for row in results if row.requires_symbol)
    answer_n = sum(1 for row in results if row.requires_answer)

    section_hits = sum(
        1 for row in results if row.requires_section and row.section_hit
    )
    symbol_hits = sum(1 for row in results if row.requires_symbol and row.symbol_hit)
    answer_hits = sum(
        1 for row in results if row.requires_answer and row.answer_visible
    )

    def rate(hits: int, denominator: int) -> float | None:
        if denominator <= 0:
            return None
        return round(hits / denominator, 6)

    return {
        "n_cases": total,
        "file_hits": sum(1 for row in results if row.file_hit),
        "file_n": total,
        "file_rate": rate(sum(1 for row in results if row.file_hit), total),
        "section_hits": section_hits,
        "section_n": section_n,
        "section_rate": rate(section_hits, section_n),
        "symbol_hits": symbol_hits,
        "symbol_n": symbol_n,
        "symbol_rate": rate(symbol_hits, symbol_n),
        "answer_visible": answer_hits,
        "answer_n": answer_n,
        "answer_rate": rate(answer_hits, answer_n),
        # Misses count as zero, never 1/99.
        "mrr": round(
            sum(
                (1.0 / row.file_rank) if row.file_rank else 0.0 for row in results
            )
            / total,
            6,
        ),
        "passed": sum(1 for row in results if row.pass_),
    }


__all__ = [
    "CaseResult",
    "CaseTruth",
    "SectionSpec",
    "SymbolSpec",
    "evaluate",
    "evaluate_refs_readback",
    "summarise",
]
