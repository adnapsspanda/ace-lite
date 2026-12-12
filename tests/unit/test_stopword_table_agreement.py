"""The two stopword tables must agree, and the difference was worth 0.0067 mrr.

Two independent tables decide which query words are noise:

    index_stage.terms._STOPWORDS             filters terms for BOTH channels
    index_stage.docs_channel_ranking ...     filters docs-channel query tokens

The docs table held 47 words the other one lacked (`between`, `each`, `only`,
`before`, `than`, ...). Because `extract_terms` runs first and only consults the
smaller table, those words reached the code-channel rankers and were scored
against paths and symbols, where a function word occasionally matches something
(`all` inside `allow`, `only` inside `read-only`).

Measured: 47 of 47 case-set queries were checked, 12 leaked at least one of these
words, and closing the gap moved mrr 0.483393 -> 0.490060 with no column losing a
hit. Reverting the block returns mrr to exactly 0.483393, which rules out a cache
effect.

These tests pin three things: the tables stay in agreement, the specific leaked
queries no longer leak, and the union did not start filtering real terms.
"""

from __future__ import annotations

import pytest

from ace_lite.index_stage.docs_channel_ranking import ENGLISH_STOPWORDS
from ace_lite.index_stage.terms import _STOPWORDS, extract_terms


def test_docs_stopwords_are_a_subset_of_the_extraction_stopwords() -> None:
    """Every word the docs channel drops must also be dropped before extraction.

    Otherwise the word is scored by the code channel, which has no second
    filtering step of its own.
    """
    leaked = sorted(ENGLISH_STOPWORDS - _STOPWORDS)
    assert not leaked, (
        "these words reach the code-channel rankers because extract_terms keeps "
        f"them: {leaked}"
    )


@pytest.mark.parametrize(
    ("query", "must_not_survive"),
    (
        ("which directory is allowed to exist at each stage of the migration", "each"),
        ("why is the core crate packaged as dsh-core rather than core", "than"),
        ("which way may crates depend on each other", "other"),
        ("what is the allowed dependency direction between layers", "between"),
        ("how is a persisted event wrapped before it is written", "before"),
        ("when may code be reused as a read-only semantic sample", "only"),
        ("how many crates are there really", "many"),
    ),
)
def test_measured_leaks_are_gone(query: str, must_not_survive: str) -> None:
    """These are the queries that actually leaked, not invented examples."""
    terms = extract_terms(query=query, memory_stage={})
    assert must_not_survive not in terms, f"{must_not_survive!r} still survives: {terms}"


def test_content_words_are_still_kept() -> None:
    """The union must not start eating real query terms.

    A stopword list that grows until it filters everything would look like a
    clean win on any gate that only counts missing function words.
    """
    terms = set(
        extract_terms(
            query="which dependency directions between crates are allowed",
            memory_stage={},
        )
    )
    for expected in ("dependency", "direction", "crates", "allowed"):
        assert expected in terms, f"{expected!r} missing from {sorted(terms)}"


def test_stopword_list_did_not_swallow_code_identifiers() -> None:
    """Identifiers that merely look like words must survive extraction."""
    terms = set(extract_terms(query="how does the cli wire config profile and sessions", memory_stage={}))
    # `config`, `profile`, `sessions` are content; only function words may go.
    assert "config" in terms
    assert "profile" in terms


@pytest.mark.parametrize(
    ("query", "must_include", "must_not_include"),
    (
        # "es" stripping must only fire after s/x/z/ch/sh; ordinary plurals keep
        # their real singular. The old rule truncated crates -> crat, which
        # substring-matched unrelated paths (e.g. .scratch/).
        ("how many crates are there really", "crate", "crat"),
        ("what are the rules for lib.rs in a crate", "rule", "rul"),
        # Silent-e restore: named -> name, decoded -> decode (not nam/decod).
        ("why can the core crate not be named core", "name", "nam"),
        (
            "how are old compressed session logs decoded frame by frame",
            "decode",
            "decod",
        ),
        # Genuine es-plurals still strip both letters.
        ("how classes are laid out", "class", None),
        # ies branch: five-letter words must still map to the -y singular.
        ("flies fly", "fly", "flie"),
        # Doubled consonants undouble; root-spelling doubles stay.
        ("running runs the server", "run", "runn"),
        ("called falls back", "call", "cal"),
        # -ied restores y; -ed on silent-e roots restores e. Fragments such as
        # copi/carri/reus/queu/agre are non-words that substring-matched
        # unrelated identifiers.
        ("code copied from project", "copy", "copi"),
        ("carried over value", "carry", "carri"),
        ("applied patch", "apply", "appli"),
        ("code reused as sample", "reuse", "reus"),
        ("approval digest changed after request", "change", "chang"),
        ("argued the case", "argue", "argu"),
        ("value queued issue", "queue", "queu"),
        ("agreed and freed the lock", "agree", "agre"),
        # -ses plurals of s-final roots whose singular ends in -us strip both
        # letters; e-final roots keep the real singular (responses -> response,
        # whose old truncation to "respons" was load-bearing for a symbol hit).
        ("status statuses", "status", "statuse"),
        ("virus viruses", "virus", "viruse"),
        ("focus focuses", "focus", "focuse"),
        ("opus opuses", "opus", "opuse"),
        ("outbound responses queued", "response", "respons"),
        ("cases case", "case", "cas"),
        # Greek -sis plurals are not -ses roots.
        ("analysis analyses", "analyse", "analys"),
        ("basis bases", "base", "bas"),
        # Singular -sis/-tus nouns keep their final s.
        ("analysis status", "analysis", "analysi"),
    ),
)
def test_stem_variants_are_real_words(
    query: str, must_include: str, must_not_include: str | None
) -> None:
    terms = [str(t) for t in extract_terms(query=query, memory_stage={})]
    assert must_include in terms, f"{must_include!r} missing from {terms}"
    if must_not_include is not None:
        assert must_not_include not in terms, (
            f"truncated variant {must_not_include!r} present in {terms}"
        )


def test_stopword_table_size_is_pinned() -> None:
    """Guard the union: shrinking back to 65 is the regression this fixes.

    The exact number is not sacred, but silently reverting the 47-word block
    would restore the leak without any gate noticing a *hit* loss.
    """
    assert len(_STOPWORDS) >= 112
    for word in ("between", "each", "only", "before", "than", "other"):
        assert word in _STOPWORDS, word
