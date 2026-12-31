"""Fail when the local mypy is not the version pinned in ``pyproject.toml``.

``make typecheck`` runs this check before ``python -m mypy``. The pin exists
because the repository's type-check result is only meaningful for one checker
release: a newer or older mypy can add or drop errors on an unchanged tree, and
a green run on an unpinned checker cannot be compared with CI.

The pinned version is read from the same place a maintainer installs it from —
``[project.optional-dependencies].dev`` — so the pin has exactly one source of
truth and cannot drift from ``pip install -e '.[dev]'``.
"""

from __future__ import annotations

import re
import sys
from importlib import metadata
from pathlib import Path

import tomllib

REPO_ROOT = Path(__file__).resolve().parents[1]
PYPROJECT_PATH = REPO_ROOT / "pyproject.toml"

_REQUIREMENT_RE = re.compile(r"""^(?P<name>[A-Za-z0-9._-]+)\s*(?P<spec>[^;]*)$""")
_LOWER_BOUND_RE = re.compile(r">=\s*([0-9][0-9A-Za-z.*+!-]*)")


class PinError(RuntimeError):
    """The dev extra has no usable mypy pin."""


def mypy_requirement(pyproject_path: Path = PYPROJECT_PATH) -> str:
    """Return the raw ``mypy<spec>`` requirement string from the dev extra."""
    data = tomllib.loads(pyproject_path.read_text(encoding="utf-8"))
    dev_requirements = data["project"]["optional-dependencies"]["dev"]
    for requirement in dev_requirements:
        match = _REQUIREMENT_RE.match(requirement.strip())
        if match is not None and match.group("name").lower() == "mypy":
            return requirement.strip()
    raise PinError(f"no mypy requirement in {pyproject_path}: [project.optional-dependencies].dev")


def pinned_mypy_version(requirement: str) -> str:
    """Return the pinned version of a requirement such as ``mypy>=2.5.0,<2.6``."""
    match = _LOWER_BOUND_RE.search(requirement)
    if match is None:
        raise PinError(f"mypy requirement has no '>=' lower bound to pin against: {requirement!r}")
    return match.group(1)


def installed_mypy_version() -> str | None:
    """Return the installed mypy version, or ``None`` when mypy is not installed."""
    try:
        return metadata.version("mypy")
    except metadata.PackageNotFoundError:
        return None


def main(argv: list[str] | None = None) -> int:
    del argv  # accepted for symmetry with the other scripts; no options yet
    requirement = mypy_requirement()
    pinned = pinned_mypy_version(requirement)
    installed = installed_mypy_version()

    if installed == pinned:
        return 0

    print(
        "typecheck: refusing to run - local mypy does not match the pinned version", file=sys.stderr
    )
    print(
        f"  pinned  mypy {pinned}   (pyproject.toml [project.optional-dependencies].dev:"
        f" {requirement})",
        file=sys.stderr,
    )
    print(
        f"  local   mypy {installed if installed is not None else '<not installed>'}",
        file=sys.stderr,
    )
    print("  fix     python -m pip install -e '.[dev]'", file=sys.stderr)
    return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
