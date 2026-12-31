# Indexing Guide

Use `ace-lite index` to build the distilled repository index consumed by planning and retrieval.

This page is the single authoritative description of **what the index contains** (in
particular how untracked files are treated) and of the **environment switches that change
index-backed retrieval**. Other guides link here instead of restating it.

Recommended reading:
- [Getting Started](./GETTING_STARTED.md)
- [Indexer Design](../design/INDEXER_DESIGN.md)

## Untracked files

Policy: **untracked files are indexed (choice A), under exactly the same rules as tracked
files.** There is no "untracked" special case: if a file is not ignored and its extension is
in the configured language profile, it belongs in the index whether or not `git` knows it.

Why inclusion rather than a "this index has no untracked files" notice:

- A full build (`build_index`) walks the filesystem (`os.walk`), never `git ls-files`, so it
  has always seen untracked files. Excluding them from incremental refreshes made the same
  repository produce two different indexes depending on whether a cache already existed —
  a stale-result bug, not a retrieval-policy choice.
- Plan/retrieval behaviour itself is untouched: no scoring change, no change to
  `build_plan_quick` defaults, no change to candidate selection. The only thing that changes
  is that the index finally contains the files the full build already contained.

How generated and temporary files are kept out (why widening to untracked is still safe):

- `git status` — the source of the changed-file list — never reports ignored paths, so
  everything matched by `.gitignore` (build output, `node_modules/`, `dist/`, caches, …)
  stays out automatically. `.aceignore` is applied on top during indexing.
- The extension allow-list (`--languages`, default profile of source languages) plus
  `DEFAULT_EXCLUDE_DIRS` (`.git`, `.venv`, `node_modules`, `build`, `dist`, `artifacts`, …)
  are applied to the changed paths, so editors' swap files, logs, archives and binaries never
  qualify.
- A per-file size ceiling (5 MB, `ACE_LITE_INDEX_MAX_FILE_BYTES`) is applied identically by
  the full build and by the incremental refresh. It exists because parsing cost is worse than
  linear in file size: a single 14.6 MB generated `.py` file took a refresh from ~0.6 s to
  16.7 s and 1.41 GB peak RSS (~97x amplification). Files above the ceiling are skipped and
  reported as a first-class fact, never silently dropped: the payload carries
  `skipped_oversized = {count, bytes, paths, paths_truncated}` next to `added_files` /
  `pruned_files` (plus `max_file_bytes`), `paths` lists up to
  `SKIPPED_OVERSIZED_SAMPLE_LIMIT = 10` refused files with `paths_truncated` marking the
  remainder, and the CLI summary prints `skipped_oversized=<count> (<bytes>)` followed by a
  `WARNING: skipped N file(s) / X KB above the 5 MB size ceiling` line and a `refused: …`
  path list on stderr. `ACE_LITE_INDEX_MAX_FILE_BYTES=0` restores the old unlimited
  behaviour (nothing is skipped, so `skipped_oversized.count` is 0).
- Scale check (5000 new untracked files, 2000 of them indexable `.py`, plus 3000 `.js` files
  in a `node_modules/` directory that no ignore file mentions): refresh 0.63–0.81 s / 73.4 MB
  peak RSS versus 0.63–0.66 s / 73.4 MB for the same files already tracked (ratio ~0.99x).
  The 3000 `node_modules` files stayed out (0 entries) through the extension allow-list and
  `DEFAULT_EXCLUDE_DIRS` alone. No count cap or directory blacklist is needed beyond the
  ignore rules that git already applies.

What the refresh reports (so nothing is silent):

- `index_cache.added_files` — how many files the incremental pass newly inserted.
- `index_cache.pruned_files` — how many entries were dropped because the file no longer
  exists. This covers deleting **or renaming** an untracked file, which leaves no row in
  `git status` at all: previously the stale entry kept matching queries after the file was
  gone.
- `index_cache.changed_files`, `mode`, and `reason` (`cache_only`, `incremental_update`,
  `full_build`, `non_indexable_changes`, `oversized_files_evicted`, …).
- `index.skipped_oversized` / `index_cache.skipped_oversized` — how many files the size
  ceiling refused, their total bytes, and a bounded sample of their paths. Counted at the
  same rank as `added_files` and `pruned_files` so a skipped file is visible without
  inspecting objects.
- `ace-lite index` prints a human-readable refresh summary to **stderr** (stdout stays pure
  JSON), e.g.
  `Index refresh: incremental_update; changed=2; added=1; pruned=1; skipped_oversized=0`.

When the untracked channel is unavailable (nothing is silent any more):

- No `.git` directory → `index_cache.untracked_visibility = "unknown"`,
  `untracked_issue = "not_a_git_repository"` and the warning
  `index may not include untracked files: not a git worktree, so untracked files cannot be
  detected`.
- `git` missing from `PATH` → `untracked_issue = "git_unavailable"`, same warning shape.
- `git status` exits non-zero or times out → `untracked_issue = "git_status_failed"` /
  `"git_status_timeout"`, same warning shape.
- The `ace-lite index` summary prints any of these as `WARNING: …` on stderr, so a reused
  cache is never presented as complete. Rebuild with `ace-lite index --root <dir>` (or delete
  `context-map/index.json`) after edits outside git.
- `.gitignore` scope is honoured; if generated output is not ignored, it will be indexed.

## Environment switches (index-backed retrieval)

Scope: **process-level**. Each value is read from the environment of the running process
(`ace-lite ...`, MCP server, orchestrator) at call time; nothing is persisted.

Configuration files: **there is no `.ace-lite.yml` key and no `~/.ace-lite/config.toml` key
for any of these switches.** Setting them in a config file has no effect.

Precedence: an explicit CLI flag always wins over the environment variable, which wins over
the built-in default.

| Switch | Default | Effect |
| --- | --- | --- |
| `ACE_LITE_PLAN_QUICK_CONTENT_BOOST` | **off** (`0`/unset) | Opt in to the lexical content channel (symbols/references/literals) for `plan-quick` before pool truncation. Equivalent CLI flag: `--content-boost` / `--no-content-boost`; the flag overrides the env var. `1`, `true`, `yes`, `on` enable it. |
| `ACE_LITE_INDEX_MAX_FILE_BYTES` | `5242880` (5 MB) | Per-file indexing ceiling, applied by both `build_index` and the incremental refresh. Larger files are skipped from indexing by default, reported as `skipped_oversized` (count + bytes + up to 10 paths) in the payload, the refresh summary and a stderr warning. `0` disables the ceiling. |
| `ACE_LITE_PLAN_QUICK_VOCAB_CACHE` | **reserved** | **Reserved, not a usable switch.** Belongs to an unmerged branch and is ignored by this release: do not document, set or rely on it. The 4-entry default below is a reservation only. |
| `ACE_LITE_PLAN_QUICK_VOCAB_CACHE_MAX_ENTRIES` | **reserved** | **Reserved, not a usable switch.** Same unmerged branch, same caveat: ignored today; `4` is the reserved value, not a live bound. |

Of the retrieval switches above, only `ACE_LITE_PLAN_QUICK_CONTENT_BOOST` (with its CLI
counterpart `--content-boost`) is live on this branch. The two `..._VOCAB_CACHE*` names are
reserved for an unmerged branch and must not be treated as available configuration.

Additional tuning variables of the same channel, read from the environment with the
built-in defaults shown (all also process-level, none configurable from a config file):

| Variable | Default |
| --- | --- |
| `ACE_LITE_PLAN_QUICK_CONTENT_BOOST_PER_TERM` | `2.0` |
| `ACE_LITE_PLAN_QUICK_CONTENT_BOOST_PER_SUBTERM` | `0.5` |
| `ACE_LITE_PLAN_QUICK_CONTENT_BOOST_PER_LITERAL` | `2.0` |
| `ACE_LITE_PLAN_QUICK_CONTENT_BOOST_LITERAL_PAIR_BONUS` | `0.5` |
| `ACE_LITE_PLAN_QUICK_CONTENT_BOOST_CAP` | `6.0` |
| `ACE_LITE_PLAN_QUICK_CONTENT_BOOST_DF_CAP` | `0.10` |
| `ACE_LITE_PLAN_QUICK_CONTENT_BOOST_MIN_TERM_LEN` | `4` |
| `ACE_LITE_PLAN_QUICK_CONTENT_BOOST_REACH_FACTOR` | `4` |
| `ACE_LITE_GIT_STATUS_CACHE_TTL_SECONDS` | `1.0` |
| `ACE_LITE_GIT_TIMEOUT_SECONDS` | `2.0` |

Content boost is **off by default**, so the default retrieval result set is unchanged by this
documentation and by the untracked-file policy above.
