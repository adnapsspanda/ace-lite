# H2 2026 Optimization Roadmap

This document captures the optimization opportunities identified during code review and ranks them by implementation priority.

## Guiding Principle

> Continue with additive, outer-layer improvements. Do not rewrite the internal core protocol or data model solely for compatibility or performance.

## Priority Matrix

| # | Optimization Area | Priority | Status | Rationale |
|---|---|---|---|---|
| 1 | Fix broken document references and complete the roadmap | **P0** | Done | Confirmed issue with immediate maintenance value |
| 2 | Stay on the "outer-layer additive optimization" path | **P1** | Ongoing | Architectural direction remains sound |
| 3 | Tighten skill frontmatter linting and CI enforcement | **P1** | Done | `lint_skill_manifest()` is enforced via `test_repo_skills_pass_frontmatter_lint` on every push (test job) and the `skills_lint` step in the quality gate |
| 4 | Extract `classify_tier()` into a module-level function | **P1** | Done | Single `classify_tier()` in `indexer.py`; the duplicate in `indexing_resilience.py` was removed and both indexing paths share it |
| 5 | Replace raw `StageContext.state` keys with constants | **P1** | Done | Cross-stage keys are `STATE_*` constants in `pipeline/types.py`; stage/orchestrator readers and writers use them (wire values unchanged) |
| 6 | Add persistent caching for skill manifests | **P2** | Done | Process-local fingerprint cache in `build_skill_manifest()` (path + relpath/size/mtime_ns, deep-copy isolation, bounded at 8 entries); warm builds skip file reads/YAML/frontmatter parsing. No on-disk persistence needed at current scale (11 skills) |
| 7 | Refactor MCP provenance handling in `runtime_settings.py` into an iteration-based pattern | **P2** | Done | `_build_mcp_snapshot` now iterates `_MCP_ENV_FIELDS` specs for conversion and presence-based provenance; snapshot/provenance verified field-for-field against a pre-refactor golden capture (including fingerprint) |
| 8 | Expand protocol shims only when concrete integrations require it | **P2** | Deferred | Should be driven by real integration demand |

## Explicit Non-Goals

| Area | Reason |
|---|---|
| More sophisticated skill-routing algorithms | Diminishing returns relative to current complexity |
| A general-purpose MemoryBench platform | Too far from the project's core focus |
| Rewriting the internal memory/profile/core stack | Not worth the cost merely for compatibility |
| Large-scale orchestrator decomposition | High risk with no urgent payoff today |

## Completed Improvements

- Skill loading now follows a "route first, hydrate later" lazy-loading pattern.
- The Supermemory graph view is already implemented in `graph_view.py`.
- The thin protocol compatibility layer has been validated, including `containerTag` fallback behavior.
- Incremental indexing fingerprint support is already working.
- `classify_tier()` deduplicated: resilient indexing now imports the helper from `indexer.py`.
- Cross-stage `StageContext.state` keys centralized as `STATE_*` constants in `pipeline/types.py`.
- MCP snapshot construction in `runtime_settings.py` is now spec-driven (`_MCP_ENV_FIELDS` iteration) for both value conversion and provenance.
- Skill manifests are cached process-locally in `build_skill_manifest()` keyed by a `(path, size, mtime_ns)` fingerprint; callers receive deep copies.
