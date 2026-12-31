#!/usr/bin/env bash
# Repository type-check entry point (also: `make typecheck`).
#
# Two rules are load-bearing:
#
#   1. It always runs at the repository root. mypy only reads
#      [tool.mypy] from the pyproject.toml it finds by walking up from its
#      working directory (or the config given with --config-file). Passing an
#      absolute path to mypy from *outside* the repository means it finds no
#      pyproject.toml, falls back to the default configuration, and reports
#      errors that do not exist in the CI configuration. See
#      docs/maintainers/TYPECHECK.md for the measured numbers.
#   2. It refuses to run when the local mypy is not the pinned 2.5.0, so a green
#      local result means the same checker release CI used.
#
# Extra arguments are forwarded to mypy, e.g.
#   bash scripts/typecheck.sh --version
#   bash scripts/typecheck.sh src/ace_lite/config_models.py   # still root config
set -euo pipefail

cd "$(dirname "${BASH_SOURCE[0]}")/.."

PYTHON="${PYTHON:-python}"

"${PYTHON}" scripts/check_mypy_version.py

exec "${PYTHON}" -m mypy "$@"
