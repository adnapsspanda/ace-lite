# Benchmark: How to Run It and How to Read It

**This is an internal regression signal, not a leaderboard.** The cases encode
expectations about this repository and this engine. They are useful for noticing
that a change moved retrieval quality in the wrong direction; they are not a
comparison with other tools and not evidence of general retrieval quality.

## What the benchmark does

`ace-lite benchmark run` executes the YAML cases in
`benchmark/cases/ace_lite_engine.yaml`, runs the configured retrieval/planning
path for each one, and scores the result against the case's expected evidence.
It writes `results.json`, `summary.json`, and `report.md` under `--output`.

The report exposes metrics such as `recall_at_k`, `precision_at_k`, `ae_at_k`,
`mrr`, `noise_rate`, and latency. Read them as a set: recall can look perfect
while precision is low, and latency includes index/cache state.

## Reproduce a run

Run from the repository root with the virtual environment active:

```bash
ace-lite benchmark run \
  --cases benchmark/cases/ace_lite_engine.yaml \
  --repo ace-lite-engine \
  --root . \
  --warmup-runs 0 \
  --no-include-plans \
  --no-include-case-details \
  --output /tmp/ace-bench

ace-lite benchmark report --input /tmp/ace-bench/results.json
```

Observed output shape (the timestamps and numbers depend on the checkout):

```text
{"results_json": "/tmp/ace-bench/results.json",
 "report_md": "/tmp/ace-bench/report.md",
 "summary_json": "/tmp/ace-bench/summary.json"}
/tmp/ace-bench/report.md
```

The report header records the inputs that matter:

```text
- Generated: 2026-12-31T07:23:42.069417+00:00
- Repo: ace-lite-engine
- Case count: 17
- Include plans: false
- Include case details: false
```

Use `--include-case-details` when a case fails and you need the per-case
evidence. Use `--warmup-runs 1` (or more) only when you are measuring latency;
the first run pays index and cache construction costs.

## Recorded results, with sources

These are the only numbers this page quotes. They come from the repository's
release notes, not from a new run.

From `docs/releases/v0.4.0.md` (release date 2026-12-14), single-repo benchmark
on `benchmark/cases/ace_lite_engine.yaml`, 17 cases, `regressed=False`:

| Metric | Value |
| --- | ---: |
| `recall_at_k` | 1.0 |
| `ae_at_k` | 0.824 |
| `precision_at_k` | 0.265 |
| `mrr` | 0.313 |

The same note calls the saturated recall and low precision the known limitation
of this case set. Do not present 1.0 recall as proof that retrieval finds
everything; it means this case set no longer discriminates on that metric.

From lane reruns recorded in the same file on 2026-12-15:

- Concept lane, 12 cases: `precision_at_k=0.583`, `noise_rate=0.417`,
  `chunk_hit_at_k=1.0`, `latency_p95_ms=262.3`.
- Commit `8fe08a9` later lifted concept precision from `0.583` to `0.833`.
- Validation-rich lane, 7 cases: `latency_p95_ms=20251.3` on a cold run and
  `81.7` after a warm index build. The difference is index/cache state, not a
  retrieval-quality improvement.

When quoting any of these, include the source file and date. Do not mix lane
metrics with the 17-case single-repo run; they use different case sets.

## Rules for reporting a benchmark

1. Record the commit (`git rev-parse HEAD`), the Python version, the case file,
   and whether the run was warm or cold.
2. Report the report header and the metrics together. A metric without its case
   count is not reproducible.
3. Compare only runs with the same case set. Adding or editing cases changes the
   meaning of every aggregate.
4. Do not rank ACE-Lite against another tool from these numbers. The cases and
   thresholds were built for this engine.
5. Delete the claim if you cannot link the command and the report.

For the maintainer-facing matrix and regression-gate procedure, see
[`docs/maintainers/BENCHMARKING.md`](../maintainers/BENCHMARKING.md).
