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
- No size cap and no binary sniffing are added: that would diverge from full-build
  behaviour, which has none. Filter by ignore rules instead; large generated trees belong in
  `.gitignore` / `.aceignore`.

What the refresh reports (so nothing is silent):

- `index_cache.added_files` — how many files the incremental pass newly inserted.
- `index_cache.pruned_files` — how many entries were dropped because the file no longer
  exists. This covers deleting **or renaming** an untracked file, which leaves no row in
  `git status` at all: previously the stale entry kept matching queries after the file was
  gone.
- `index_cache.changed_files`, `mode`, and `reason` (`cache_only`, `incremental_update`,
  `full_build`, `non_indexable_changes`, …).

Known limits:

- Without a `.git` directory there is no changed-file signal, so an existing cache is reused
  as-is; rebuild with `ace-lite index --root <dir>` (or delete `context-map/index.json`)
  after edits outside git.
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
| `ACE_LITE_PLAN_QUICK_VOCAB_CACHE` | **on** (`1`) | Reserved name for reusing the per-index content vocabulary across `plan-quick` calls. **Not implemented in 0.4.0**: the variable is currently ignored (the vocabulary is rebuilt per process), so the documented default describes the intended behaviour of the optimisation, not a live code path. |
| `ACE_LITE_PLAN_QUICK_VOCAB_CACHE_MAX_ENTRIES` | **4** | Reserved name for the size bound of the vocabulary cache above (number of cached index identities). **Not implemented in 0.4.0**: ignored, same caveat as the switch itself. |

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
