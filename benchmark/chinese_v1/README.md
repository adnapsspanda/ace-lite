# ACE-Lite 中文检索基准 v1

Chinese-first retrieval benchmark, frozen so Chinese defects are measured by a
number instead of by user reports.

The frozen English benchmark (`benchmark/cases/*.yaml`) contains no Chinese
query, which is how the Chinese locator / concept / doc-sync defects survived
every gate. This benchmark is its own case set and its own runner.

## Layout

```
benchmark/chinese_v1/
  cases.yaml        40 graded cases, 8 classes x 5
  fixture_repo/     small Chinese-annotated source tree (tracked)
  baseline.json     frozen per-class metrics (checked in)
scripts/run_chinese_benchmark.py
```

## Classes

| class | n | what it measures | target |
|---|---|---|---|
| `exact_symbol_zh` | 5 | Chinese question naming an English symbol | Hit@1 >= 0.95 |
| `zh_with_comment` | 5 | Chinese concept that exists only in Chinese comments | Hit@8 >= 0.90 |
| `zh_with_bilingual` | 5 | Chinese concept with a bilingual doc/term source | Hit@8 >= 0.90 |
| `zh_english_only` | 5 | Chinese concept, English-only code (no lexical bridge exists) | report only (no pass line) |
| `intent_ambiguous` | 5 | docs-vs-code intent ambiguity | route correctness |
| `multi_file_relation` | 5 | multi-file / call-location questions | Hit@8 >= 0.90 |
| `no_answer` | 5 | repo has no corresponding implementation | no false locate |
| `english_control` | 5 | English queries (control, unchanged baseline) | Hit@8 >= 0.95 |

`zh_english_only` is reported separately and never folded into the pass rate:
widening a vocabulary list until that class passes would pin the answer into
ACE-Lite itself.

## Reproduce

```
python scripts/run_chinese_benchmark.py --root benchmark/chinese_v1/fixture_repo \
  --cases benchmark/chinese_v1/cases.yaml \
  --output artifacts/benchmark/chinese_v1/summary.json
```

The runner exits non-zero when a per-class metric falls below its frozen
baseline in `baseline.json`.
