# Local Development Guide (ACE-Lite Engine)

This guide is for working on ACE-Lite itself and using a local checkout for
day-to-day development. It complements `GETTING_STARTED.md`, which focuses on
using ACE-Lite against a target repository.

```text
+------------------+     +---------------------+     +--------------------+
| Checkout + venv  | --> | CLI / MCP smoke     | --> | Focused tests      |
| editable install |     | doctor / demo       |     | unit -> integration|
+------------------+     +---------------------+     +--------------------+
        |                                                   |
        |                                                   v
        |                                          +---------------+
        +------------------------------------------| Quality gate  |
                                                   +---------------+
```

## 1. Prerequisites

- Python **3.10 or newer**. ACE-Lite 0.4.0 is developed and tested with
  Python 3.11/3.12; the local `.venv` on this machine is Python 3.12.
- `git` (indexing and version-sync checks use it).
- Optional:
  - `ripgrep` (`rg`) only when exact-search features are enabled.
  - Ollama or sentence-transformers only when non-hash embedding providers
    are selected. The default local path needs neither.
  - Codex CLI only when using `ace-lite runtime setup-codex-mcp --apply`.
- On Windows, this repository is normally developed from `D:\Dev\ace-lite\repo`
  using the project virtual environment at `.venv\Scripts\python.exe`.
  Use the venv interpreter explicitly; the system `python`/`pip` may belong
  to a different installation.

Check the interpreter before installing anything:

```bash
.venv/Scripts/python.exe --version
.venv/Scripts/python.exe -c "import ace_lite; print(ace_lite.__file__)"
```

From PowerShell, replace `.venv/Scripts/python.exe` with
`.\.venv\Scripts\python.exe`.

## 2. Clone and install (editable)

ACE-Lite is now distributed by Git tag/source checkout rather than PyPI.
For development, always use an editable install from this checkout:

```bash
git clone https://github.com/adnapsspanda/ace-lite.git
cd ace-lite
python -m venv .venv
.venv/Scripts/python.exe -m pip install --upgrade pip setuptools wheel
.venv/Scripts/python.exe -m pip install -e ".[dev]"
```

On Windows PowerShell:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip setuptools wheel
python -m pip install -e ".[dev]"
```

The `[dev]` extra installs pytest, pytest-cov, ruff, mypy, bandit,
pip-audit, and PyYAML type stubs. The `local-ai` extra is optional and is
only needed for sentence-transformers embeddings:

```bash
.venv/Scripts/python.exe -m pip install -e ".[dev,local-ai]"
```

The build backend requires `setuptools>=84.1.0`; install it before the first
editable install on older environments.

Verify the installation and version sync:

```bash
.venv/Scripts/ace-lite.exe --version
.venv/Scripts/python.exe -c "from ace_lite.version import get_version_info; print(get_version_info())"
```

Expected state for a clean checkout:

```text
version:           0.4.0
installed_version: 0.4.0
drifted:           False
sync_state:        clean
install_mode:      editable
```

If `drifted` is true or `sync_state` is not `clean`, resync before doing
anything else:

```bash
.venv/Scripts/python.exe scripts/update.py --root .
```

`scripts/update.py` pulls the branch and reinstalls the editable package;
add `--skip-git-pull` when the tree is already current.

## 3. First-run smoke checks

Run these in order after installation:

```bash
.venv/Scripts/ace-lite.exe --version
.venv/Scripts/ace-lite.exe --help
.venv/Scripts/ace-lite.exe doctor --root . --fast
.venv/Scripts/ace-lite.exe demo
```

`ace-lite demo` creates a tiny repository under `artifacts/demo/repo` and
runs a plan query without any memory server.

Optional MCP self-test without starting a long-lived server:

```bash
.venv/Scripts/ace-lite-mcp.exe --self-test --root . --skills-dir skills
```

## 4. Repository layout

```text
src/ace_lite/
  cli_app/           CLI commands and factory wiring
  pipeline/          Stage pipeline (types.py owns STATE_* state keys)
  index_stage/       Index runtime, retrieval policy, rerank stages
  chunking/          Chunk building and scoring
  benchmark/         Benchmark runners, summaries, and reports
  mcp_server/        MCP server entrypoint and tool registration
  memory*.py         Memory providers, clients, and long-term store
  parsers/           tree-sitter based source parsers
  repomap/           Repository map generation
  source_plan/       Source-plan construction and reports
  validation/        Validation planning and patch artifacts
  skills.py          Skill manifest discovery, lint, and section loading
  runtime_settings.py  Layered plan/runtime/MCP settings resolution
  version.py         Version info and update-status helpers

tests/
  unit/              Fast, focused tests (run these first while editing)
  integration/       CLI/orchestrator behavior across modules
  e2e/               Script-level and end-to-end workflows
  fixtures/          Shared fixtures

scripts/             Quality gate, freeze, benchmark matrix, smoke helpers
benchmark/           Benchmark configs, cases, and quality baselines
docs/
  guides/            User and operator guides (this file lives here)
  design/            Architecture notes
  reference/         Stable references (ignore rules, upgrade guide)
  maintainers/       Release, benchmark, and quality runbooks
skills/              Markdown skills with YAML frontmatter
artifacts/           Generated local output (gitignored)
context-map/         Generated index/cache/state for a target repo (gitignored)
```

Key invariants to preserve when editing:

- Cross-stage `StageContext.state` keys are `STATE_*` constants in
  `src/ace_lite/pipeline/types.py`. Do not introduce new raw string keys for
  cross-stage payloads.
- `indexer.classify_tier()` is the single tier-classification helper; do not
  copy it into resilience or indexing callers.
- Skill manifests are built by `build_skill_manifest()` and cached
  process-locally by tree fingerprint. Callers receive deep copies.

## 5. Daily development loop

### 5.1 Before editing

```bash
git status --short --branch
.venv/Scripts/python.exe -c "from ace_lite.version import get_version_info; print(get_version_info()['sync_state'])"
```

If the tree is dirty, finish or stash the previous change first. Do not mix
unrelated refactors into one working tree.

### 5.2 While editing: focused tests first

Run the narrowest relevant test file, then widen:

```bash
.venv/Scripts/python.exe -m pytest tests/unit/test_skills.py -q
.venv/Scripts/python.exe -m pytest tests/integration/test_cli_runtime.py -q
.venv/Scripts/python.exe -m pytest tests/e2e/test_quality_gate_script.py -q
```

Useful filters:

```bash
.venv/Scripts/python.exe -m pytest tests/unit/test_skills.py -k lint -q
.venv/Scripts/python.exe -m pytest tests/unit/test_runtime_settings.py -q
.venv/Scripts/python.exe -m pytest -q -x
```

`-x` stops at the first failure, which is useful during TDD but hides the
full failure count; drop it for final verification.

### 5.3 Commit-time validation

`scripts/run_precommit_validation.py` selects checks from changed files:

- changes under `src/ace_lite/`, `tests/integration/`, `tests/e2e/`,
  `scripts/`, `pyproject.toml`, or `.github/workflows/ci.yml` require the
  full pytest suite;
- unit-test-only changes run those unit test files;
- `skills/` changes run the skills lint tests;
- `docs/` changes run the docs CLI snippet validator.

Run it against staged changes before committing:

```bash
.venv/Scripts/python.exe scripts/run_precommit_validation.py --root . --staged
```
The validation commands reuse the interpreter that launched the script, so launch it with the project venv interpreter as shown above.


When `pyproject.toml` changed, it also refuses to proceed if installed
metadata has drifted from the working tree. Resync with
`scripts/update.py` first.

### 5.4 Lint and type checks

```bash
.venv/Scripts/python.exe -m ruff check src/ace_lite scripts tests
.venv/Scripts/python.exe -m mypy
```

Ruff is configured in `pyproject.toml` (line length 100; `E4`, `E7`, `E9`,
`F`, `I`, `UP`, `B`, `SIM`, `RUF`). Mypy checks `src/ace_lite` with stricter
settings for the orchestrator/runtime-settings hotspots listed under
`[[tool.mypy.overrides]]`.

Bandit is part of the quality gate rather than the inner loop; run it when
touching subprocess, network, SQL, or filesystem code:

```bash
.venv/Scripts/python.exe -m bandit -q -c pyproject.toml -r src/ace_lite
```

Suppressions must sit on the line bandit flags, using targeted `# nosec`
comments with the specific rule id (for example `# nosec B608`).

### 5.5 Documentation changes

Any `ace-lite ...` command shown in a fenced code block under `docs/` is
validated against the real Click CLI by `scripts/validate_docs_cli_snippets.py`.
After editing docs, run:

```bash
.venv/Scripts/python.exe scripts/validate_docs_cli_snippets.py
```

Only use flags that exist on the referenced command. `--help` and
`--version` are always allowed.

## 6. Using ACE-Lite against a target repository

### 6.1 Build/update the index

```bash
.venv/Scripts/ace-lite.exe index --root . --output context-map/index.json
```

Indexing reuses `context-map/index.json` and refreshes incrementally on git
repositories by default. Add `--languages python,go,rust` when a repository
uses a narrower set, or omit it to use the full default profile.

### 6.2 Fast plan (quick)

```bash
.venv/Scripts/ace-lite.exe plan-quick --query "trace how shutdown middleware is implemented" --root . --top-k 8
```

`plan-quick` is index-only: no memory or skill stages. Use it when you need
a shortlist quickly, then open the candidate files yourself.

### 6.3 Full plan

```bash
.venv/Scripts/ace-lite.exe plan --query "trace how shutdown middleware is implemented" --repo myrepo --root . --skills-dir skills
```

Notes:

- `--memory-primary` and `--memory-secondary` default to `none`, so a full
  plan is fully local out of the box. Enable `mcp`/`rest` memory only when
  an OpenMemory endpoint is actually running; otherwise the plan wastes
  connect timeouts and degrades to the quick fallback.
- On timeout, `plan` automatically returns a `plan_quick`-style shortlist.
- Save reusable evidence with `--output-json` and readable reports with
  `--context-report-path`.

### 6.4 RepoMap

```bash
.venv/Scripts/ace-lite.exe repomap build --root . --ranking-profile graph --output-json context-map/repo_map.json --output-md context-map/repo_map.md
```

Use RepoMap when dependency-neighbor context matters before editing
structural ranking logic.

### 6.5 Diagnostics

```bash
.venv/Scripts/ace-lite.exe doctor --root .
.venv/Scripts/ace-lite.exe doctor --root . --fast --output-format=table
.venv/Scripts/ace-lite.exe runtime settings show --root .
.venv/Scripts/ace-lite.exe runtime doctor-mcp --root . --skills-dir skills --no-probe-endpoints
```

`doctor` is the grouped health view (git launch, install drift, version
sync, MCP self-test, endpoint probes). `--fast` skips the heavy MCP probe.
`runtime settings show` prints the effective plan/runtime/MCP settings plus
per-field provenance (`default`, `env`, `explicit_override`, config labels).

## 7. Configuration

Configuration is layered. Later sources override earlier ones:

```text
hardcoded defaults
  -> user home        ~/.ace-lite.yml
  -> repository       <root>/.ace-lite.yml
  -> working dir      <cwd>/.ace-lite.yml
  -> CLI flags / environment / explicit overrides
```

Minimal repository configuration:

```yaml
plan:
  retrieval:
    top_k_files: 9
runtime:
  scheduler:
    enabled: true
```

Strict validation rejects unknown keys; a malformed `.ace-lite.yml` fails
fast with `Invalid .ace-lite.yml configuration: ...`. Inspect the resolved
result (including which layer supplied each value) with:

```bash
.venv/Scripts/ace-lite.exe runtime settings show --root .
```

Environment variables use the `ACE_LITE_` prefix. The most useful ones for
local development are `ACE_LITE_DEFAULT_ROOT`, `ACE_LITE_DEFAULT_REPO`,
`ACE_LITE_DEFAULT_SKILLS_DIR`, `ACE_LITE_DEFAULT_LANGUAGES`,
`ACE_LITE_PLAN_TIMEOUT_SECONDS`, `ACE_LITE_MEMORY_PRIMARY`,
`ACE_LITE_MEMORY_TIMEOUT`, `ACE_LITE_EMBEDDING_ENABLED`, and
`ACE_LITE_CONFIG_PACK`. `ace-lite runtime settings show` reports the source
of each MCP field (`explicit_override`, `env`, `snapshot_env`, `default`).

## 8. Skills

Skills are Markdown files with YAML frontmatter under `skills/` (or another
`--skills-dir`). A new skill must provide at least:

```markdown
---
name: my-skill
description: What this skill helps with.
intents: [implement]
modules: [my-module]
error_keywords: [timeout]
default_sections: [Workflow]
token_estimate: 500
priority: 1
topics: [my-topic]
---

# Workflow

Steps the agent should follow.
```

`lint_skill_manifest()` checks duplicate names/paths and missing
`token_estimate`, `default_sections`, or error-keyword metadata. The lint is
enforced by `tests/unit/test_skills.py` and the `skills_lint` step of the
quality gate. Render the local catalog with:

```bash
.venv/Scripts/ace-lite.exe skills catalog --root . --skills-dir skills
```

## 9. Memory (local-first)

Local notes need no server:

```bash
.venv/Scripts/ace-lite.exe memory store "Fix auth fallback behavior" --namespace repo:ace-lite --tag kind=bugfix
.venv/Scripts/ace-lite.exe memory search "fix auth" --namespace repo:ace-lite --limit 5
.venv/Scripts/ace-lite.exe memory wipe --namespace repo:ace-lite
```

Remote memory (OpenMemory via MCP or REST) is opt-in. See
`docs/guides/MEMORY.md` and `docs/guides/MCP_SETUP.md` before enabling it;
do not point `--memory-primary` at an endpoint that is not running.

## 10. Feedback loop (optional)

When a plan shortlist misses the file you actually edited, record the
selection so future ranking can learn from it:

```bash
.venv/Scripts/ace-lite.exe feedback record src/example.py --query "example query" --repo myrepo --root .
.venv/Scripts/ace-lite.exe feedback stats --repo myrepo
```

Feedback boosts are capped and explainable; tuning is regression-gated by
benchmark replay. See `docs/guides/FEEDBACK_LOOP.md`.

## 11. Benchmarks and freeze regression

Single benchmark run:

```bash
.venv/Scripts/ace-lite.exe benchmark run --cases benchmark/cases/default.yaml --repo ace-lite-engine --root . --output artifacts/benchmark/latest
```

Review `summary.json`/`report.md` in the output directory before claiming a
retrieval change is an improvement.

Chinese retrieval benchmark (40 cases, 8 classes, frozen baseline):

```bash
.venv/Scripts/python.exe scripts/run_chinese_benchmark.py --output artifacts/benchmark/chinese_v1/summary.json
```

The runner exits non-zero when a per-class metric drops below
`benchmark/chinese_v1/baseline.json`; `zh_english_only` and `no_answer` are
report-only. Re-run it for any change touching routing, terms, scoring, or
indexing so Chinese capability stays measured.

Full release evidence (benchmark matrix + feature slices + concept lanes +
freeze gates) is heavy; reserve it for release candidates:

```bash
.venv/Scripts/python.exe scripts/run_release_freeze_regression.py --matrix-config benchmark/matrix/repos.yaml --output-dir artifacts/release-freeze/latest --cli-bin .venv/Scripts/ace-lite.exe --validation-rich-summary artifacts/benchmark/validation_rich/latest/summary.json --fail-on-thresholds
```

The freeze runner continues executing independent lanes after a step fails
and still reports `passed=False`; a red freeze is evidence to investigate,
not a signal to skip remaining lanes.

## 12. Quality gate

The unified local gate mirrors CI:

```bash
.venv/Scripts/python.exe scripts/run_quality_gate.py --root . --output-dir artifacts/quality/latest --pip-audit-baseline benchmark/quality/pip_audit_baseline.json --fail-on-new-vulns --friction-log artifacts/friction/events.jsonl
```

It runs, in order: ruff, skills lint, mypy, bandit, and
`pytest --cov=ace_lite` (coverage floor 83%), then pip-audit against
`benchmark/quality/pip_audit_baseline.json`, plus report-only hotspot
ruff/mypy checks. Results land in `artifacts/quality/latest/summary.json`,
`report.md`, and per-command logs under `logs/`.

Important local notes:

- Wall-clock micro-benchmark assertions are skipped under coverage tracing
  via `sys.gettrace()` guards; run those tests without `--cov` to exercise
  the ratio assertions.
- Failing gate steps append friction events to the `--friction-log` path.
  Relative gate paths resolve under `--root`, so tests using a temporary
  root write artifacts and friction events there instead of polluting the
  checkout's `artifacts/` tree.
- If pip-audit reports a genuinely new finding, upgrade the dependency or
  review and refresh the baseline in the same change; do not silence it by
  editing findings away without evidence.

## 13. MCP server (local development)

Start the server over stdio (the usual agent-host transport):

```bash
.venv/Scripts/ace-lite-mcp.exe --root . --skills-dir skills
```

Equivalent module form:

```bash
.venv/Scripts/python.exe -m ace_lite.mcp_server --root . --skills-dir skills
```

Register it with Codex (dry-run first, then apply):

```bash
.venv/Scripts/ace-lite.exe runtime setup-codex-mcp --root . --skills-dir skills --dry-run
.venv/Scripts/ace-lite.exe runtime setup-codex-mcp --root . --skills-dir skills --apply
```

Validate wiring with `ace-lite runtime doctor-mcp` or the `--self-test`
flag above. Full registration templates live in `docs/guides/MCP_SETUP.md`.

## 14. Updating a checkout

```bash
.venv/Scripts/ace-lite.exe self-update --check --root .
.venv/Scripts/python.exe scripts/update.py --root .
```

Or `make update` on Unix-like shells. After `git pull`, rerunning the
editable install is mandatory: stale entry points/dependencies otherwise
drift silently until `doctor` reports `install_drift`. ACE-Lite is no
longer published to PyPI, so update from the checkout (`git pull` + editable
reinstall) or install a tagged revision directly from Git.

## 15. Troubleshooting quick reference

| Symptom | First check |
|---|---|
| `ace-lite` command not found | Activate `.venv`, or call `.venv/Scripts/ace-lite.exe` directly; rerun the editable install. |
| Version mismatch / `install_drift` | Run `scripts/update.py --root .`, then re-run `get_version_info()`. |
| Plan returns quick fallback immediately | Memory endpoint unreachable: keep `--memory-primary none` locally, or start the memory service. |
| Empty index / no candidates | Rebuild with `ace-lite index`, check `--root` and `--languages`, and confirm files are not excluded by `.aceignore`/`.gitignore`. |
| Docs snippet validation fails | Run `scripts/validate_docs_cli_snippets.py`; only documented flags that exist on the real CLI pass. |
| Quality gate fails only under coverage | Timing-sensitive micro-benchmarks skip under tracing by design; verify them uncovered. |
| `mypy_hotspots` duplicate-module error locally | Known local-environment artifact; confirm with a clean-cache run and rely on the CI `quality` job result. |
| Slow full test suite | Expected: the full suite takes several minutes. Use file-scoped runs during editing and the full suite before committing. |

See also `docs/guides/TROUBLESHOOTING.md` and `docs/guides/DIAGNOSTICS.md`.

## 16. Generated files: what is safe to delete

These paths are gitignored local state and can be removed safely; they are
regenerated on demand:

- `.venv/`, `.mypy_cache/`, `.ruff_cache/`, `.pytest_cache/`, `__pycache__/`
- `context-map/` (index, caches, traces, saved MCP env snapshots)
- `artifacts/` (benchmark, quality, freeze, friction, demo output)
- `~/.ace-lite/` user state (runtime-settings snapshots, profile, stats DB)
  — delete only when you intend to reset local preferences/feedback.

Do not hand-edit files under `context-map/` or `artifacts/` expecting them
to persist as source of truth; regenerate them with the commands above.
