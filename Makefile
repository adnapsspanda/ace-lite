.PHONY: update install test typecheck

update:
	git pull
	python -m pip install -e '.[dev]'
	python -c "from ace_lite.version import get_version_info; print(get_version_info())"

install:
	python -m venv .venv
	. .venv/bin/activate && python -m pip install -e '.[dev]'

test:
	python -m pytest -q

# Type check the tree the way CI does: from the repository root, with the mypy
# version pinned in pyproject.toml. Renaming or relocating this target is not a
# formality - running mypy on an absolute path from outside the repository
# silently swaps the configuration and reports errors that do not exist. See
# docs/maintainers/TYPECHECK.md.
typecheck:
	bash scripts/typecheck.sh
