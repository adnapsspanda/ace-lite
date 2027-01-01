# Contributing to ACE-Lite Engine

Thanks for your interest in contributing.

## Development setup

1. Create and activate a virtual environment.
2. Install development dependencies:

```bash
pip install -e .[dev]
```

## Local validation

Run these commands before opening a pull request:

```bash
pytest -q
```

Optional smoke checks:

```powershell
./scripts/run_smoke.ps1
python scripts/run_release_freeze_regression.py --matrix-config benchmark/matrix/repos.yaml --output-dir artifacts/release-freeze/local
```

## Pull request guidelines

- Keep changes focused and reversible.
- Include tests for behavior changes.
- Update relevant docs when changing CLI, config, or schema behavior.
- Add benchmark evidence when tuning ranking, thresholds, or retrieval quality.

## Code style

- Follow existing Python style in `src/ace_lite/`.
- Use type hints on public functions.
- Prefer deterministic logic in pipeline stages.

### Line endings

- Text files use LF (`.gitattributes`: `* text=auto eol=lf`); binaries are
  declared with `binary`.
- The three hash-pinned files (`src/ace_lite/plan_quick.py`,
  `src/ace_lite/parsers/treesitter_engine.py`, `pyproject.toml`) are CRLF and
  marked `-text`. Do not renormalize them; see
  `artifacts/p1_recall_plan/freeze_4e80ac2/FREEZE.md` (行尾冻结与豁免).
- Run `python scripts/check_line_endings.py --root .` before opening a PR. It
  is also part of the `quality` CI job and `scripts/run_quality_gate.py`.

### Blame and the renormalize commit

The repository-wide line-ending renormalize rewrote 89 files without changing
any content. To keep `git blame` useful, configure Git to ignore that commit:

```bash
git config blame.ignoreRevsFile .git-blame-ignore-revs
```

`.git-blame-ignore-revs` lists the renormalize commit SHA (one per line, with
a comment header); `git blame` will then attribute unchanged lines to the
pre-renormalize commits.

## Commit messages

Use imperative style with optional scope, for example:

- `orchestrator: improve candidate ranking signal fusion`
- `cli: deduplicate shared plan options`

## Reporting issues

- Security issues: follow `SECURITY.md`.
- Bugs/features: open an issue with reproduction steps and expected behavior.
