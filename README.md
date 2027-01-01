# ACE-Lite Engine

<p align="center">
  <img src="docs/assets/ace_lite_engine_poster_missing_middle.png" alt="ACE-Lite Engine Poster (The Missing Middle)" width="100%">
</p>

Local-first, MCP-native Active Context Engine for AI coding.

ACE-Lite ships both a CLI (`ace-lite`) and an MCP server entrypoint (`ace-lite-mcp`) so the same retrieval and planning stack can be used from terminals, CI, and MCP-compatible agent hosts.

ACE-Lite avoids "dump the whole repository into the model" workflows. Instead, it runs a deterministic pipeline to distill structure, retrieve candidates with hybrid rankers, and produce a **source plan** (steps + constraints + selected files/chunks) you can execute and review.

If you want full-repo packing with minimal setup, consider tools like Repomix. ACE-Lite is optimized for **top-k relevant context** with **benchmarkable retrieval quality**.

## Quick start (30 seconds)

Requires Python 3.10+ and a source checkout.

```bash
git clone https://github.com/adnapsspanda/ace-lite.git
cd ace-lite
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e .                   # add ".[dev]" only if you will run the test suite
ace-lite --version                 # ace-lite, version 0.4.0
ace-lite demo                      # self-contained demo; no server or network needed
```

`ace-lite demo` prints one JSON object with `demo_root`, `query`, `repo`, and a
nested `plan`. The parts to look at are `plan.source_plan.steps` (the pipeline
that ran) and `plan.source_plan.candidate_chunks` (the retrieved evidence):

```text
plan.source_plan.steps
  = ["memory", "index", "repomap", "augment", "skills",
     "source_plan", "validate"]
plan.source_plan.candidate_chunks[].path
  = ["app/shutdown/middleware.py", "app/shutdown/allowlist.py",
     "app/shutdown/phase.py", "app/handlers/withdraw.py"]
```

For a smaller example with readable output, run the checked-in fixture:

```bash
bash examples/minimal/run.sh
```

It indexes a three-file toy repo and prints the ranked evidence for one query.
See [`examples/minimal/README.md`](examples/minimal/README.md).

## Where to look next

| If you want to... | Read |
| --- | --- |
| Understand the pipeline and design | [`docs/design/ARCHITECTURE_OVERVIEW.md`](docs/design/ARCHITECTURE_OVERVIEW.md) |
| Follow a longer CLI walkthrough | [`docs/guides/GETTING_STARTED.md`](docs/guides/GETTING_STARTED.md) |
| Configure an MCP client | [`docs/guides/MCP_SETUP.md`](docs/guides/MCP_SETUP.md) and the snippet below |
| Run one minimal end-to-end case | [`examples/minimal/README.md`](examples/minimal/README.md) |
| Fix an install, index, MCP, or skills-dir failure | [`docs/guides/TROUBLESHOOTING.md`](docs/guides/TROUBLESHOOTING.md) |
| Run the benchmark or count token savings | [`docs/guides/BENCHMARK.md`](docs/guides/BENCHMARK.md) and [`docs/reference/TOKEN_ACCOUNTING.md`](docs/reference/TOKEN_ACCOUNTING.md) |
| Check platform support and Windows caveats | [`docs/reference/PLATFORM_SUPPORT.md`](docs/reference/PLATFORM_SUPPORT.md) |
| Understand index, memory, and MCP data exposure | [`docs/reference/PRIVACY_AND_SECURITY.md`](docs/reference/PRIVACY_AND_SECURITY.md) |
| Work on the engine itself | [`docs/guides/LOCAL_DEVELOPMENT.md`](docs/guides/LOCAL_DEVELOPMENT.md) |
| Cut a release or maintain the repo | [`docs/maintainers/README.md`](docs/maintainers/README.md) |
| Check claims we must not make | [`docs/reference/DOC_CLAIMS_POLICY.md`](docs/reference/DOC_CLAIMS_POLICY.md) |

## Project status

- **Pre-1.0.** The package is `v0.4.0`. CLI flags and MCP tool payloads can change between minor releases; pin a version if you depend on them.
- **Local by default.** Indexing, ranking, and planning run on local files. Memory defaults to `none`, embeddings are opt-in, and no hosted vector DB is required.
- **CI.** `pull_request` workflows run on every PR, and `push`-triggered runs on `main` are live. The carrier decision in `.github/ci-carrier.yml` is `phase: steady`, so the quality gate accepts a merge only when three hard conditions hold: `main`'s tree equals the verified PR head tree, the most recently merged PR has a green `pull_request` run, and the `push` run for `main`'s tip succeeded. `bench` and `release-freeze-gates` stay skipped on ordinary PRs. One thing has not changed: do not describe `main` as "protected by GitHub CI" or as "CI-verified on every push". The exact wording rules are in [`docs/reference/DOC_CLAIMS_POLICY.md`](docs/reference/DOC_CLAIMS_POLICY.md).
- **Retrieval caveats.** `plan-quick` returns a shortlist, not a full source plan; on ambiguous queries the evidence list can contain plausible-but-irrelevant chunks; C/C++ symbol extraction is best-effort. Benchmark scores are regression signals for this project, not a public leaderboard.
- **Known limitations** are listed at the end of this file.

There is deliberately no CI badge on this README. A green workflow badge is
normally read as "the default branch is protected and every gate passed," but
here `bench` and `release-freeze-gates` are skipped on ordinary PRs (they need
`workflow_dispatch` or the `run-benchmarks` label), so a green badge would vouch
for less than its reader assumes. Badge wording rules are in
[`docs/reference/DOC_CLAIMS_POLICY.md`](docs/reference/DOC_CLAIMS_POLICY.md).

## Core capabilities

- **Deterministic pipeline**: `memory -> index -> repomap -> augment -> skills -> history_channel -> context_refine -> source_plan -> validation`
- **Hybrid retrieval defaults**: lexical, graph, worktree, and feedback signals fused with fail-open behavior; semantic/embedding rerank is opt-in
- **Multi-language indexing** (tree-sitter): Python / TypeScript+TSX / JavaScript / Go / Solidity / Rust / Java / C / C++ / C# / Ruby / PHP / Markdown / Bash / PowerShell
- **Skill lazy-loading**: route Markdown skills by query intent, load section-level content only
- **Optional dual-channel memory**: MCP primary with REST fallback, opt-in via `--memory-primary` / `--memory-secondary` (both default to `none` so plans stay local and fast)
- **RepoMap generation**: token-budgeted repository map (`json` + `md`)
- **Validation-aware planning**: source plans can carry validation tests, patch artifacts, and evidence checks
- **Workspace planning**: multi-repo routing, workspace summaries, and evidence-gated workspace plans
- **Plugin hooks**: `before/after` stage hooks via in-process and MCP runtime
- **Benchmark automation**: quality scoring, baseline comparison, and regression gates
- **Layered config**: `home -> repo -> cwd -> CLI`

## When to use ACE-Lite

- Use **ACE-Lite** when you want a **plan + curated context** (top-k files/chunks) with deterministic, regression-tested selection.
- Use **repo packers** when you want **full-repo context** quickly and accept lower precision.
- Use **DB-backed vector search** when you need **always-on semantic search at scale** and accept backend complexity.

## Positioning

ACE-Lite is designed for the middle ground between "pack the whole repo into the prompt" and "deploy a heavyweight managed context platform."

| Approach | Common shape | Tradeoff | ACE-Lite position |
| --- | --- | --- | --- |
| Repo packers | Single-file repository export or large prompt stuffing | Fast setup, but token cost and context precision can degrade on larger repos | ACE-Lite retrieves and ranks only the most relevant files/chunks, then emits a source plan |
| Managed context engines | Hosted or platform-oriented code search / semantic retrieval systems | Powerful at scale, but usually heavier to operate or adopt | ACE-Lite stays local-first and file-based, with no required external vector DB |
| Memory layers | Persistent user/project memory across sessions | Good for recall, but memory alone does not produce an execution plan | ACE-Lite includes memory, but centers the workflow on actionable code retrieval and planning |

This is also why ACE-Lite is not trying to be a full IDE or an all-in-one coding agent. Its job is narrower: give any capable model or agent a better, smaller, and more testable working set.

## Why It Stands Out

- **MCP-native**: ACE-Lite exposes its core capabilities through MCP, which makes it usable from modern MCP-compatible clients and agent runtimes.
- **Benchmarkable retrieval**: ACE-Lite treats retrieval quality as something you can measure in CI, not just judge by feel.
- **Local-first**: the default workflow does not require a hosted backend or a separate search cluster.
- **Action-oriented output**: the end product is a source plan with selected files, chunks, and constraints, not just raw retrieved text.

## Competitive Notes

The high-level competitive framing is directionally right, with a few important caveats:

- Repo packing is a real comparison point, but not every local coding tool is "full dump into prompt only." Some tools also maintain repo maps or lightweight retrieval layers.
- Managed products such as Augment Code and Sourcegraph do far more than simple vector search; they combine search, code intelligence, and platform integrations.
- Memory products such as Mem0 address a different layer of the stack. They are complementary more often than they are direct substitutes.

The stronger open-source claim for ACE-Lite is not "it beats every alternative everywhere." The stronger claim is that it offers a rare combination of MCP integration, deterministic retrieval, local-first operation, and built-in regression testing for context quality.

## Installation

The quick start above is enough for normal use:

```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -e .
```

Install with development extras only when you will run the tests or helper scripts:

```bash
pip install -e ".[dev]"
pytest
```

Requirements:

- Python 3.10+
- For source checkouts, rerun `pip install -e .` (or `ace-lite self-update`) after pulling changes so console entrypoints and package metadata stay in sync

## Common commands

See `docs/README.md` and `docs/guides/GETTING_STARTED.md` for the guided path.
For developing ACE-Lite itself from a local checkout, see `docs/guides/LOCAL_DEVELOPMENT.md`.

Top-level CLI areas currently exposed by the codebase:

- `plan`, `plan-quick`, `index`, `repomap`
- `benchmark`, `workspace`, `runtime`, `doctor`
- `memory`, `profile`, `feedback`, `skills`, `self-update`

Build index:

```bash
ace-lite index --root . --output context-map/index.json
```

30-second checks:

```bash
ace-lite doctor
```

Build RepoMap:

```bash
ace-lite repomap build --root . --ranking-profile graph --output-json context-map/repo_map.json --output-md context-map/repo_map.md
```

Run planner:

```bash
ace-lite plan-quick --query "trace how benchmark thresholds are applied" --root . --top-k 8
ace-lite plan --query "trace how benchmark thresholds are applied" --repo ace-lite-engine --root . --skills-dir skills
```

Local profile and memory workflows:

```bash
# Manage local profile facts
ace-lite profile add-fact "Prefer deterministic patches" --confidence 0.9
ace-lite profile show

# Store/search/wipe local memory notes with namespace isolation
ace-lite memory store "Fix auth fallback behavior" --namespace repo:ace-lite --tag kind=bugfix
ace-lite memory search "fix auth" --namespace repo:ace-lite --limit 5
ace-lite memory wipe --namespace repo:ace-lite
```

Service-mode runtime utilities:

```bash
# Inspect resolved runtime settings and cache / MCP health
ace-lite runtime settings show --root .
ace-lite runtime doctor --root .
ace-lite runtime doctor-mcp --root . --probe-endpoints

# Generate or apply Codex MCP registration from current repo settings
ace-lite runtime setup-codex-mcp --root . --skills-dir skills --dry-run

# Watch layered config changes and validate reloads
ace-lite runtime watch-config --root . --max-polls 10 --poll-interval-seconds 1

# Run heartbeat + cron scheduler from `.ace-lite.yml` runtime section
ace-lite runtime run-scheduler --root . --max-ticks 5 --tick-interval-seconds 60 --simulate-clock
```

Workspace planning and validation:

```bash
ace-lite workspace validate --manifest path/to/workspace.yaml
ace-lite workspace summarize --manifest path/to/workspace.yaml
ace-lite workspace plan --manifest path/to/workspace.yaml --query "where is auth token validation implemented"
ace-lite workspace benchmark --manifest path/to/workspace.yaml --cases-json benchmark/workspace/cases/baseline_cases.json
```

Run benchmark with regression gate:

```bash
ace-lite benchmark run --cases benchmark/cases/default.yaml --repo ace-lite-engine --root . --warmup-runs 1 --output artifacts/benchmark/latest --baseline artifacts/benchmark/baseline.json --benchmark-threshold-profile strict --dependency-recall-floor 0.8 --chunk-hit-tolerance 0.02 --chunk-budget-growth-factor 1.15 --validation-test-growth-factor 1.5 --fail-on-regression
ace-lite benchmark run --cases benchmark/cases/default.yaml --repo ace-lite-engine --root . --warmup-runs 1 --no-include-plans --no-include-case-details --output artifacts/benchmark/ci-fast
ace-lite benchmark report --input artifacts/benchmark/latest/results.json
ace-lite benchmark diff --a artifacts/benchmark/latest/results.json --b artifacts/benchmark/baseline.json
ace-lite benchmark tune-report --input artifacts/benchmark/latest/results.json --output artifacts/benchmark/tune-report/latest
```

MCP server entrypoint:

```bash
ace-lite-mcp --transport stdio --root . --skills-dir skills
```

Minimal stdio client configuration (use absolute paths; point `command` at the
Python interpreter from the environment where `ace-lite` is installed):

```json
{
  "mcpServers": {
    "ace-lite": {
      "command": "/absolute/path/to/.venv/bin/python",
      "args": [
        "-m", "ace_lite.mcp_server",
        "--transport", "stdio",
        "--root", "/absolute/path/to/your/repo",
        "--skills-dir", "/absolute/path/to/your/repo/skills"
      ]
    }
  }
}
```

If `ace-lite-mcp` is already on the client's `PATH`, `"command": "ace-lite-mcp"`
works too; then drop `"-m", "ace_lite.mcp_server"` and keep the remaining
arguments. See `docs/guides/MCP_SETUP.md` for host-specific examples.

PowerShell helpers:

```powershell
./scripts/run_smoke.ps1
./scripts/run_benchmark.ps1
./scripts/run_benchmark_tabi_v3.ps1
```

## Release validation

Multi-repository matrix run (3+ repos):

```bash
python scripts/run_benchmark_matrix.py --matrix-config benchmark/matrix/repos.yaml --output-dir artifacts/benchmark/matrix/latest --fail-on-thresholds
```

Skill routing validation across supported CLI hosts:

```bash
python scripts/run_skill_validation.py --repo-url https://github.com/blockscout/frontend.git --repo-ref main --repo-name blockscout-frontend --repo-dir artifacts/repos-workdir/skill-validation --skills-dir skills --output-path artifacts/skill-eval/blockscout_skill_validation_matrix.json --index-cache-path artifacts/skill-eval/blockscout-index.json --languages typescript,javascript --apps codex,opencode,claude-code --min-pass-rate 1.0 --fail-on-miss
```

Release freeze bundle:

```bash
python scripts/run_release_freeze_regression.py --matrix-config benchmark/matrix/repos.yaml --output-dir artifacts/release-freeze/latest --fail-on-thresholds
```

Type check (same command as CI, from the repository root):

```bash
make typecheck          # version guard, then `python -m mypy`
python -m mypy          # what the quality gate runs
```

Do not run mypy on an absolute path from outside the repository: mypy then never
reads `pyproject.toml`, so the settings that produce the repository result are
gone (measured: repository root 0 errors, repository subdirectory 1 error that
checked zero files, outside the repository 44 errors from missing third-party
stubs). The subdirectory run is the dangerous one - a green that checked nothing
is worse than a run that is visibly red. `docs/maintainers/TYPECHECK.md` has the
table, the configuration details and the recorded `scripts/`/`tests/` baselines.

Frozen P1 recall snapshot (commit `4e80ac2`) is not stored as a tarball; rebuild
and verify it byte-for-byte from git history:

```bash
scripts/rebuild_freeze_4e80ac2.sh --check
```

Add `--fetch` in a shallow clone: it fetches tag `freeze/p1-recall-4e80ac2` when
commit `4e80ac2` is missing from the local object store. If the commit stays
missing the check fails; only `--allow-skip-missing-commit` downgrades that to an
explicit exit-3 skip that prints one `SKIPPED: ...` line, which the quality gate
records as a skipped step rather than a pass.

See `artifacts/p1_recall_plan/freeze_4e80ac2/FREEZE.md` for the expected sha256
(`957ab32d…4073d`), the zlib content-equivalence fallback, and the tag that keeps
the commit reachable.

## Repository layout

- `src/ace_lite/` runtime engine and CLI
- `tests/` pytest test suite
- `examples/` small runnable examples (start with `examples/minimal/`)
- `skills/` Markdown skill manifests and sections
- `benchmark/` cases, matrix config, scoring contracts
- `scripts/` smoke/benchmark helper scripts
- `integrations/` MCP and host integration assets
- `plugins/` plugin examples and runtime extensions
- `docs/` architecture and operational docs

## Index filtering (`.aceignore`)

Create a `.aceignore` file at the repository root to exclude low-signal paths from indexing and retrieval.

More examples: `docs/reference/ACEIGNORE_COOKBOOK.md`.

Example for Go repos with generated code:

```gitignore
# Protobuf output
*.pb.go

# Common generated naming
*_generated.go
*_gen.go

# Go mocks
mock_*.go
*_mock.go

# Vendor
vendor/

# Fixtures
testdata/

# Common contract binding locations (abigen output)
pkg/contract/
```

## Documentation

- Start here: `docs/README.md`
- Getting started: `docs/guides/GETTING_STARTED.md`
- Command cheatsheet: `docs/guides/CHEATSHEET.md`
- Plan quick guide: `docs/guides/PLAN_QUICK.md`
- MCP setup: `docs/guides/MCP_SETUP.md`
- Runtime guide: `docs/guides/RUNTIME.md`
- Workspace guide: `docs/guides/WORKSPACE.md`
- Architecture overview: `docs/design/ARCHITECTURE_OVERVIEW.md`
- Maintainer docs: `docs/maintainers/README.md`
- Reference docs: `docs/reference/ACEIGNORE_COOKBOOK.md`
- Claims policy: `docs/reference/DOC_CLAIMS_POLICY.md`
- Upgrade guide: `docs/reference/UPGRADE_GUIDE.md`

## Known limitations

- `plan-quick` is a fast shortlist. It does not run the full validation pipeline; use `plan` when you need a source plan with validation tests and constraints.
- Retrieval is heuristic. Ambiguous queries can surface plausible-but-irrelevant chunks, and very large or mixed-language repos can miss a symbol that `rg` would find directly.
- Language symbol extraction is best-effort for some grammars (especially C/C++); ranking still falls back to path/module/content signals.
- Embeddings and memory are optional and off by default. When embeddings are enabled you must keep the embedding `model` + `dimension` consistent with your vector store/collection. When memory is disabled, nothing is remembered across sessions.
- Benchmark numbers in this repository are internal regression signals with project-specific cases; they are not a public leaderboard and do not establish cross-tool superiority.
- Design and maintainer notes live under `docs/design/` and `docs/maintainers/`; some dated files there are research logs, not stable contracts.

## Governance

- License: `LICENSE`
- Contributing guide: `CONTRIBUTING.md`
- Code of conduct: `CODE_OF_CONDUCT.md`
- Security policy: `SECURITY.md`
- Changelog: `CHANGELOG.md`

## Support

- Security reports: see `SECURITY.md`
- General issues/feature requests: open a GitHub issue with reproduction details
