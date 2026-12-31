# Troubleshooting the First Mile

Four failures account for most first-run reports: the install lands in the wrong
directory, the index contains no files, an MCP client cannot start the server,
or `--skills-dir` points somewhere that does not exist.

The commands below were run on 2026-12-31 in a source checkout on WSL2 (Arch,
Python 3.14.10) with a virtual environment at `.venv`. Paths in the output are
from that run; your paths will differ. Run the commands from the repository root
with the virtual environment activated unless a step says otherwise.

## 0. Establish the basics

```bash
ace-lite --version
ace-lite doctor --root . --output-format table
```

Expected shape (the first line is from `--version`, the rest from `doctor`):

```text
ace-lite, version 0.4.0
Overall Status: OK

Component Checks:
  cache                OK
  git                  OK
  version_sync         OK
  integration          OK
```

`doctor` exiting 0 means the local checks it knows about passed. It does not
prove that an MCP client can connect, and a disabled memory provider is not a
failure.

## 1. `pip install -e .` fails

Typical symptom, from a directory that is not the checkout:

```text
$ cd /tmp/opencode
$ python -m pip install -e .
ERROR: file:///tmp/opencode does not appear to be a Python project:
neither 'setup.py' nor 'pyproject.toml' found.
```

Diagnose:

```bash
pwd
ls pyproject.toml
python -c "import sys; print(sys.executable)"
python -m pip show ace-lite-engine
python -c "import ace_lite; print(ace_lite.__file__)"
```

What the results mean:

- `ERROR: ... does not appear to be a Python project` means the current
  directory is not the checkout root. `cd` to the directory that contains
  `pyproject.toml`, then rerun `pip install -e .`.
- `ls: cannot access 'pyproject.toml'` confirms the same thing: wrong directory.
- `pip show` says `Package(s) not found` after a successful-looking install
  means the install went into a different interpreter. Compare
  `sys.executable` with the Python inside the virtual environment you activated.
- `ModuleNotFoundError: No module named 'ace_lite'` from `python -c ...` means
  the interpreter running the command is not the one that installed the package.
  Activate the environment, or call `.venv/bin/python` explicitly.
- A correct source install shows the checkout path, not a copy under
  `site-packages`:

  ```text
  $ ace-lite --version
  ace-lite, version 0.4.0
  $ python -c "import ace_lite; print(ace_lite.__file__)"
  /path/to/ace-lite/src/ace_lite/__init__.py
  ```

ACE-Lite requires Python 3.10 or newer (`pyproject.toml`). The run above used
3.14.10; older supported versions were not exercised here.

## 2. The index is empty

An empty index is a valid result, not necessarily a crash. Reproduce it with an
empty directory:

```bash
mkdir -p /tmp/ace-empty-repo
ace-lite index --root /tmp/ace-empty-repo --no-progress \
  --output /tmp/ace-empty-index.json
```

Output:

```text
Index refresh: full_build; reason=cache_missing; changed=0; added=0; pruned=0; skipped_oversized=0
{"ok": true, "output": "/tmp/ace-empty-index.json", "file_count": 0,
 "indexing_resilience": null,
 "index_cache": {"cache_hit": false, "mode": "full_build",
                 "changed_files": 0, "reason": "cache_missing"}}
```

`plan-quick` also succeeds on that empty index:

```bash
ace-lite plan-quick --query "where is auth" --root /tmp/ace-empty-repo \
  --top-k 3 --output-json /tmp/ace-empty-plan.json
```

It exits 0 and writes `candidate_files: []`. A zero exit code therefore does
not mean the index found code.

Diagnose:

```bash
python - <<'PY'
import json
idx = json.load(open("/tmp/ace-empty-index.json"))
print("file_count:", idx["file_count"])
print("root_dir:", idx["root_dir"])
print("configured_languages:", idx["configured_languages"])
print("languages_covered:", idx.get("languages_covered"))
PY
```

What the results mean:

- `file_count: 0` with the right `root_dir` means no supported files survived
  the ignore rules or the language filter. Check the file extensions and any
  `.gitignore` / `.aceignore` entries.
- `root_dir` pointing at a parent or a different checkout means `--root` is
  wrong; use an absolute path.
- `configured_languages` missing the language you expected means the language
  profile was narrowed. Pass the languages explicitly or use the default
  profile.
- Files larger than 5 MB are skipped by default. The index payload reports them
  under `skipped_oversized`; `ACE_LITE_INDEX_MAX_FILE_BYTES=0` removes the
  ceiling. This is a size guard, not a security boundary.
- `plan-quick` returning no candidates can also mean the query has no lexical or
  graph overlap with the index. Try a query that uses identifiers from the code.

## 3. The MCP client cannot connect

First check the server process by itself. The raw self-test is a large JSON
document, so print just the fields that matter:

```bash
ace-lite-mcp --self-test | python -c 'import json,sys; d=json.load(sys.stdin); print(d["ok"], d["stdio_session_health"]["status"], d["default_skills_dir"])'
python -m ace_lite.mcp_server --help
command -v ace-lite-mcp
```

Observed output (abridged):

```text
$ ace-lite-mcp --self-test | python -c '...'
True ok /path/to/ace-lite/skills

$ python -m ace_lite.mcp_server --help
usage: ace-lite-mcp [-h] [--transport {stdio,sse,streamable-http}]
                    [--root ROOT] [--skills-dir SKILLS_DIR] [--self-test]
                    [--log-level {DEBUG,INFO,WARNING,ERROR}]

$ command -v ace-lite-mcp
ace-lite-mcp not on PATH
```

The last result was from a shell where the virtual environment was not
activated. In that shell, `ace-lite-mcp` is not visible even though it exists at
`.venv/bin/ace-lite-mcp`. Either activate the environment or use the absolute
interpreter path in the client configuration.

A verified stdio configuration shape:

```json
{
  "mcpServers": {
    "ace-lite": {
      "command": "/absolute/path/to/ace-lite/.venv/bin/python",
      "args": [
        "-m", "ace_lite.mcp_server",
        "--transport", "stdio",
        "--root", "/absolute/path/to/ace-lite",
        "--skills-dir", "/absolute/path/to/ace-lite/skills"
      ]
    }
  }
}
```

Why absolute paths:

- MCP clients often start the server from a different working directory. A
  relative `--root .` then resolves somewhere else, and the client sees an empty
  index or no skills.
- `"command": "python"` resolves to whichever Python the client inherits, which
  may not be the virtual environment where ACE-Lite is installed. Pointing at
  `.venv/bin/python` (`.venv\Scripts\python.exe` on Windows) removes that
  ambiguity.

A successful stdio handshake from a real client looked like this:

```text
server ACE-Lite MCP Server 1.30.0
tools 22
has_ace_health True
```

`1.30.0` is the MCP serverInfo/SDK version reported by the process; the package
version is still `ace-lite 0.4.0` (check `ace-lite --version`). Do not use the
serverInfo string as the package version.

What the results mean:

- `False` or a `stdio` value other than `ok` in the self-test summary means the
  probe process itself failed. Run `python -m ace_lite.mcp_server --help` with
  the same interpreter to see the import error.
- `command -v` prints nothing but `.venv/bin/ace-lite-mcp` exists: the client is
  using a different environment or PATH.
- The server starts in a terminal but the client still shows "failed to
  connect": check the client's command, arguments, and working directory; the
  client may not expand `~` or environment variables in JSON.
- A healthy `stdio` self-test only proves a fresh probe process can start. It
  does not prove an already-running client session is healthy; restart the
  client after changing configuration.

## 4. `--skills-dir` is wrong or missing

A missing skills directory is not an error. It resolves to zero skills, and the
command still exits 0:

```bash
ace-lite skills catalog --root examples/minimal/repo \
  --skills-dir /tmp/does-not-exist-skills
```

Output:

```text
_No skills discovered._
```

A relative `--skills-dir` is easy to get wrong because the two commands do not
resolve it the same way:

- `ace-lite skills catalog` resolves a relative path under `--root`.
- `ace-lite plan` resolves it under the process working directory.

With the small fixture as root, `--skills-dir skills` therefore looks for
`examples/minimal/repo/skills`, which does not exist, even though the checkout
has a top-level `skills/` directory:

```bash
ace-lite skills catalog --root examples/minimal/repo --skills-dir skills
```

```text
_No skills discovered._
```

From the checkout root, `../../../skills` reaches the real directory:

```bash
ace-lite skills catalog --root examples/minimal/repo --skills-dir ../../../skills
```

```text
## ace-dev
## ace-local-development
## cross-agent-bugfix-and-regression
...
```

The plan command shows the other half of the inconsistency. From the checkout
root this finds 12 skills:

```bash
ace-lite plan --query "where is the shutdown middleware" \
  --repo examples-minimal --root examples/minimal/repo \
  --skills-dir skills --output-json /tmp/ace-plan-skills.json >/dev/null
```

Run the plan from a directory other than the checkout root and the same
relative value resolves relative to that directory instead. That is why the
number of skills can change without the command line changing.

An absolute path is stable in both commands and is the recommended form.

A full plan also behaves the same way with a missing directory:

```bash
ace-lite plan --query "where is the shutdown middleware" \
  --repo examples-minimal --root examples/minimal/repo \
  --skills-dir /tmp/does-not-exist-skills \
  --output-json /tmp/ace-plan-no-skills.json >/dev/null

python - <<'PY'
import json
plan = json.load(open("/tmp/ace-plan-no-skills.json"))
skills = plan.get("skills") or {}
print("available_count:", skills.get("available_count", 0))
print("routed_count:", skills.get("routed_count", 0))
print("selected:", skills.get("selected", []))
PY
```

Observed:

```text
available_count: 0
routed_count: 0
selected: []
```

What the results mean:

- `_No skills discovered._` means the directory does not exist, is empty, or has
  no recognized skill manifests. Check the path spelling, then check which base
  the command uses for a relative path (`--root` for `skills catalog`, the
  process working directory for `plan`). Use an absolute path to avoid guessing.
- `available_count: 0` in a plan means no skills were available to route. The
  plan can still produce source-plan steps and candidate chunks; skills are an
  optional layer. `available_count: 12` with `routed_count: 0` only means no
  manifest matched this query; it is not an error.
- If the default `skills/` directory works but your custom path does not, pass an
  absolute path. Relative paths are the most common source of this failure.
- Do not treat an empty skill list as permission to skip validation. The plan's
  constraints and tests come from the source-plan stage, not from skills.

## Still stuck

Collect these before opening an issue:

```bash
ace-lite --version
python -c "import sys; print(sys.version); print(sys.executable)"
ace-lite doctor --root . --output-format json
ace-lite-mcp --self-test
```

Include the exact command, the full error text, and whether the shell had the
virtual environment activated. Remove tokens, internal hostnames, and private
repository paths from logs before posting them.
