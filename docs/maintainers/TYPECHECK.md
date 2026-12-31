# Type checking (`mypy`)

The blocking type check in `scripts/run_quality_gate.py` is exactly one command,
run from the repository root, with no arguments:

```bash
python -m mypy          # CI and the quality gate
make typecheck          # same command, plus a version guard (local use)
```

`python -m mypy` with no argument is not shorthand. The file set comes from
`pyproject.toml` (`files = ["src/ace_lite"]`) and every other setting that makes
the result meaningful comes from the same table. Both only apply when mypy
discovers `pyproject.toml` from the invocation directory.

## Why the working directory is the entire argument

mypy reads `pyproject.toml` by looking upward from the directory you invoke it
in. Change the directory and it keeps the same source-but different
configuration, or silently falls back to its defaults:

| Invocation | Configuration actually used | Result |
| --- | --- | --- |
| repo root: `python -m mypy` | `[tool.mypy]` in `pyproject.toml` | `Success: no issues found in 440 source files` |
| repo subdir: `cd src/ace_lite && python -m mypy` | `pyproject.toml`, but `files = ["src/ace_lite"]` no longer resolves from there | `src/ace_lite: error: Cannot read file: No such file or directory` / `Found 1 error in 1 file (errors prevented further checking)` - **zero files checked** |
| outside the repo: `cd /tmp && python -m mypy /abs/path/to/repo/src/ace_lite` | no `pyproject.toml` found; mypy defaults | 44 errors (`43 import-not-found` + `1 import-untyped`) on the machine this was measured on; 54 errors on a `mypy`-only virtualenv (`43` + `11`) |

Measured 2026-12-31 with mypy 2.5.0 and the `dev` extra installed.

Two follow-ups on that last row, because they are the trap people fall into:

- `--ignore-missing-imports` turns the outside-the-repo run green
  (`Success: no issues found in 440 source files`). That is a false green: every
  reported error there is a third-party import that the interpreter simply does
  not have installed, not a defect in this repository.
- Passing `--config-file /abs/path/to/repo/pyproject.toml` also returns
  `Success: no issues found in 440 source files` - which proves the outside-the-repo
  error count was never about the code.

The count itself is not stable: it floats with whichever unstubbed packages the
running interpreter happens to have (44 vs 54 above). A number that depends on
the machine is not a repository result. **An absolute path from outside the
repository is a different configuration, so its conclusion is invalid**, and
quoting one is how the repository acquired a folklore list of "pre-existing
errors" that do not exist at the root.

One more environment detail, because it doubles as a trap when re-checking the
claims above: the mypy build used for this measurement ignores a `*.toml` file
passed to `--config-file` (INI/CFG files work; `pyproject.toml` only works with
auto-discovery). Build an INI equivalent if you want to reproduce the
"configuration variant" numbers below.

## Which of the two bad invocations is the dangerous one

The outside-the-repo run is the loud one, and the loud one is not the problem.
The subdirectory run is the one to fear:

- `cd src/ace_lite && python -m mypy` still finds `pyproject.toml` and still
  honours `files = ["src/ace_lite"]`, but that path is resolved against the
  current directory, so the repository root's own `src/ace_lite` is not what it
  resolves to. mypy reports
  `src/ace_lite: error: Cannot read file: No such file or directory` and
  `Found 1 error in 1 file (errors prevented further checking)`. It exits
  non-zero, so it does not advertise itself as success - but the substantive
  point is what it checked: **zero files**. Any passing subset of it, or any
  wrapper that treats that one error as unrelated noise, is a green with nothing
  behind it.
- `cd /tmp && python -m mypy /abs/path/to/repo/src/ace_lite` at least reports
  44 real-looking errors. It is wrong - the configuration was swapped for mypy's
  defaults and most of the count is uninstalled third-party stubs - but it is
  visibly red, so nobody quotes it as a pass.

所以：**看着像绿的零覆盖，比明着红的 44 条更危险**。A run that checks nothing
but exits clean (or whose single "file not found" error gets waved through) is
indistinguishable from a healthy run in any dashboard that only looks at the
color, and it can hide a regression for as long as nobody reads the file count.
The 44-error run cannot hide anything: it fails loudly, and its failure invites
exactly the investigation that exposes the wrong configuration.

Hence the one hard rule, and the reason `make typecheck` pins the working
directory instead of trusting the caller: run `python -m mypy` or
`make typecheck` from the repository root, and check the `440 source files` line
in the output, not just the color.

## What the configuration hides

`[tool.mypy]` sets `follow_imports = "skip"` and `ignore_missing_imports = true`.
Between them, every imported module is treated as `Any`, so errors that live in a
module reached through an import are never reported:

- `ignore_missing_imports = true` silences imports that have no stubs.
- `follow_imports = "skip"` is the stronger of the two: it makes imported typed
  modules (`click`, `ace_lite.*`) `Any` as well, so wrong-argument and
  incompatible-override errors inside their users disappear too.

The equivalent view - same `pyproject.toml`, only `follow_imports` back to
`normal` - shows what that costs. Measured at commit `baafa76` and after PR
"fix the three real mypy errors":

| View | Before the fix | After the fix |
| --- | --- | --- |
| `follow_imports = normal`, `ignore_missing_imports = true` | `Found 3 errors in 2 files` | `Success: no issues found in 440 source files` |
| `follow_imports = normal`, `ignore_missing_imports = false` | `Found 7 errors in 5 files` | `Found 4 errors in 3 files` |

The 3 errors (an incompatible `RepomapConfig`/`RepoMapConfig` field override in
`src/ace_lite/config_models.py`, and two `click.BadParameter(param="...")` calls
in `src/ace_lite/cli_app/commands/plan_quick.py`) are now fixed. The remaining 4
in the second row are the optional imports described below, not defects.

## Optional and diagnostic imports are exempted by name

`orjson` and `psutil` are imported in exactly three places -
`src/ace_lite/codec.py:110`, `src/ace_lite/performance_benchmark.py:310` and
`:383` - always inside `try/except ImportError`, always on a benchmark,
diagnostic, or optional codec path, and they are deliberately not declared in
`dependencies` or `optional-dependencies`. They get a per-module override:

```toml
[[tool.mypy.overrides]]
module = ["orjson", "psutil"]
ignore_missing_imports = true
```

This is a named exemption for two optional dependencies, not a global allow-list,
and the tree-wide `ignore_missing_imports` stays untouched. With the override in
place, `follow_imports = normal` + `ignore_missing_imports = false` reports one
error instead of four (`src/ace_lite/embeddings_providers.py:52`, the declared
`local-ai` extra `sentence-transformers`). Removing the override brings back
exactly the three `orjson`/`psutil` errors.

Adding a module to that list needs the same justification: optional or
diagnostic, never on a main runtime path, and never a declared runtime
dependency. If a module deserves a runtime dependency, declare it instead.

## The checker version is pinned

`mypy` is pinned in the `dev` extra as `mypy>=2.5.0,<2.6`, the release CI
resolves. A different mypy can add or drop errors on a tree that has not
changed, which makes a local result incomparable with CI.

`make typecheck` therefore runs `scripts/check_mypy_version.py` before touching
the tree. It reads the pin from the same place a maintainer installs it from
(`[project.optional-dependencies].dev`) so the pin has a single source of truth,
and it aborts with a non-zero exit before mypy runs when the installed version
does not match:

```
$ make typecheck
bash scripts/typecheck.sh
typecheck: refusing to run - local mypy does not match the pinned version
  pinned  mypy 2.5.0   (pyproject.toml [project.optional-dependencies].dev: mypy>=2.5.0,<2.6)
  local   mypy 1.18.2
  fix     python -m pip install -e '.[dev]'
make: *** [Makefile:21: typecheck] Error 1
```

`make typecheck` also accepts extra mypy arguments (`make typecheck` forwards
them), and `PYTHON=/path/to/python make typecheck` selects the interpreter.

## Scope outside of CI: a recorded baseline, not a gate

The gate type-checks `src/ace_lite` only. The other trees are measured but do not
block:

| Tree | Baseline | Top error codes |
| --- | --- | --- |
| `scripts/` | 126 errors in 18 files | `union-attr` 65, `attr-defined` 20, `arg-type` 18, `no-any-return` 14, `assignment` 4 |
| `tests/` | 229 errors in 66 files | - |

These are recorded here so an incremental tightening can show movement, not
enforced in CI. Do not add either tree to the blocking gate without a plan to
reach zero, and do not read the numbers above as a defect count: `tests/` and
`scripts/` are written in the same `follow_imports = "skip"` configuration the
blocking check uses.
