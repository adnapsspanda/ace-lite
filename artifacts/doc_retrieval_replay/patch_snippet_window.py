"""Byte-exact patch: query-aware snippet window selection.

``_extract_snippet`` always took the *leading* ``max_lines`` lines of the chunk.
For a prose section that spills past the line budget, that truncation is
arbitrary with respect to what the question asked: on the tracked case the
budget of 18 lines cut section 1.1 at line 43, one line before the decision
table row that carries ``dsh-core``.

The fix keeps every existing rule -- same line budget, same character cap, same
class/import prefix handling, same tests -- and only changes *which* window of
the section is taken: the one that covers the most query terms. When no terms
are supplied, or the section already fits, behaviour is byte-for-byte the old
one.

Newlines in ``builder.py`` are mixed, so this script matches the exact bytes of
each region instead of assuming one style.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
TARGET = "src/ace_lite/chunking/builder.py"

HELPER = '''def _select_snippet_window(
    *,
    body: list[str],
    budget: int,
    terms: list[str],
) -> int:
    """Return the offset of the window that covers the most query terms.

    Ties break on the earliest offset, so the result is deterministic and a
    section whose budget already fits keeps its natural start.
    """
    if budget <= 0 or len(body) <= budget:
        return 0

    lowered_terms = {
        str(term).strip().lower()
        for term in terms
        if len(str(term).strip()) >= 3
    }
    if not lowered_terms:
        return 0

    best_offset = 0
    best_hits = -1
    for offset in range(0, len(body) - budget + 1):
        window = "\\n".join(body[offset : offset + budget]).lower()
        hits = sum(1 for term in lowered_terms if term in window)
        if hits > best_hits:
            best_hits = hits
            best_offset = offset
    return best_offset


'''

SIGNATURE_OLD = """    symbol: dict[str, Any] | None = None,
    all_symbols: list[Any] | None = None,
    file_entry: dict[str, Any] | None = None,
) -> str:
    if not lines:
        return ""
"""

SIGNATURE_NEW = """    symbol: dict[str, Any] | None = None,
    all_symbols: list[Any] | None = None,
    file_entry: dict[str, Any] | None = None,
    terms: list[str] | None = None,
) -> str:
    if not lines:
        return ""
"""

WINDOW_OLD = """    body_line_budget = max(1, limit_lines - len(prefix_lines))
    end_line = min(end_line, start_line + body_line_budget - 1)

    start_index = start_line - 1
"""

WINDOW_NEW = """    body_line_budget = max(1, limit_lines - len(prefix_lines))
    # Keep the section's true end; the budget may shrink the window, but the
    # window is allowed to sit anywhere inside the section.
    section_last_line = end_line
    end_line = min(end_line, start_line + body_line_budget - 1)

    start_index = start_line - 1
    # A section that overflows the line budget used to be cut at its head, which
    # is arbitrary with respect to the question. Choose the window that covers
    # the most query terms instead; when the section fits, nothing changes.
    # ``section_last_line`` must be the section's real end, captured before the
    # budget truncation above -- otherwise the window can only slide inside the
    # already-truncated range and the tail is unreachable.
    section_body = lines[start_index : min(len(lines), section_last_line)]
    window_offset = _select_snippet_window(
        body=section_body,
        budget=body_line_budget,
        terms=list(terms or []),
    )
    if window_offset:
        start_index += window_offset
        end_line = start_index + body_line_budget
"""


def replace_exact(data: str, old: str, new: str, label: str) -> str:
    if data.count(old) != 1:
        raise SystemExit(f"{label}: expected 1 match, found {data.count(old)}")
    return data.replace(old, new, 1)


def main() -> int:
    raw = subprocess.run(
        ["git", "cat-file", "-p", f"HEAD:{TARGET}"],
        capture_output=True,
        check=True,
        cwd=ROOT,
    ).stdout
    text = raw.decode("utf-8")

    def normalise(block: str) -> str:
        return block.replace("\r\n", "\n")

    def find_mixed(*variants: str) -> str:
        """Return whichever newline flavour of `variants` is present, once."""
        for variant in variants:
            variant = normalise(variant)
            for candidate in (variant, variant.replace("\n", "\r\n")):
                if text.count(candidate) == 1:
                    return candidate
        raise SystemExit(
            "anchor not found uniquely: "
            + repr(normalise(variants[0])[:90])
        )

    # Insert the helper immediately before _extract_snippet, matching the
    # newline style that precedes it.
    head = "def _extract_snippet("
    index = text.find(head)
    if index < 0:
        raise SystemExit("_extract_snippet not found")
    prefix = text[max(0, index - 4) : index]
    nl = "\r\n" if prefix.endswith("\r\n") else "\n"
    helper = HELPER.replace("\n", nl)
    text = text[:index] + helper + text[index:]

    for old, new, label in (
        (SIGNATURE_OLD, SIGNATURE_NEW, "signature"),
        (WINDOW_OLD, WINDOW_NEW, "window"),
    ):
        old_n = normalise(old)
        new_n = normalise(new)
        for old_c, new_c in (
            (old_n, new_n),
            (old_n.replace("\n", "\r\n"), new_n.replace("\n", "\r\n")),
        ):
            if text.count(old_c) == 1:
                text = text.replace(old_c, new_c, 1)
                break
        else:
            raise SystemExit(f"{label}: no unique match")

    call_old = normalise(
        """                    symbol=symbol,
                    all_symbols=symbols,
                    file_entry=file_entry,
                )
                if snippet:"""
    )
    call_new = normalise(
        """                    symbol=symbol,
                    all_symbols=symbols,
                    file_entry=file_entry,
                    terms=terms,
                )
                if snippet:"""
    )
    for old_c, new_c in (
        (call_old, call_new),
        (call_old.replace("\n", "\r\n"), call_new.replace("\n", "\r\n")),
    ):
        if text.count(old_c) == 1:
            text = text.replace(old_c, new_c, 1)
            break
    else:
        raise SystemExit("call site: no unique match")

    # The builder has two snippet paths: the scoring loop and the post-selection
    # hydration pass. Both must pass query terms through, and both also need the
    # terms parameter plumbed into their own signatures.
    hydrate_sig_old = normalise(
        """    snippet_lines_limit: int,
    snippet_chars_limit: int,
    reference_hits_cache_key: str,
    ensure_file_lines_fn: Any,
) -> dict[str, Any]:"""
    )
    hydrate_sig_new = normalise(
        """    snippet_lines_limit: int,
    snippet_chars_limit: int,
    reference_hits_cache_key: str,
    ensure_file_lines_fn: Any,
    terms: list[str] | None = None,
) -> dict[str, Any]:"""
    )
    for old_c, new_c in (
        (hydrate_sig_old, hydrate_sig_new),
        (
            hydrate_sig_old.replace("\n", "\r\n"),
            hydrate_sig_new.replace("\n", "\r\n"),
        ),
    ):
        if text.count(old_c) == 1:
            text = text.replace(old_c, new_c, 1)
            break
    else:
        raise SystemExit("hydrate signature: no unique match")

    hydrate_call_old = normalise(
        """            symbol={"qualified_name": qualified_name} if qualified_name else None,
            all_symbols=symbols,
            file_entry=file_entry,
        )
        if snippet:"""
    )
    hydrate_call_new = normalise(
        """            symbol={"qualified_name": qualified_name} if qualified_name else None,
            all_symbols=symbols,
            file_entry=file_entry,
            terms=terms,
        )
        if snippet:"""
    )
    for old_c, new_c in (
        (hydrate_call_old, hydrate_call_new),
        (
            hydrate_call_old.replace("\n", "\r\n"),
            hydrate_call_new.replace("\n", "\r\n"),
        ),
    ):
        if text.count(old_c) == 1:
            text = text.replace(old_c, new_c, 1)
            break
    else:
        raise SystemExit("hydrate call: no unique match")

    hydrate_inv_old = normalise(
        """            reference_hits_cache_key=reference_hits_cache_key,
            ensure_file_lines_fn=_ensure_file_lines_for_path,
        )"""
    )
    hydrate_inv_new = normalise(
        """            reference_hits_cache_key=reference_hits_cache_key,
            ensure_file_lines_fn=_ensure_file_lines_for_path,
            terms=terms,
        )"""
    )
    for old_c, new_c in (
        (hydrate_inv_old, hydrate_inv_new),
        (
            hydrate_inv_old.replace("\n", "\r\n"),
            hydrate_inv_new.replace("\n", "\r\n"),
        ),
    ):
        if text.count(old_c) == 1:
            text = text.replace(old_c, new_c, 1)
            break
    else:
        raise SystemExit("hydrate invocation: no unique match")

    (ROOT / TARGET).write_bytes(text.encode("utf-8"))
    print(f"rewrote {TARGET}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
