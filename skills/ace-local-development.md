---
name: ace-local-development
description: Local checkout development loop for ACE-Lite itself covering editable install, version sync, focused tests, precommit validation, lint/type/security gates, coverage, and friction-log hygiene.
intents: [implement, troubleshoot, review]
modules: [ace-lite, pytest, ruff, mypy, bandit, pip-audit, run_quality_gate, run_precommit_validation, validate_docs_cli_snippets, coverage, friction, .ace-lite.yml, version]
error_keywords: [ModuleNotFoundError, install drift, version drift, coverage failure, lint failure, type checking failed, security scan failed]
default_sections: [Workflow, Environment Contract, Validation Ladder, Quality Gate Contract, Scenario Templates, Output Contract]
topics: [local development, editable install, venv, pytest, coverage, ruff, mypy, bandit, pip-audit, quality gate, precommit validation, run_precommit_validation, docs validation, friction log, hotspot, sys.executable, test_performance_benchmark, 本地开发, 可编辑安装, 质量门禁, 覆盖率, 提交前校验]
priority: 4
token_estimate: 620
---

# Workflow

Use this skill when the task is developing ACE-Lite itself in a local checkout, or when a local validation failure may be environment drift rather than a source defect.

1. Confirm the project venv interpreter and version sync before editing or debugging: use `.venv/Scripts/python.exe` on Windows and require `sync_state == clean`.
2. Run the narrowest relevant test file first, then widen to integration/e2e only after the focused path is green.
3. For commit candidates, run the staged precommit validation so changed-file routing selects the same checks CI will run.
4. Run ruff and mypy for source edits; run bandit when touching subprocess, network, SQL, or filesystem code. Suppressions must sit on the flagged line with a specific rule id.
5. Run the unified quality gate before claiming a refactor or dependency change is safe; read per-command logs under `artifacts/quality/latest/logs/` instead of guessing.
6. If a docs change adds an `ace-lite` snippet, run the docs CLI snippet validator; only flags that exist on the real Click CLI pass.
7. Attribute failures before editing: separate source defects, stale editable metadata, tracing-distorted timing assertions, and local-only tool artifacts.
8. After retrieval-sensitive changes, refresh `context-map/index.json` before trusting later plan or routing evidence.

# Environment Contract

- Python 3.10 or newer; develop with the project `.venv`, not a system `python` or `pip` from another installation.
- Editable install: `.venv/Scripts/python.exe -m pip install -e ".[dev]"`. The `local-ai` extra is optional and only for sentence-transformers providers.
- Resync after pulls or `pyproject.toml` changes with `python scripts/update.py --root .` (add `--skip-git-pull` when the tree is current).
- Relative quality-gate paths resolve under `--root`; tests with a temporary root must not write friction events into the checkout `artifacts/` tree.

# Validation Ladder

```bash
.venv/Scripts/python.exe -m pytest tests/unit/test_skills.py -k lint -q
.venv/Scripts/python.exe scripts/run_precommit_validation.py --root . --staged
.venv/Scripts/python.exe -m ruff check src/ace_lite scripts tests
.venv/Scripts/python.exe -m mypy
.venv/Scripts/python.exe scripts/validate_docs_cli_snippets.py
```

Full gate (mirrors CI):

```bash
.venv/Scripts/python.exe scripts/run_quality_gate.py --root . --output-dir artifacts/quality/latest --pip-audit-baseline benchmark/quality/pip_audit_baseline.json --fail-on-new-vulns --friction-log artifacts/friction/events.jsonl
```

# Quality Gate Contract

- Order: ruff, skills lint, mypy, bandit, `pytest --cov=ace_lite` (83% floor), pip-audit vs `benchmark/quality/pip_audit_baseline.json`, then report-only hotspot checks.
- Wall-clock micro-benchmark assertions skip under coverage tracing via `sys.gettrace()` guards; verify those ratios without `--cov` instead of weakening the assertion.
- `mypy_hotspots` duplicate-module errors can be a local cache/environment artifact; confirm with a clean-cache run and the CI `quality` job before changing source.
- A genuinely new pip-audit finding requires a dependency upgrade or a reviewed baseline refresh in the same change; never edit findings away without evidence.
- Friction events are append-only evidence: classify synthetic test events separately from real gate failures and keep the default log path under the active `--root`.

# Scenario Templates

## Focused red test

- Reproduce with one file or one `-k` selector, capture the exact assertion, then widen only after the fix is green.
- Exit rule: no full-suite run until the focused path passes.

## Install drift before debugging

- Required evidence: `get_version_info()`, `ace-lite doctor --root . --fast`, and the launching interpreter path.
- Exit rule: resync the editable install before interpreting plan, routing, or benchmark output.

## Coverage-only timing failure

- Required evidence: the same test passing without `--cov` and skipping or passing with the `sys.gettrace()` guard under coverage.
- Exit rule: fix tracing sensitivity in the test harness; do not relax production timing budgets to chase a traced ratio.

## Docs snippet failure

- Required evidence: validator output naming the unknown command or flag.
- Exit rule: align the snippet with `--help` output for the real command, then rerun the validator.

# Output Contract

- Interpreter and version-sync state.
- Exact focused-test, precommit, lint/type, and gate commands run, with pass/fail per step.
- Failure attribution: source defect, environment drift, tracing artifact, or new security finding.
- Artifact paths for gate summary/logs and any baseline change rationale.

