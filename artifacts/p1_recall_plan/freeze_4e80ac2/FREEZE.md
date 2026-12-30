# Freeze: experimental candidate B at 4e80ac2

Status: default-off experimental candidate. Nothing here changes the default
retrieval path, default pool (24) or final top-k (8).

This package exists so the B result at `4e80ac2` can be reproduced and scored without any
of the values below drifting after the fact.

## Contents

| Path | Purpose |
| --- | --- |
| `ace-lite-4e80ac2.tar.gz` | `git archive` of `src/ tests/ pyproject.toml` at commit `4e80ac2` |
| `params.json` | Committed index build, truncation, content-channel and scorer parameters |
| `dev_metrics.json` | Frozen per-case top-8 lists and metrics for baseline / pool96 / B1 / B |
| `score_dev.py` | Scorer that recomputes rank, hit@k, MRR and noise from top-8 lists only |
| `baseline_literals_probe.py` | Proves the off/baseline path never reads the new index `literals` field |
| `baseline_literals_probe_result.json` | Recorded probe output (9/9 queries identical) |
| `MANIFEST.sha256` | SHA-256 of every file above plus the frozen source files |

The package directory and its files are marked read-only (`chmod -R a-w`). If a
verifier needs to change something, copy it out first; do not edit in place.

## Frozen commit and code

- Code commit: `4e80ac2` (frozen source). B itself landed at `3d16d29`
  (parent `bf43a86` is the baseline); `ba44cee` cherry-picked the evidence
  fallback fix `23d476f`, and `4e80ac2` added the addendum test.
- Branch history at freeze time: `bf43a86` -> `3d16d29` -> `2a87f80` (report)
  -> `ba44cee` (evidence fix) -> `4e80ac2` (addendum test).
- `src/` at `4e80ac2` contains everything needed to reproduce the reported
  metrics, including the evidence-fallback correction. Only report and freeze
  files are added after the freeze point.

## Frozen index build

```
PYTHONPATH=src ace-lite index --root . --output context-map/index.json
```

- Frozen B index: 1101 files, 19,711,037 bytes,
  sha256 `1995106b0304d1b6810490e2d9b1c04772db5e4f09d135b12ff533a9f419f646`.
- Baseline `bf43a86` index: 1098 files, 18,635,192 bytes,
  sha256 `bed83b5eb265ea7b6ef8a4735332b09951e6c2c49203e8ac63e6c45bb50b4e05`.
- 903 files carry a `literals` list; the field is additive and the baseline
  reader ignores unknown keys.
- Importing from the wrong environment is the main reproducibility trap: a
  venv with an editable install of another worktree will silently use that
  worktree's `ace_lite`. Always set `PYTHONPATH=src` (or install this worktree
  editable) before indexing or planning.

## Frozen retrieval and channel parameters

See `params.json` for the machine-readable form. Summary:

- candidate pool 24, final top-k 8, selection window 96, shortlist 384
  (shortlist factor 4, minimum 12), content reach factor 4.
- Channel switch `ACE_LITE_PLAN_QUICK_CONTENT_BOOST`, default **false**.
- per term 2.0, per sub-token 0.5, per literal 2.0, literal-pair bonus 0.5,
  cap 6.0, document-frequency cap 0.10, minimum term length 4.
- One weighted position: the bonus is written into the candidate score before
  the 96 -> 24 truncation, and the final re-rank reads that same score. The
  channel never adds itself a second time.
- Literal extraction: at most 64 distinct literals per file, each 3-64
  characters, language-agnostic tree-sitter string node types, 0-2 letter
  prefixes stripped, quotes removed, whitespace collapsed.

The later `test_plan_quick_switch_off_does_not_read_literals_field` test is
outside the frozen tar; it checks the same property as
`baseline_literals_probe.py` on a small repository.

## Frozen scorer

`score_dev.py` reads only a top-8 list per case and the expected paths frozen
in `dev_metrics.json`:

- rank: 1-based position of the first expected path, absent -> 0
- hit@k: any expected path in top-k
- RR: 1/rank, absent -> 0; MRR is the mean over cases
- noise: `1 - |top8 intersect expected| / 8`
- evidence: 2 KiB and 4 KiB file-head windows; covered only when every expected
  line lies inside an emitted window. This is precomputed once and frozen; the
  metric must not be redefined after seeing holdout labels.
- The 1-10 metrics keep two separate quantities: true `anchor_line` bucketed
  1-10, and `window_start_line` bucketed 1-10. Fallback rows have
  `anchor_line == 0` and are counted only in the window-start metric.

## No-label-tuning rule

Regression evaluation must use the frozen scorer and the frozen parameters in
`params.json`. Expected paths, weights, thresholds and the evidence window size
may not be adjusted in response to holdout results; a change invalidates the
freeze and must produce a new commit, new index checksum and a fresh manifest.
The B1 -> B2 decision was made on the 9-case development set only (B1 left
`ace-benchmark-scoring-11` absent, as predicted by the design), before any
holdout was opened.

## Baseline does not read the new field: probe evidence

`baseline_literals_probe.py` runs plan-quick with `content_boost=False` over
the frozen index and over a copy where every `literals` key is removed, then
compares the full result payload (candidate files, rows, scores, diagnostics)
after dropping only timing and index-path fields.

Recorded result (`baseline_literals_probe_result.json`): 897 literal lists
removed, 9/9 queries identical, 0 mismatches. A baseline reader that touched
the field would change a score or an ordering and fail this equality. The
existing unit switch-off test additionally asserts that the off path returns
its candidate list untouched.

## Measured cost at freeze time

Same machine, fresh processes (details and per-case table in `B_REPORT.md`):

| Metric | baseline bf43a86 | B | Ratio / delta |
| --- | --- | --- | --- |
| cold process p50 | 585.8 ms | 1024.5 ms | 1.75x |
| first query p50 | 363.2 ms | 858.2 ms | 2.36x |
| hot query p50 | 154.1 ms | 647.9 ms | 4.20x (acceptance unmet) |
| hot query p95 | 179.8 ms | 675.7 ms | 3.76x |
| process RSS p50 | 117.8 MB | 123.1 MB | +5.3 MB |
| index build median | 2.648 s | 3.173 s | +0.525 s (+19.8%) |
| index size | 18,635,192 B | 19,711,037 B | +5.77% |

The hot-query regression is an open acceptance item, not a pass. See the
performance section of `B_REPORT.md`.
