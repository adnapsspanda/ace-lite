# What Top-k Saves in Tokens (One Local Measurement)

This page answers a narrow question: when ACE-Lite returns a set of source
chunks, how much text is that compared with reading whole files? It is token
accounting on one machine, not a retrieval benchmark and not a leaderboard.

Measurement date: 2026-12-31. Repository: this checkout. Tokenizer:
`tiktoken` 0.14.0 with the `cl100k_base` encoding. The plan is restricted to
Python files so the comparison is source text, not documentation.

## Result

Query: `where is the benchmark recall threshold applied`.

| What goes into the context | Files | Tokens |
| --- | ---: | ---: |
| Every line of the 8 files the plan selected | 8 | 97,757 |
| The 22 chunks the plan actually selected | 22 | 13,879 |
| Every Python file under `src/ace_lite` | 440 | 1,098,211 |

The selected chunks are about **7.0x smaller** than reading those eight files
whole, and about **79x smaller** than dumping all Python under `src/ace_lite`.
The second comparison is a scale check, not advice: no one should read all 440
files, and the plan does not claim to cover them.

On the tiny `examples/minimal` fixture the ratio is only about 1.4x (127 tokens
for two whole files vs 94 tokens for two chunks). Small files have little
irrelevant text to remove, so the saving is mostly metadata overhead there.

## Reproduce it

Run from the repository root with the virtual environment active:

```bash
PLAN=/tmp/ace-token-plan.json
ace-lite plan \
  --query "where is the benchmark recall threshold applied" \
  --repo ace-lite-engine \
  --root . \
  --skills-dir skills \
  --languages python \
  --output-json "$PLAN" >/dev/null

python - "$PLAN" . <<'PY'
import json
import sys
from pathlib import Path

import tiktoken

plan = json.loads(Path(sys.argv[1]).read_text())
root = Path(sys.argv[2])
chunks = plan["source_plan"]["candidate_chunks"]
paths = list(dict.fromkeys(c["path"] for c in chunks))

full = "".join(f"# {p}\n{(root / p).read_text()}\n" for p in paths)
slices = ""
for c in chunks:
    lines = (root / c["path"]).read_text().splitlines()
    slices += f"# {c['path']}:{c['lineno']}-{c['end_lineno']}\n"
    slices += "\n".join(lines[c["lineno"] - 1:c["end_lineno"]]) + "\n\n"

enc = tiktoken.get_encoding("cl100k_base")
full_tokens = len(enc.encode(full))
slice_tokens = len(enc.encode(slices))
print(f"candidate_files={len(paths)} chunks={len(chunks)}")
print(f"full_file_tokens={full_tokens} "
      f"chunk_slice_tokens={slice_tokens} "
      f"ratio={full_tokens / slice_tokens:.1f}x")
PY
```

Observed output:

```text
candidate_files=8 chunks=22
full_file_tokens=97757 chunk_slice_tokens=13879 ratio=7.0x
```

For the repository-wide baseline, count the Python files under `src/ace_lite`:

```bash
python - <<'PY'
from pathlib import Path

import tiktoken

text = "\n".join(
    p.read_text(encoding="utf-8", errors="replace")
    for p in sorted(Path("src/ace_lite").rglob("*.py"))
)
print("python_files=", len(list(Path("src/ace_lite").rglob("*.py"))))
print("tokens=", len(tiktoken.get_encoding("cl100k_base").encode(text)))
PY
```

Observed output:

```text
python_files= 440
tokens= 1098211
```

## What the numbers do and do not say

- They count source text. They do not count the JSON envelope, MCP framing, or
  the model's own prompt and output tokens.
- `cl100k_base` is an approximation. Another model's tokenizer will produce
  different absolute counts; the order of magnitude is the point.
- Reading whole selected files is a real baseline for an agent that opens the
  files it was given. It is not the same as reading the entire repository.
- A smaller context is not automatically a better answer. The plan can miss a
  relevant chunk; the saving is only useful when the selected evidence is
  sufficient for the task.
- Do not quote these numbers as a benchmark result. If you need retrieval
  quality, run the benchmark procedure in
  [`docs/guides/BENCHMARK.md`](../guides/BENCHMARK.md) and report it with its
  caveats.
