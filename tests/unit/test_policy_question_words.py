"""`what` and `which` are documentation question words.

Three of the four docs cases that failed were phrased with a question word that
was missing from `strong_doc_markers`:

    what crates exist in the workspace                      -> general (wrong)
    which dependency directions between crates are allowed   -> general (wrong)
    why can the core crate not be named core...              -> doc_intent (ok)

"how" and "why" were on the list; "what" and "which" were not. With them added,
the frozen set goes from file 16/20 to 18/20 and answer 3/10 to 4/10, mrr
0.400476 -> 0.475476, with no case losing a hit.

The risk is obvious -- "what is the signature of X" is a code question -- so
these tests pin the guards that must still win: locator questions, bugfix
questions, and definition lookups.
"""

from __future__ import annotations

import pytest

from ace_lite.index_stage.policy import resolve_retrieval_policy


def _route(query: str) -> str:
    return str(
        resolve_retrieval_policy(
            query=query,
            retrieval_policy="auto",
            policy_version="v1",
            cochange_enabled=False,
            embedding_enabled=True,
        )["name"]
    )


@pytest.mark.parametrize(
    "query",
    (
        "what crates exist in the workspace",
        "which dependency directions between crates are allowed",
        "which directory is allowed to exist at each stage of the migration",
    ),
)
def test_what_and_which_route_to_docs(query: str) -> None:
    assert _route(query) == "doc_intent", query


def test_normative_named_file_routes_to_docs_as_configured() -> None:
    """Normative wording plus a named file is a documentation question.

    The filename trips code_intent, so this needs its own narrow branch. It is
    also routed with source="configured": keeping source="auto" would retain
    the code-biased priors that push the named document out of the window.
    """
    payload = resolve_retrieval_policy(
        query="what are the rules for lib.rs in a crate",
        retrieval_policy="auto",
        policy_version="v1",
        cochange_enabled=False,
        embedding_enabled=True,
    )
    assert payload["name"] == "doc_intent"
    assert payload["source"] == "configured"
    assert payload["docs_enabled"] is True


@pytest.mark.parametrize(
    "query",
    (
        # Locator questions still win over the question word.
        "where is the SessionManager class defined",
        "where is the retry logic implemented",
        "what is located in src/approval.rs",
    ),
)
def test_locator_questions_are_not_diverted(query: str) -> None:
    payload = resolve_retrieval_policy(
        query=query,
        retrieval_policy="auto",
        policy_version="v1",
        cochange_enabled=False,
        embedding_enabled=True,
    )
    assert payload["name"] != "doc_intent", (
        f"{query!r} went to doc_intent; locator guard did not hold"
    )


def test_bugfix_questions_are_not_diverted() -> None:
    assert _route("what causes the pytest failure in approval test") == "bugfix_test"


def test_explicit_policy_still_wins() -> None:
    payload = resolve_retrieval_policy(
        query="what crates exist in the workspace",
        retrieval_policy="general",
        policy_version="v1",
        cochange_enabled=False,
        embedding_enabled=True,
    )
    assert payload["name"] == "general"
    assert payload["source"] == "configured"
