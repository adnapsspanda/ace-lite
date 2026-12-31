# Privacy and Security Notes

ACE-Lite is local-first, but "local" does not mean "reads nothing" or "writes
nothing." Indexing reads repository files; retrieval reads the generated index;
memory reads the notes you store. Treat the generated artifacts with the same
care as the repository they came from.

## What gets read and written

The indexer reads files under `--root` that survive `.gitignore` and
`.aceignore`. It writes artifacts under `context-map/` (or the `--output` path
you choose). In this checkout:

| Artifact | What it contains | Contains file bodies? |
| --- | --- | --- |
| `context-map/index.json` | Paths, hashes, symbols, imports, classes, functions, references, tier | No for code; the payload is metadata |
| `context-map/index.db` | Full-text index of documentation sections (`docs_fts`, including `body`) | Yes, documentation text |
| `context-map/docs_sections_cache.json` | Cached documentation section text | Yes, documentation text |
| `context-map/memory_notes.jsonl` (default) | Notes written through the memory commands | Whatever the note contains |

The index is not a redaction tool. Paths, symbol names, documentation text, and
notes can all be sensitive. If a repository contains credentials in
documentation or comments, assume those strings can reach the index and the docs
cache.

`context-map/` is already in `.gitignore` in this repository. Keep it that way.
Do not attach a generated `context-map/` to an issue or a pull request without
reading it first.

## Sensitive repositories

- Add exclusions to `.aceignore` (gitignore-like patterns, matched against
  repo-relative POSIX paths) for generated, vendored, or secret-bearing trees.
  `.gitignore` is applied first; `.aceignore` is applied after it and can widen
  or narrow the set.
- After changing an ignore file, rebuild the index and confirm the file count and
  the paths you expected. The cache is invalidated by the change, so the next run
  reflects it.
- The 5 MB default file-size ceiling (`ACE_LITE_INDEX_MAX_FILE_BYTES`) skips large
  files, but it is a performance guard, not a security boundary. A small file
  full of secrets is still indexed.
- If you only need a quick look, point `--output` at a temporary directory and
  delete it afterwards instead of rebuilding the repository's `context-map/`.
- For notes, set `ACE_LITE_NOTES_PATH` to a location outside the repository, or
  delete the default notes file when you are done.

## Credentials in MCP configuration

MCP host configurations are usually plain JSON or TOML on disk and often end up
in dotfiles repositories. Do not put long-lived tokens in a committed config.

- Prefer environment variables managed by the host or the OS keychain. The
  server reads its memory/embedding settings from environment variables such as
  `ACE_LITE_REST_BASE_URL`, `ACE_LITE_MCP_BASE_URL`, and provider-specific
  `ACE_LITE_EMBEDDING_*` values.
- If a provider needs a token, pass it through the host's secret mechanism or an
  environment variable, not through an `args` entry that shows up in process
  listings.
- Use a read-only or narrowly scoped token when a remote memory/embedding
  provider supports one.
- Do not reuse a personal token for a shared checkout. The MCP server runs with
  the permissions of the user who starts it.

## Network behavior

Core indexing, ranking, and planning use local files. Optional integrations can
leave the machine:

- A remote memory provider receives the queries and notes you send to it.
- A remote embedding provider receives the text it is asked to embed.
- MCP itself is a local stdio process unless you configure a network transport
  and expose it.

Check the environment variables in your MCP config before pointing ACE-Lite at a
private repository. "Local-first" describes the default path, not a guarantee
that every optional provider stays local.

## Reporting a leak

If you find a generated artifact, log, or example containing a secret, do not
paste the secret into an issue. Rotate it first, then report the path and the
command that produced it with the value redacted. See
[`docs/maintainers/README.md`](../maintainers/README.md) for the maintainer
entry point.
