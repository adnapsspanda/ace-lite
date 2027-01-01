# Changelog

All notable changes to this project will be documented in this file.

The format is based on Keep a Changelog, and this project follows Semantic Versioning.

## [Unreleased]

### Added

- **CI trigger health is now a two-layer gate, because the declared triggers
  were dead.** `.github/workflows/ci.yml` declares `push` (main, release/**),
  `pull_request` and `workflow_dispatch`, yet all 28 recorded runs were
  `workflow_dispatch` — `push`, `pull_request` and `schedule` total zero. The
  new `scripts/check_ci_trigger_health.py` checks the declaration (static layer:
  `push` with `branches: main`, `pull_request`, `workflow_dispatch`; exit 1
  naming the missing item) and the mechanism (liveness layer: `gh api
  repos/<owner>/<repo>/actions/runs?event=push&branch=main`, counting only
  `event=push` on `main` created in the last 7 days; exit 3 when zero). Liveness
  prints its own fixed conclusion line — `CI liveness: OK — 最近 7 天 N 次 push
  run`, `CI liveness: DEAD — 最近 7 天 0 次 push run，远端未验证`, or `CI
  liveness: UNKNOWN — 无法访问 GitHub API` when `gh` is missing/unauthenticated
  — and `--json` exposes `static.layer`, `static.ok`, `liveness.layer`,
  `liveness.ok`, `liveness.push_runs_7d` and `verdict`. `run_quality_gate.py`
  runs it as the always-on `ci_trigger_health` step (no opt-out), records DEAD
  as a failure and UNKNOWN as `"status": "unverified"` counted in a separate
  `not_verified_checks` bucket plus a "Not Verified Checks" section of
  `report.md`; the CI `quality` job runs it as its own step.

- **CI liveness now proves the commit, not just the count, and can say
  UNVERIFIABLE.** `scripts/check_ci_trigger_health.py` gained a SHA judgement:
  the newest `event=push&branch=main` run must carry the same `head_sha` as the
  current `origin/main` (`git ls-remote`, then `gh api .../commits/main`). A
  match is `CI liveness: OK — 最近 7 天 N 次 push run`; an older commit is the
  new `CI liveness: STALE — 最近 push run 为 <sha7>，origin/main 为 <sha7>，main
  最新提交未被 CI 验证` (exit 3, same signal as DEAD); an unreadable
  `origin/main` is UNKNOWN (exit 3). The liveness query layer is now a provider
  interface — `GhProvider` (default) and `--provider none`, which answers
  `CI liveness: UNVERIFIABLE — <原因>` with its own exit code 4 — so a local-only
  gate is representable instead of being force-fit into GitHub or silently
  dropped. `--json` carries `liveness.provider`, `liveness.carrier`,
  `liveness.base_sha` and `liveness.run_sha`; the gate counts UNVERIFIABLE in the
  same `not_verified_checks` bucket as UNKNOWN and fails STALE like DEAD.
- **Mirror-vs-source workflow consistency is now checkable, not just advised.**
  New `scripts/check_workflow_consistency.py --source <path> --mirror <path |
  owner/repo>` compares every `.github/workflows/` file by SHA256 and the file
  list itself (missing/extra/different, printed per file with both shas), prints
  the declared source of truth and its commit first, exits 1 on mismatch, and
  exits 3 with `SKIPPED:` when no mirror is configured (never a silent pass).
  `run_quality_gate.py` runs it as the `workflow_consistency` step right after
  `ci_trigger_health`, recording SKIPPED in `skipped_checks`; the mirror comes
  from `--mirror-repo` or `ACE_LITE_MIRROR_REPO`. The CI `quality` job runs the
  same script when the repository variable `ACE_LITE_MIRROR_REPO` is set.
- **`docs/maintainers/WHY_THIS_REPO_IS_NOT_CI_VERIFIED.md`** records the
  evidence (28 dispatch-only runs, the `release/ci-probe` empty-commit probe with
  0 runs in 7 minutes, the same workflow firing in 9 seconds in a non-fork
  repo), the fork-association conclusion, the DEAD/STALE/UNKNOWN/UNVERIFIABLE
  wording with exit codes, and the rule that the source repo stays the only
  truth source while a mirror must be byte-identical.

### Documentation

- Rebuilt the README first screen around a 30-second source install, expected
  `ace-lite demo` output, a repository navigation table, and an honest project
  status section. Memory is now documented as opt-in (`none` by default), and
  the installation path no longer requires development extras.
- Added `examples/minimal/`: a four-file fixture plus `run.sh` that indexes it,
  runs `plan-quick`, and prints the ranked evidence with the explanation for
  each candidate. The example is exercised locally and documented with its
  expected output.
- Added `docs/reference/DOC_CLAIMS_POLICY.md`, which fixes the CI, benchmark, and
  stability wording the project must use. It forbids "`main` is protected by
  GitHub CI" and records the accurate statement: `pull_request` and `push` runs
  are live, the `phase: steady` gate checks main tree, merged-PR PR run, and
  main-tip push run, and `bench` / `release-freeze-gates` stay skipped on
  ordinary PRs.
- Corrected documentation drift: the default `plan` language profile is the full
  16-language list (not a five-language "fast" profile), dual-channel memory is
  no longer described as enabled by default, and semantic/embedding rerank is
  marked opt-in.
- Added a first-mile troubleshooting guide covering install failures, empty
  indexes, MCP connection failures, and `--skills-dir` resolution. Each section
  records the diagnostic command and the output it produces. The guide also
  documents an observed CLI inconsistency: `skills catalog` resolves a relative
  `--skills-dir` under `--root`, while `plan` resolves it under the process
  working directory; absolute paths avoid the difference.
- Added a measured token-accounting note (selected chunks vs whole selected
  files vs all Python under `src/ace_lite`), with the counting script and
  tokenizer stated. It is presented as one local measurement, not a benchmark.
- Replaced the empty benchmark guide with a methodology page: reproducible
  commands, the "internal regression signal, not a leaderboard" rule, and only
  figures already recorded in `docs/releases/v0.4.0.md` with dates.
- Added platform-support and privacy/security references. The platform matrix
  marks only WSL2 as verified and leaves native Linux, macOS, and Windows as
  unverified; the privacy page describes what the index, docs cache, and notes
  store.
- Made the generic MCP registration example use absolute interpreter, `--root`,
  and `--skills-dir` paths, and recorded the verified stdio handshake.
- Extended the claims policy with a badge rule: no CI badge (skipped jobs make a
  green badge read as stronger than it is), and only version or license badges
  if a badge is added. Corrected the compatibility
  matrix so Markdown, Bash, and PowerShell are listed in the default language
  profile.

### Changed

- **A missing pinned commit now fails the freeze check instead of skipping it.**
  `scripts/rebuild_freeze_4e80ac2.sh --check` already exited 1 when commit
  `4e80ac2` was absent, but the e2e positive case and any `--check` driven by
  hand could be skipped invisibly. The script now has exactly one skip path,
  `--allow-skip-missing-commit`: it prints
  `SKIPPED: pinned commit 4e80ac2 not present (fetch unavailable)` and exits 3.
  `scripts/run_quality_gate.py` treats exit 3 as `"status": "skipped"` (never a
  pass), writes the `SKIPPED:` line into `summary.json`, and renders `SKIP` plus
  a "Skipped Checks (not verified)" section in `report.md`; the gate itself
  stays strict unless `--allow-skip-missing-freeze-commit` is given.

- **Frozen `4e80ac2` tarball removed; rebuild is now a gate.** Removed
  `artifacts/p1_recall_plan/freeze_4e80ac2/ace-lite-4e80ac2.tar.gz` (1.49 MB, a
  plain `git archive` of `src tests pyproject.toml`) because it is
  byte-reproducible. `scripts/rebuild_freeze_4e80ac2.sh --check` rebuilds it from
  commit `4e80ac2` and compares sha256
  `957ab32d24b10dc9f07fa280459123e554b8abcb42779850f50505ff12c4073d`, degrading to
  per-entry plus normalized-tar content equivalence when a different zlib emits
  other deflate bytes. It runs as the `freeze_rebuild` step of
  `scripts/run_quality_gate.py` and as a step of the CI `test` job; the commit is
  pinned by tag `freeze/p1-recall-4e80ac2`, and `--fetch` lets a depth-1 CI
  checkout fetch it instead of failing.

- **Files larger than 5 MB are no longer indexed by default, and the skip is now
  reported.** `build_index` and the incremental refresh skip any file above
  `ACE_LITE_INDEX_MAX_FILE_BYTES` (default `5242880`; set `0` to disable the
  ceiling and index everything). The ceiling exists because a single 14.6 MB
  generated `.py` took a refresh from ~0.6 s to 16.7 s at 1.41 GB peak RSS.
  The skip is no longer silent: the payload carries
  `skipped_oversized = {count, bytes, paths, paths_truncated}` beside
  `added_files`/`pruned_files`, the CLI summary prints
  `skipped_oversized=<count> (<bytes>)` and a `WARNING:` line with up to 10
  refused paths on stderr (stdout stays pure JSON), and entries left over from
  an older cache are evicted (`reason=oversized_files_evicted`).

- **Wall-clock benchmark assertions moved out of the default test gate.**
  `test_refs_lazy_materialization_beats_snippet_path_for_top_level_symbols` and
  `test_selective_copy_beats_deepcopy_for_commit_history_payload` are marked
  `bench`; `addopts = ["-m", "not bench"]` keeps them out of `pytest`, and a
  manual `bench` CI job (`workflow_dispatch`) runs them with `pytest -m bench`.
  Rationale: both compare millisecond-scale timings, so a relative threshold
  would only move the flake band rather than remove it — the assertion is only
  meaningful on an idle runner.

- **Distribution channel retired PyPI publishing.** ACE-Lite now iterates
  as an independent Git-tag/source-checkout version stream. The
  `publish-pypi.yml` workflow was deleted, `get_update_status()` no longer
  queries PyPI by default (opt-in only), and upgrade docs now point at
  tagged checkouts / Git URLs. The last PyPI release remains 0.3.91.

- **Indexer tier classification deduplicated.** `indexing_resilience` now
  imports `classify_tier()` from `indexer.py` instead of carrying a copy.
- **`StageContext.state` keys centralized.** Cross-stage state keys are now
  `STATE_*` constants in `pipeline/types.py`; wire values are unchanged.
- **MCP snapshot construction is now spec-driven.** `_build_mcp_snapshot` in
  `runtime_settings.py` iterates `_MCP_ENV_FIELDS` for env conversion and
  presence-based provenance instead of parallel hand-written dicts; output
  (including settings fingerprint) is unchanged.
- **Skill manifest builds are cached in-process.** `build_skill_manifest()`
  now keys a bounded (8-entry) cache by a fingerprint of the skills tree
  (relative path, size, `mtime_ns`) and returns deep copies, so repeated
  runtime construction in long-lived processes (e.g. MCP server) skips
  file reads and frontmatter parsing. `clear_skill_manifest_cache()`
  drops the cache explicitly.
- **Quality-gate friction log no longer polluted by tests.** `main()` in
  `scripts/run_quality_gate.py` now resolves `--output-dir`, baselines and
  `--friction-log` relative to `--root` instead of the script's project
  root, so e2e tests with a temporary root write friction events under
  that root. The pip-audit baseline was refreshed to empty after verifying
  the four recorded CVEs are already resolved (current audit: 0 findings).
- **Chunk-materialization micro-benchmark skips under coverage.** `test_refs_lazy_materialization_beats_snippet_path_for_top_level_symbols` now uses the same `sys.gettrace()` guard as the stage-artifact benchmark, so `pytest_cov` no longer fails on tracing-distorted wall-clock ratios; the assertion still runs uncovered.
- **Locator queries no longer get a doc-sync boost in plan-quick scoring.** QueryFlags.from_query now suppresses weak secondary doc-sync markers when the query is a locator lookup (where ... / 在哪里 / 在哪儿...), mirroring the policy guard. Before this, policy resolved the code route while scoring still read doc_sync=True from the "state"/"状态" marker inside state machine/状态机 and boosted docs above the code answer (fixture: docs/design.md 8.578+7.0 outranked turn.rs 9.107). Primary doc markers (文档/docs/...) still win. Added a frozen dsh-rust-shaped fixture repository test for the four retrieval scenarios.
- **Chinese software concepts bridge to English code terms.** An all-CJK query such as "会话状态机在哪里实现" extracted only CJK bigrams, so the ranker returned 8/8 docs even after the locator fix: indexed symbols are ASCII and the Chinese doc comment was not indexed. Added generic zh->en software concept pairs (状态机->state/machine/transition, 会话->session, 审批->approval, 持久化->persist/storage) to the query-term compounds. These are language-level concepts, not repository symbol names, and only match CJK text, so the English benchmark set is unchanged. In the dsh-rust probe the target `crates/domain/src/turn.rs` rose from outside the window to rank 4.
- **Comment channel seat + CI gate (PR-5/PR-6).** `build_plan_quick` now calls `_inject_comment_channel_hits`: an existing candidate row is never reordered, a free seat gets the comment hit, and a full window swaps only the last non-doc row when the comment score clearly beats it (>= 1.05x). CI test job runs `scripts/run_chinese_benchmark.py` after pytest so a Chinese-side regression turns the gate red (report-only classes excluded). Baseline after PR-3/4: hit@8 0.875, zh_with_comment 1.0, zh_english_only 1.0.
- **Comment index channel: Rust/Python/Go/TS comments are indexed and searched (PR-3/PR-4).** A Chinese question ("会话状态机") has no lexical overlap with an ASCII symbol name, but the file's module comment says it verbatim. `parsers/base.py` gains `CommentEntry` (text, scope module/symbol/inline, owner symbol, line range) and `treesitter_engine.py` extracts comments for Rust (/// and //!), Python docstrings, Go and JS/TS comments; BM25 document tokens include comment CJK bigrams (cache version bm25-docs-v3) and new `index_stage/comment_channel.py` ranks comment hits. Chinese benchmark: hit@8 0.775 -> 0.875, zh_with_comment 0.6 -> 1.0, zh_english_only 0.6 -> 1.0.
- **Single retrieval decision: `query_analysis.py` (PR-1/PR-2).** `resolve_retrieval_policy()` and `QueryFlags.from_query()` each carried their own marker tables and guards, which drifted (a Chinese locator query routed `general` while scoring still read `doc_sync=True`). New `index_stage/query_analysis.py` exposes `analyze_query()` (pure signals), `decide_profile_name()` and `resolve_retrieval_decision()`; `resolve_retrieval_policy()` now delegates to it (128 captured outputs byte-identical) and `build_plan_quick` passes the decision into `score_plan_quick_rows()` so scoring never re-derives flags.
- **Chinese retrieval benchmark v1 (`benchmark/chinese_v1/`).** The frozen English benchmark has no Chinese query, which is how the Chinese locator / concept / doc-sync defects stayed invisible to every gate. Added a 40-case benchmark (8 classes x 5) over a tracked Chinese-annotated fixture repo (`benchmark/chinese_v1/fixture_repo/`), a runner (`scripts/run_chinese_benchmark.py`) with a frozen per-class baseline (`baseline.json`), and a gate that exits non-zero when any class re-metric drops. `zh_english_only` and `no_answer` are report-only. Baseline: hit@8=0.775, hit@1=0.575, mrr=0.643, route=1.0; `zh_with_comment`=0.6 and `zh_with_bilingual`=1.0 show the comment-index gap directly.
- **Chinese locator queries stay on the code route.** `resolve_retrieval_policy` recognised Chinese locator words (在哪里 / 在哪儿 / 何处) only at the start of the query, so the dsh-rust probe "会话状态机在哪里实现" was diverted to `doc_intent` by the unrelated doc-sync marker "状态" inside "状态机", while the equivalent English "where ..." stayed on the code route. Chinese locators are now matched anywhere in the query; documentation-section locators (文档通道在哪里加载章节) still route to docs via the primary doc marker.
- **Skills coverage audit: local-development skill added, ace-dev surfaces expanded.** `skills/ace-local-development.md` now covers editable install, version sync, focused tests, precommit validation, and quality-gate attribution (ruff/mypy/bandit/pip-audit/coverage/friction). `ace-dev` gained workspace, plugins/LSP/SCIP, embedding providers, memory graph views, profile facts, and Chinese/CJK docs-channel surfaces; release readiness now states Git-tag-only distribution (no PyPI).
- **Precommit validation reuses the launching interpreter.** `scripts/run_precommit_validation.py` now builds pytest/docs-validator commands with `sys.executable` instead of a literal `python`, so running it with the project venv no longer falls back to a system Python without ACE-Lite dependencies. Exit-code behavior is unchanged.

## [0.4.0] - 2026-12-14

First release since 0.3.91. (0.3.92 was bumped in the tree but never tagged
or published, so PyPI users upgrade from 0.3.91.) The 108 commits since then
are dominated by Chinese/CJK retrieval support.

Two internal-only artifacts are called out below rather than presented as
shipped features: the replay gate and the v2 case set live under
`artifacts/doc_retrieval_replay/`, are not packaged (`packages.find.where =
["src"]`), and are not wired into CI. They are described here because they
are the evidence behind the ranking fixes, not because `pip install` delivers
them.

### Added

- **Chinese (CJK) retrieval.** CJK bigrams are indexed into FTS5, Chinese
  sections are indexed as first-class targets, and English query concepts
  bridge to Chinese document sections. Queries no longer arrive tokenless.
- **`AE@k` (all-evidence-at-k)** metric in the shipped benchmark
  (`report_metrics.py`, `summaries.py`), so a case set can report incomplete
  evidence instead of scoring a partial hit as a full pass.
- `indexer`: read `.gitignore` in addition to `.aceignore`.
- `plugins`: isolate hook failures instead of aborting the whole run.

### Changed

- **`--memory-primary` now defaults to `none`** (was `mcp`). Callers relying
  on the previous implicit mcp/rest attempt must pass the flag explicitly.
- **MCP rejects undeclared tool arguments** instead of silently ignoring them.
  Existing callers that pass extra keys will now get an error rather than a
  successful no-op.
- A filename the query names verbatim now matches.

### Fixed

- **CJK/Chinese ranking defects** (largest cluster): Chinese content words no
  longer dropped when scaffold expansions fill the term list; Chinese
  what/which question words added; the docs channel no longer finds the answer
  and then discards it on quota; docs injection no longer dropped when the
  code pool is empty.
- **Stemming defects**: `-ses` plurals and `-sis`/`-tus` singulars were both
  stemmed wrong; silent-e and `-y` stems restored; the stemmer was truncating
  real words into non-words.
- **Stopword table** was missing 47 words that reached the code rankers; BM25
  no longer ranks `in`/`the` above content words.
- **Rank fusion**: the two BM25 backends are fused instead of one being picked
  and the other case lost; backend scores stay intact through rank fusion;
  fused evidence order is preserved in section bonuses.
- Parent chunks are credited to their best-ranked contained evidence row.
- Symbol names match on token boundaries; parsers no longer emit type
  references as type symbols.
- A document section is scored on its own evidence, not its file's.
- A paraphrase pair that fails both ways is no longer counted as a pass.

### Internal (not part of the shipped package)

- Replay gate with four separated scoring columns (`file_hit` / `section_hit`
  / `symbol_hit` / `answer_visible`) under `artifacts/doc_retrieval_replay/`.
  It is the measurement instrument behind the fixes above; it is not packaged
  and not run by CI. The shipped benchmark still uses `recall_hit`
  (`benchmark/case_evaluation_row.py`).
- Multi-document v2 case set and qualified-name-plus-kind symbol identity,
  same location and same caveat.

## [0.3.92] - 2026-04-18

### Added

- Added unified feedback scope diagnostics so `dev-feedback-summary` now reports the resolved issue-store path, root source, and fallback behavior directly in `observation_overview.issue_reports.scope_diagnostics`.
- Added per-path feedback explainability fields for selection reranking, including matched query terms, sample queries/events, capture-rate summaries, and average selected position.
- Added regression coverage for explicit feedback `root` propagation, MCP tool schema exposure, CLI help/root parity, and actual git worktree `.git` file layouts.

### Changed

- Aligned feedback scope handling across MCP and CLI so `feedback record`, `feedback stats`, and `ace_dev_feedback_summary` all resolve relative stores consistently under the requested `root`.
- Hardened git worktree repo-identity detection by parsing real `.git` indirection files, so fresh `ace-lite-mcp --self-test --root <worktree>` runs now keep `default_repo` on the canonical repository name instead of the worktree directory name.
- Expanded feedback and repo-identity validation to include fresh-process self-test checks and full local regression reruns, closing the gap between local code changes and live MCP runtime behavior.

## [0.3.91] - 2026-04-17

### Added

- Added `runtime_fingerprint` and canonical `repo_identity` details to `ace_health` so runtime/source mismatches and worktree-vs-repo identity drift are easier to diagnose from one payload.
- Added regression coverage for repo identity canonicalization, runtime sync warnings, memory namespace plumbing, and score-explainability constraints across memory/source-plan surfaces.

### Changed

- Tightened code-intent `plan_quick` reranking so ACE-Lite generated docs and broad markdown reports are penalized more aggressively unless the query explicitly asks for schema/contract-style documents.
- Hardened memory namespace boundaries across dual-channel fallback, local notes repo auto-tagging, and source-plan constraint eligibility so repo-scoped memory stays useful without dropping same-repo fallback rows.
- Strengthened index-stage cache manifest invalidation and version repair guidance so rapid cache rewrites, editable installs, and MCP runtime sync checks no longer produce stale results or misleading repair steps.

## [0.3.90] - 2026-04-17

### Added

- Added unified `observation_overview` output on `runtime status` and `runtime doctor` so runtime observability now surfaces developer feedback, issue reports, selection feedback, and cross-store gap signals together.
- Added regression coverage for runtime observation aggregation, repo-scope inference, issue-report visibility, and user-home feedback path expansion.

### Changed

- Standardized long-term memory layering metadata so captured facts and reports now carry stable abstraction/support/freshness/contradiction fields, and context reports expose the corresponding memory summary counters and follow-up prompts.
- Unified feedback observability across developer issues, issue reports, and selection feedback while demoting obvious ACE-Lite tooling artifacts during code-intent `plan_quick` queries.
- Hardened runtime feedback scoping so repo inference falls back from explicit filters to the latest runtime match and then the requested root, and default `~/.ace-lite/...` feedback paths resolve to the user home instead of being misread as repo-relative paths.

## [0.3.89] - 2026-04-16

### Changed

- Narrowed local notes repo-boundary filtering so temporary or generic `context-map/memory_notes.jsonl` paths no longer suppress same-repo notes by accident.
- Added regression coverage for generic notes paths and temp-root layouts while preserving explicit cross-repo filtering when the notes path carries a real repo boundary signal.

## [0.3.88] - 2026-04-16

### Added

- Added `cross-agent-repo-validation-and-feedback-loop`, a reusable skill that captures the real-repository validation workflow from `ace_health` and concrete query evidence through issue/fix capture, reruns, and feedback writeback.

### Changed

- Tightened retrieval routing and reranking for real-repository validation by recognizing stronger code intent, demoting ACE-Lite-generated feedback artifacts in general repo queries, and suppressing doc-focused refinements for obvious code lookups.
- Added repo-boundary filtering for local notes search and corrected MCP plan summaries so top-level `candidate_files` counts reflect actual indexed candidates instead of misleading empty `source_plan` payloads.
- Expanded regression coverage across retrieval-policy routing, plan-quick ranking, local notes isolation, MCP summary behavior, and skill-routing boundaries for the new real-world validation loop.

## [0.3.87] - 2026-04-16

### Changed

- Hardened cross-platform source-plan path handling so default handoff artifact and notes paths are emitted as stable POSIX repo-relative paths on every OS, with regression coverage that now fails locally before Linux CI can drift.
- Improved CI diagnostics by capturing `pytest` output to `pytest.log` and uploading it as an artifact on failures.
- Strengthened the tag-driven PyPI/TestPyPI publish workflow with release concurrency guards, publish metadata summaries, and post-publish JSON API visibility verification for the expected package version.

## [0.3.86] - 2026-04-16

### Changed

- Hardened GitHub Actions test collection by making the repository root importable in `tests/conftest.py` and running CI tests via `python -m pytest -q`.
- Added a documented manual PyPI fallback flow, including the Windows `twine --disable-progress-bar` workaround for local GBK terminal encoding failures.
- Translated `.agents/workflows/report-issue.md` into English and ignored the local `.venv-linux-ci/` workspace directory.

## [0.3.85] - 2026-04-16

### Changed

- Relaxed the PyPI/TestPyPI publish workflow so Trusted Publisher claims no longer require GitHub `environment` bindings by default, reducing first-release setup friction.
- Updated maintainer release guidance to clarify that workflow environments are optional and must exactly match the claims configured on PyPI/TestPyPI when enabled.

## [0.3.84] - 2026-04-16

### Added

- Added a tag-driven `publish-pypi.yml` workflow so `refs/tags/vX.Y.Z` can build validated distributions and publish them through Trusted Publisher/OIDC.

### Changed

- Updated release and upgrade documentation to distinguish internal editable/source updates from versions that are actually published to PyPI/TestPyPI.

## [0.3.83] - 2026-04-16

### Added

- Added install/update introspection for ACE-Lite so runtime surfaces can report install mode, recommended upgrade command, and fail-open latest-release visibility.
- Added `ace-lite self-update` with `--check` support to resolve the correct update path for editable checkouts versus installed packages.

### Changed

- Extended MCP/runtime doctor version reporting to expose structured `update_status`, and documented the recommended Python-native upgrade flows including `pipx` and `uv tool`.

## [0.3.82] - 2026-04-16

### Changed

- Closed the late maintainability wave set by stabilizing shared seams across skills catalog/MCP-CLI handoff, workspace context-report writing, case-evaluation payload builders, observability summaries, and source-plan report-only helpers.
- Added dedicated benchmark/config lanes plus focused optimizations for `context_refine`, index candidate cache reuse, repomap seed pruning, and skills budget defaults, while expanding the golden/test maintenance guardrails that keep those seams stable.

## [0.3.79] - 2026-04-14

### Changed

- Added shared benchmark summary-view helpers in `report_summary.py` so report-only consumers can read top-level and nested summary mappings without duplicating dict-unwrapping boilerplate.
- Switched benchmark runtime-stats and observability report rendering paths to use the shared summary-view helpers, further shrinking the report stack's repetitive parsing surface while preserving report-layer governance boundaries.

## [0.3.78] - 2026-04-14

### Changed

- Split `orchestrator_runtime_support_compat.py` so stage-group rerun policy now lives behind `OrchestratorRuntimeStageGroups`, while compat patchpoint re-exports remain a thinner shell with Protocol-typed dependencies.
- Reused precomputed `ltm_latency_alignment_summary` during benchmark report rendering and made `write_results()` reuse a single `build_results_summary()` result for both markdown rendering and `summary.json` emission.

## [0.3.77] - 2026-04-14

### Changed

- Added explicit typed bridge casts in `orchestrator_runtime_support.py` so the runtime-support wrapper seam no longer leaks `Any` across lifecycle, source-plan replay, finalization, and agent-loop passthrough helpers.
- Expanded the strict hotspot `mypy` override to include `ace_lite.orchestrator_runtime_support`, closing the immediate no-any-return follow-up identified after the Wave19 scope tightening.

## [0.3.76] - 2026-04-14

### Changed

- Tightened `mypy` checks for the typed orchestration support seams added in the recent finalization and factory refactor waves, without yet widening the scope to `orchestrator_runtime_support.py`.
- Updated quality governance guidance to mark the new strict hotspot boundary and preserve `orchestrator_runtime_support.py` as the next focused typing cleanup target.

## [0.3.75] - 2026-04-14

### Changed

- Canonicalized `validation_rich` trend reporting so the default latest input now resolves to `validation_rich/latest/summary.json`, while `tuned/latest` remains an explicit override path.
- Added trend-report metadata for latest input semantics to reduce ambiguity between canonical current and explicit latest-report overrides.

## [0.3.74] - 2026-04-14

### Changed

- Extracted grouped-config normalization and runtime projection payload-map assembly from `create_orchestrator()` into `orchestrator_factory_support.py`, reducing factory shell density without changing CLI config behavior.
- Added a direct unit seam for factory payload-map assembly so grouped overrides remain locked outside the `create_orchestrator()` entrypoint.

## [0.3.73] - 2026-04-14

### Changed

- Added a typed finalization dependency boundary so orchestrator runtime finalization now consumes a single dataclass-backed dependency object instead of multiple loose callback and runtime-handle parameters.
- Exposed minimal Protocol contracts for finalization payload building, trace export, durable stats recording, and runtime state/manager hooks to support further orchestration typing work.

## [0.3.72] - 2026-04-14

### Changed

- Simplified orchestrator finalization by removing trace and durable-stats passthrough helpers from `AceOrchestrator` and injecting the finalization runtime with explicit payload/observability callbacks.
- Promoted skill metadata linting to the default quality gate and added a `skills/`-aware pre-commit validation path that runs `pytest -q tests/unit/test_skills.py -k lint`.

## [0.3.65] - 2026-04-13

### Added

- Added a dated quality-optimization baseline generator plus focused regression coverage for hotspot metrics and artifact emission.
- Added explicit orchestrator typed contract and runtime projection test coverage, including shared config projection helpers and commit-time pre-commit hook validation.

### Changed

- Wired the `plan_quick` strategy registry, reduced `repomap/cache` payload copying, narrowed high-risk cache exception handling, and trimmed `indexer` scan overhead while preserving output ordering.
- Moved orchestrator request/response typing and state projection into shared contract and payload-builder seams, and split config boundary validation from runtime projection so `runtime_settings` and CLI orchestrator factory reuse the same normalization path.
- Updated maintainer architecture, onboarding, quality governance, and system map documentation to reflect the stabilized Phase 1 and Phase 2 quality optimization surfaces.

## [0.3.64] - 2026-04-12

### Added

- Added task-level note slots to `ace_memory_store` across CLI and MCP surfaces so requirement, contract, area, decision type, and task ID metadata can be captured explicitly.
- Added a reproducible replay benchmark under `benchmark/session_feedback_2026_04_12/` plus a maintainer guide for session feedback capture.

### Changed

- Hardened `plan_quick` and retrieval policy intent detection so requirement IDs such as `EXPL-01` and `req-02` are recognized case-insensitively and normalized consistently.
- Updated maintainer documentation to reflect the real `--context-report-path` and `feedback_record` public contracts.

## [0.3.63] - 2026-04-08

### Added

- Added `src/ace_lite/plan_payload_view.py` to centralize read-only fallback resolution for `source_plan`, validation payloads, stage lists, repomap, and retrieval subgraph inputs.
- Added unit coverage in `tests/unit/test_plan_payload_view.py` to lock the fallback contract used by report and graph view builders.

### Changed

- Refactored `context_report.py` and `retrieval_graph_view.py` to consume the shared plan payload view helpers instead of duplicating nested/top-level payload parsing.
- Normalized read-only report and retrieval graph warning text so rendered output is more stable for humans and downstream agents.

## [0.3.60] - 2026-03-26

### Added

- Added the H2 2026 optimization roadmap under `docs/maintainers/ROADMAP_2026H2_OPTIMIZATION.md`.
- Added focused unit coverage for skill frontmatter linting and the shared `classify_tier()` helper.

### Changed

- Promoted duplicated index tier classification into a module-level `classify_tier()` helper for full and incremental indexing paths.
- Skill manifest linting now tracks missing frontmatter fields before runtime backfill so CI can flag missing `token_estimate` and `default_sections` accurately.

## [0.3.54] - 2026-03-23

### Added

- Added runtime persistence for `learning_router_rollout_decision` plus guarded-rollout scaffold payloads in `index.adaptive_router` and `observability`, while keeping rollout disabled by default.
- Added top-level benchmark and report contracts for `source_plan_failure_signal_summary` and `learning_router_rollout_summary` so validation-rich, freeze, and maintainer review flows can consume stable rollout-readiness evidence.

### Changed

- Extended validation-rich and release-freeze scripts to preserve the newer report-only rollout summaries across metrics collection, trend/comparison reports, promotion review, and freeze regression.
- Updated maintainer benchmarking and releasing guides to document the guarded-rollout readiness review path and the new report-only evidence surfaces.

## [0.3.52] - 2026-03-23

### Added

- Added `benchmark_ops` readers for `retrieval_frontier_gate_summary` and `repomap_seed_summary` so scripts and CI can consume those summaries without hand-parsing benchmark result payloads.

### Changed

- Extended Q3 benchmark observability so graph-lookup weights, normalization traces, repomap seed/cache signals, and deep-symbol hard cases flow through benchmark summaries, reports, and arm-sweeper review surfaces.
- Updated arm-sweeper and benchmark CLI support contracts to retain both Q2 and Q3 gate summaries through script, markdown, and writer paths.

## [0.3.40] - 2026-03-12

### Added

- Added a sandbox-aware `validation` stage with a stable top-level contract, timeout fallback payload, and focused regression coverage.
- Added bounded agent-loop action contracts plus a controller shell that can request one incremental rerun from validation diagnostics.

### Changed

- Extended plan payload observability with `validation` and `agent_loop` runtime summaries while keeping fail-open defaults intact.
- Enabled post-validation incremental rerun orchestration for the `index -> repomap -> augment -> skills -> source_plan -> validation` path when the bounded loop is explicitly enabled.

## [0.3.38] - 2026-03-11

### Added

- Added the `grpc-java` dependency-heavy benchmark target plus a dated Java large-repo evidence artifact.
- Added post-hotspot release-governance and handoff documentation used during the maintainability wave closeout.

### Changed

- Decomposed benchmark evaluation, summary, CLI benchmark, runtime, MCP service, repomap builder, and orchestrator maintainer paths into smaller helper or handler boundaries.
- Refreshed hotspot governance, release/install drift verification, and latency/SLO release guidance for the closed post-backlog maintainability wave.

## [0.3.33] - 2026-03-10

### Added

- Added reward-log replay artifacts for router delayed rewards and explicit online-bandit rollout checkpoint documentation.

### Changed

- Closed the yearly `Y22` online-bandit stream with dated opt-in benchmark evidence and explicit repeated-green promotion requirements.
- Hardened layered config loading so benchmark target roots use their own `.ace-lite.yml` during local opt-in experiments and MCP/runtime upgrades.

## [0.3.32] - 2026-03-09

### Added

- Added a dedicated `stale_majority` feature slice to the benchmark matrix with a synthetic benchmark repo and stable report-only chunk-guard gates.

### Changed

- Extended comparison-lane benchmark summaries and Markdown reports with retained-anchor hit metrics for stale-majority analysis.
- Closed the `Y12` yearly stream by promoting stale-majority evidence from an observational lane to an enforced feature-slice gate while keeping SHARS-lite in `report_only` mode.

## [0.3.31] - 2026-03-09

### Added

- Added adaptive router Phase 0 observability plumbing so plan/benchmark config can surface router metadata through index payloads and trace tags without changing retrieval behavior.
- Added index payload and stage-tag coverage for adaptive router metadata, including repo-config driven CLI validation.

### Changed

- Added a safe source-plan replay cache guarded by stable upstream fingerprints to reduce repeated planning cost without reusing stale plans.
- Added an adaptive promotion governance matrix to document benchmark-backed rollout controls for future retrieval/chunking promotion work.
- Added a stage-aware chunking hard-case benchmark slice to stress latency/quality tradeoffs on difficult retrieval cases.

## [0.3.27] - 2026-03-05

### Changed

- Hardened co-change in-memory cache operations with a lock to prevent race conditions during concurrent reads/writes.
- Refactored embedding/cross-encoder rerank paths to a shared core implementation for consistent scoring, thresholding, and stats generation.
- Simplified embedding stats serialization using dataclass conversion and unified empty-input stats handling.

## [0.3.26] - 2026-03-05

### Added

- Added `ace-lite workspace` command group for multi-repo decision hubs (manifest validation, summary indexing, routing/plan building, and routing benchmarks).
- Added workspace summary index v1 (`context-map/workspace/summary-index.v1.json`) for repo-level routing tokens.
- Added workspace benchmark baseline artifacts and CI-friendly threshold checks (`workspace benchmark --baseline-json ... --fail-on-baseline`).

### Changed

- Workspace evidence validation rejects non-finite `min_confidence`/`confidence` inputs and emits structured violation details for machine checks.
- Workspace manifest and summary-index helpers now treat booleans as invalid integer limits to avoid YAML truthy surprises.

## [0.3.25] - 2026-02-26

### Added

- BM25-lite now caches file token statistics keyed by `index_hash` for faster repeated queries (LRU, best-effort).

### Changed

- Index-stage BM25-lite / hybrid_re2 now pass `index_hash` into BM25-lite to enable corpus caching.

## [0.3.24] - 2026-02-26

### Added

- Added shared code-aware tokenization helpers (`ace_lite.text_tokens`) for consistent lexical behavior across stages.

### Changed

- Improved lexical retrieval by splitting `camelCase`/`snake_case` identifiers in BM25-lite ranking and hybrid term coverage.
- Term extraction now supplements query tokens with code-aware splits for better identifier-style queries.
- Local notes lexical matching now reuses the shared code tokenization helper.

## [0.3.23] - 2026-02-26

### Added

- MCP config now supports `ACE_LITE_TOKENIZER_MODEL` for consistent token budgeting across tools.
- Unit tests ensuring RepoMap token budgeting uses the shared token estimator and respects `tokenizer_model`.

### Changed

- RepoMap token budgeting now uses the shared tokenizer-based estimator (tiktoken when available) instead of whitespace splitting.
- Repomap stage cache keys now include `tokenizer_model` to avoid cross-model cache reuse.

## [0.3.22] - 2026-02-25

### Added

- Added H2 2026 optimization roadmap (`docs/maintainers/ROADMAP_2026H2_OPTIMIZATION.md`).
- Extended the external OSS benchmark matrix with Lens Protocol core (Solidity) cases.

## [0.3.21] - 2026-02-25

### Added

- Plumbed `memory.gate` and `memory.postprocess` config through CLI config resolution and into `create_orchestrator()` / `run_plan()`.
- MCP `config_pack` overrides now support `memory_gate_*` and `memory_postprocess_*` tuning keys.

### Changed

- Memory retrieval gate is now opt-in by default (`memory.gate.enabled=false`) to avoid surprising behavior changes for short queries.
- Normalized documentation index encoding.

## [0.3.20] - 2026-02-25

### Added

- OpenClaw plugin wrapper under `integrations/openclaw/ace-lite-openclaw-plugin/` (stdio MCP) exposing core `ace_*` tools and optional auto-injected `plan_quick` context.
- `docs/guides/OPENCLAW.md` setup notes.

### Changed

- MCP default language profile now includes `solidity`.

## [0.3.19] - 2026-02-25

### Added

- Version drift detection: health/startup now warn when `pyproject.toml` differs from installed pip metadata (common after `git pull` without reinstall).
- `scripts/update.ps1` and `make update` to pull + `pip install -e` and print version info.
- Solidity indexing now discovers `.sol` sources under `node_modules/` (while still skipping non-Solidity files there).
- Index entries now include a `tier` field (`first_party` vs `dependency`) for better default ranking behavior.

### Changed

- Improved Solidity import resolution for `node_modules/` and common Foundry `lib/<pkg>/src|contracts` layouts (repomap adjacency + reverse-dependency expansion).

## [0.3.18] - 2026-02-25

### Added

- Solidity (`.sol`) indexing support (tree-sitter) with contract/function/event/import extraction.

## [0.3.17] - 2026-02-25

### Added

- `ace-lite demo` one-command flow (seed demo repo + run plan); optional `--clone-url` path.
- `ace-lite benchmark diff` for offline comparison between two benchmark runs.
- Config-driven tuning knobs for `hybrid_re2` weighting (BM25/heuristic/coverage/scale).
- Docs index and release readiness docs (compatibility matrix, upgrade guide, release checklist).

## [0.3.16] - 2026-02-25

### Added

- Optional ripgrep-powered exact search boost/injection for index-stage candidate ranking (feature-flagged via `--exact-search*`).

## [0.3.15] - 2026-02-25

### Added

- Index stage now emits `context_budget` and a stable `selection_fingerprint` for deterministic run diffs.

## [0.3.14] - 2026-02-25

### Changed

- `ace-lite index` now reuses and incrementally refreshes an existing index file by default.

## [0.3.13] - 2026-02-25

### Changed

- Switched the default candidate ranker to `rrf_hybrid` (hybrid retrieval by default for index-stage candidate selection).

## [0.3.12] - 2026-02-25

### Added

- Added `sentence_transformers` embedding provider option for local embeddings (e.g. `nomic-ai/CodeRankEmbed`).

### Changed

- Hardened generated-code detection heuristics for down-weighting.
- Expanded MCP default languages to match the broader default language profile.

## [0.3.11] - 2026-02-25

### Added

- Added external OSS benchmark matrix config `benchmark/matrix/external_oss.yaml`.
- Added protobuf-go benchmark cases to cover generated-code-heavy repos.
- Added reproducible benchmarking documentation.

## [0.3.10] - 2026-02-24

### Added

- Expanded default language profile and file-extension detection (Rust/Java/C/C++/C#/Ruby/PHP + opt-in Kotlin/Swift/Bash/Lua).
- Best-effort Tree-sitter symbol extraction for additional languages.
- Added new documentation: getting started, MCP setup templates, and `.aceignore` cookbook.

### Changed

- Updated README and Getting Started to reflect expanded language support and new docs.

## [0.3.9] - 2026-02-24

### Added

- Added `ace-lite doctor` as a convenience alias for `ace-lite runtime doctor-mcp`.
- Added English getting started documentation.

### Changed

- README now links Getting Started and highlights `ace-lite doctor` for quick checks.

## [0.3.8] - 2026-02-24

### Added

- `plan_quick` now supports index cache reuse, ranker selection, and optional seeded repomap expansion output.
- `ace_plan_quick` MCP tool exposes plan_quick tuning options (ranker, cache path, incremental toggle, and repomap expansion).

### Changed

- `plan_quick` uses `build_or_refresh_index()` by default to avoid full index rebuild per call.

## [0.3.7] - 2026-02-24

### Added

- Index entries now include a `generated` flag to help down-weight auto-generated code without hard-excluding it.

### Changed

- `plan_quick` now uses index-term heuristic ranking as the primary signal (repomap is only a safety fallback).
- RepoMap base scoring down-weights generated files to prevent static maps from over-favoring generated code.
- README now includes `.aceignore` examples for Go repos with generated code.

## [0.2.0-rc3] - 2026-02-13

### Added

- Local notes recall path via `LocalNotesProvider` with namespace-aware filtering and deterministic lexical scoring.
- Expiry maintenance commands: `ace-lite profile vacuum` and `ace-lite memory vacuum`.
- Memory quality regression metrics and gates in benchmark/freeze flows (`notes_hit_ratio`, `profile_selected_mean`, `capture_trigger_ratio`).

### Changed

- `ProfileStore` now supports near-duplicate dedupe and deterministic importance/recency-aware injection ranking.
- Memory stage observability now reports notes source mix, disclosure/cost fields, and capture/profile selection telemetry.
- Benchmark matrix and release-freeze reports include memory-focused thresholds and summaries.

### Fixed

- Memory note pruning and persistence paths are now expiry-aware and idempotent across repeated vacuum runs.

## [0.2.0-rc2] - 2026-02-13

### Added

- Namespace/profile/capture memory workflow and local memory CLI flows (`memory search/store/wipe`, profile actions).
- Signal extraction module for deterministic memory capture trigger evaluation.

### Changed

- `AceOrchestrator` initialization is config-driven via `OrchestratorConfig` (breaking API change).
- CLI entrypoints were modularized under `cli_app/commands`.

### Chore

- Ignore local review/tool artifacts in git (`.context/`, `.claude/`, `test_output.*`).

## [0.2.0-rc1] - 2026-02-10

### Added

- Multi-repository benchmark matrix support and threshold gates.
- Release-freeze regression script and CI workflow.
- RepoMap signal fusion improvements (graph/import-depth/reference-aware).
- MCP runtime JSON-RPC path with timeout/retry and fallback behavior.

### Changed

- Pipeline observability and benchmark artifacts expanded for release gating.
- Documentation updated with release candidate playbook and onboarding guidance.

### Fixed

- Stabilized ranking defaults and cochange cache behavior for reproducibility.
