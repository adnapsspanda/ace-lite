# Minimal end-to-end example

This example is small enough to read in one sitting: a toy repo, one question,
one retrieval run, and a readable evidence list.

## What is here

```text
examples/minimal/
├── repo/
│   └── app/
│       ├── __init__.py
│       ├── allowlist.py    # defines the allowlist rule
│       └── shutdown.py     # imports and enforces the rule
├── print_evidence.py       # reads a plan-quick JSON payload
└── run.sh                  # index -> retrieve -> print evidence
```

## Run it

From the repository root, with the same Python environment used for
`pip install -e .`:

```bash
bash examples/minimal/run.sh
```

`run.sh` uses `ace-lite` from `PATH`. If the console script is not on `PATH`, set
`ACE_LITE_BIN` to its absolute path and `PYTHON` to the matching interpreter:

```bash
ACE_LITE_BIN=/path/to/.venv/bin/ace-lite \
PYTHON=/path/to/.venv/bin/python \
bash examples/minimal/run.sh
```

Expected output (paths and ordering are stable for this fixture):

```text
Index refresh: full_build; reason=cache_missing; changed=0; added=0; pruned=0; skipped_oversized=0
{"ok": true, "output": ".../examples/minimal/repo/context-map/index.json", "file_count": 3, "indexing_resilience": null, "index_cache": {"cache_hit": false, "mode": "full_build", "changed_files": 0, "reason": "cache_missing"}}
query: where is the withdrawal allowlist enforced
candidates: 2
  1. app/allowlist.py  [runtime_core]  picked_because=lexical match
  2. app/shutdown.py  [runtime_core]  picked_because=fused score
```

The example writes `repo/context-map/` while it runs and deletes it on exit, so
it leaves the checkout clean.

## What this shows

The query never names a file. ACE-Lite indexed the toy repo, ranked the file that
defines `is_withdrawal_allowed` first (lexical match), and put the caller that
enforces it second (fused score). That ranked pair is the evidence a coding
agent would receive before editing, instead of the whole repository.

## Reading the output

- `candidate_files` is the ordered shortlist. Open these first.
- `candidate_details[].role` is the role the index assigned (`runtime_core`,
  `test`, `docs`, ...).
- `candidate_details[].picked_because` is the ranking explanation
  (`lexical match`, `fused score`, ...).
- `plan-quick` stops at the shortlist. For validation tests, constraints, and
  chunk-level evidence, run the full planner:

```bash
ace-lite plan \
  --query "where is the withdrawal allowlist enforced" \
  --repo minimal-example \
  --root examples/minimal/repo \
  --skills-dir skills
```

The full planner may leave `examples/minimal/repo/context-map/` behind; remove
that directory when you are done.
