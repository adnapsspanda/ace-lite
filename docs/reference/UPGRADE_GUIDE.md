# Upgrade Guide (ACE-Lite)

This project follows Semantic Versioning. Most releases are backwards-compatible within a minor series.

## Editable install drift (important)

If you `git pull` but do not rerun an editable install, the installed pip metadata can drift (entry points / dependencies may
remain stale). ACE-Lite now detects this and reports it via `ace_health` warnings.

To resync:

- Cross-platform: `python scripts/update.py`
- Windows (PowerShell): `./scripts/update.ps1`
- Make: `make update`
- Manual: `python -m pip install -e ".[dev]"`

`./scripts/update.ps1` now fails if the installed distribution metadata still
does not match `pyproject.toml`, so release/update maintenance no longer only
prints the drift and keeps going.

`python scripts/update.py` provides the same editable-install sync flow without
depending on PowerShell. If your repo is already up to date but local `git`
launch fails, rerun it with `--skip-git-pull`.

## Recommended install and upgrade paths

ACE-Lite is an independent version stream distributed by Git tag and source
checkout. It is no longer published to PyPI (the last PyPI release is
0.3.91), so index-based upgrades such as `pip install -U ace-lite-engine`,
`pipx upgrade ace-lite-engine`, and `uv tool upgrade ace-lite-engine` will
not see current versions.

Upgrade from a checkout instead:

- Source checkout / editable install: `git pull` (or `git checkout vX.Y.Z`),
  then `ace-lite self-update` or `python scripts/update.py`
- Direct Git install: `python -m pip install "git+https://github.com/adnapsspanda/ace-lite.git@vX.Y.Z"`
- `pipx` / `uv tool` installs, if used, must likewise install from the Git
  URL above rather than from an index.

`ace-lite self-update --check` prints the resolved plan first, including the
detected install mode and recommended command.

On Windows, `ace-lite self-update` may hand off the actual reinstall to a
background helper so the current `ace-lite.exe` process can exit before pip
replaces console scripts.

## 0.3.16

### Added

- Feature-flagged ripgrep exact-search boost/injection (`--exact-search*`).

### Notes

- Default behavior is unchanged unless `--exact-search` is enabled.
