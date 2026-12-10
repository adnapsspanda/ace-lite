"""Invariants that keep the language profile from drifting again.

Acceptance criteria that live here, and why:

1. Every language the extension map can produce is either in the default profile
   or explicitly declared opt-in. ``.sh`` was mapped to ``bash`` for a whole
   release while ``bash`` was missing from the profile, so ``supported_extensions``
   silently filtered every shell script out of the index while the mapping table
   said shell scripts were supported. A mapping without a profile entry is always
   a bug, never a preference.

2. It must be impossible to add an extension mapping for a *new* language without
   consciously deciding whether it joins the default profile. That is the same
   drift as (1) but caught before it ships.

3. The CLI must not carry its own copy of the default language list. It used to,
   in five places, with three different values.
"""

from __future__ import annotations

import re
from pathlib import Path

from ace_lite.parsers.languages import (
    DEFAULT_LANGUAGE_PROFILE,
    EXTENSION_TO_LANGUAGE,
    OPT_IN_LANGUAGES,
    detect_language,
    normalize_languages,
    supported_extensions,
)

_SRC_ROOT = Path(__file__).resolve().parents[2] / "src" / "ace_lite"


def test_extension_map_values_are_profile_or_explicitly_opt_in() -> None:
    """No extension may point at a language nobody will ever index."""

    known = set(DEFAULT_LANGUAGE_PROFILE) | set(OPT_IN_LANGUAGES)
    mapped = set(EXTENSION_TO_LANGUAGE.values())

    unknown = sorted(mapped - known)
    assert not unknown, (
        f"EXTENSION_TO_LANGUAGE maps to {unknown}, which are neither in "
        f"DEFAULT_LANGUAGE_PROFILE nor in OPT_IN_LANGUAGES. Either add them to the "
        f"profile, or declare them opt-in on purpose."
    )


def test_opt_in_languages_are_not_also_in_the_default_profile() -> None:
    """The opt-in set means 'mapped but not default'; overlapping would contradict it."""

    overlap = sorted(set(OPT_IN_LANGUAGES) & set(DEFAULT_LANGUAGE_PROFILE))
    assert not overlap, f"{overlap} are declared opt-in yet also in the default profile"


def test_default_profile_covers_every_mapped_default_extension() -> None:
    """Shell and PowerShell specifically: these were invisible for a whole release."""

    suffixes = supported_extensions(DEFAULT_LANGUAGE_PROFILE)
    for suffix in (".sh", ".bash", ".ps1", ".psm1", ".psd1"):
        assert suffix in suffixes, f"{suffix} is mapped but filtered out of the default profile"
        assert detect_language(Path(f"script{suffix}")) is not None


def test_normalize_languages_accepts_shell_and_powershell_aliases() -> None:
    assert "powershell" in normalize_languages(["ps1"])
    assert "powershell" in normalize_languages(["pwsh"])
    assert "powershell" in normalize_languages(["PS"])
    assert "bash" in normalize_languages(["sh"])
    assert "bash" in normalize_languages(["shell"])


def test_cli_language_defaults_have_a_single_source_of_truth() -> None:
    """No module under cli_app/ may hard-code a comma-joined language list."""

    literal = re.compile(r"\"(?:python|typescript|javascript|go|rust)\s*,\s*[a-z_#+]+\s*,")
    offenders: list[str] = []

    for path in _SRC_ROOT.rglob("*.py"):
        for lineno, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            stripped = line.strip()
            if stripped.startswith("#"):
                continue
            if literal.search(stripped):
                offenders.append(f"{path.relative_to(_SRC_ROOT.parent.parent)}:{lineno}: {stripped}")

    assert not offenders, (
        "Hard-coded language lists found. Import DEFAULT_LANGUAGE_PROFILE instead:\n"
        + "\n".join(offenders)
    )


def test_cli_index_option_default_matches_parser_profile() -> None:
    from ace_lite.cli_app.params_option_retrieval_groups import (
        SHARED_INDEX_OPTION_DESCRIPTORS,
    )

    descriptor = next(
        spec
        for names, spec in SHARED_INDEX_OPTION_DESCRIPTORS
        if names == ("--languages",)
    )
    assert descriptor["default"] == ",".join(DEFAULT_LANGUAGE_PROFILE)
