# Freeze: experimental candidate B at 4e80ac2

Status: default-off experimental candidate. Nothing here changes the default
retrieval path, default pool (24) or final top-k (8).

This package exists so the B result at `4e80ac2` can be reproduced and scored without any
of the values below drifting after the fact.

## Contents

| Path | Purpose |
| --- | --- |
| `params.json` | Committed index build, truncation, content-channel and scorer parameters |
| `dev_metrics.json` | Frozen per-case top-8 lists and metrics for baseline / pool96 / B1 / B |
| `score_dev.py` | Scorer that recomputes rank, hit@k, MRR and noise from top-8 lists only |
| `baseline_literals_probe.py` | Proves the off/baseline path never reads the new index `literals` field |
| `baseline_literals_probe_result.json` | Recorded probe output (9/9 queries identical) |
| `MANIFEST.sha256` | SHA-256 of every file above plus the frozen source files |

`MANIFEST.sha256` also pins `scripts/rebuild_freeze_4e80ac2.sh` and this file.
Every entry records the bytes at `4e80ac2`, not at the current HEAD, so
`sha256sum -c` reports `src/`, the script and `FREEZE.md` as changed once the
branch moves on; check those lines against a checkout of `4e80ac2` instead.

The package directory and its files are marked read-only (`chmod -R a-w`). If a
verifier needs to change something, copy it out first; do not edit in place.

The frozen source snapshot is no longer committed as a tarball. It is rebuilt on
demand from git history; see "Rebuilding the frozen source archive" below.

## Rebuilding the frozen source archive

`ace-lite-4e80ac2.tar.gz` used to sit in this directory. It was a plain
`git archive` of commit `4e80ac2` restricted to `src tests pyproject.toml`, so it
is removed from the tree and rebuilt instead:

```sh
scripts/rebuild_freeze_4e80ac2.sh --check
# or, explicitly, the command the script runs:
git archive --format=tar.gz --prefix=ace-lite-4e80ac2/ \
    4e80ac27e5e435bbcdba5659fa03876613a1a4c4 src tests pyproject.toml \
  > ace-lite-4e80ac2.tar.gz
sha256sum ace-lite-4e80ac2.tar.gz
# 957ab32d24b10dc9f07fa280459123e554b8abcb42779850f50505ff12c4073d
```

Expected properties of a correct rebuild:

- sha256 `957ab32d24b10dc9f07fa280459123e554b8abcb42779850f50505ff12c4073d`
  (1,492,319 bytes; 918 tar entries, 880 files);
- pax global header comment `4e80ac2...`, git's own commit stamp;
- gzip at git's default level (6), no `export-ignore` rules involved.

`scripts/rebuild_freeze_4e80ac2.sh --check` exits 0 only when the rebuilt bytes
match that checksum. Exit 1 means the rebuild drifted or could not be performed;
the script also runs as the `freeze_rebuild` step of
`scripts/run_quality_gate.py` and as a step of the `test` job in
`.github/workflows/ci.yml`.

**A skipped check is never a pass.** If commit `4e80ac2` is missing and cannot
be fetched, the script exits 1 (failure) by default. Only the explicit opt-in
flag `--allow-skip-missing-commit` turns that into a skip: the script then
prints exactly one searchable line

```text
SKIPPED: pinned commit 4e80ac2 not present (fetch unavailable)
```

and exits 3. The gate keeps the strict default; with its own opt-in flag
(`scripts/run_quality_gate.py --allow-skip-missing-freeze-commit`, or
`--allow-skip-missing-freeze-commit` passed to the gate run) a skipped step is
recorded as `"status": "skipped"` with that `SKIPPED:` line in `summary.json`
and rendered as `SKIP` plus a "Skipped Checks (not verified)" section in
`report.md`. Exit codes are therefore: 0 verified, 1 failed, 2 usage error,
3 skipped (opt-in only).

**Shallow clones.** The check needs commit `4e80ac2` in the local object store.
A default CI checkout (depth 1) does not have it, so the script accepts
`--fetch`, which fetches tag `freeze/p1-recall-4e80ac2` from `origin` when the
commit is missing; the gate and the `test` job pass `--fetch` and nothing else,
so a clone that still cannot reach the commit fails the check instead of
silently skipping it. Without `--fetch` the script exits 1 with the exact
`git fetch origin tag freeze/p1-recall-4e80ac2` hint. In a raw shallow clone `tests/e2e/test_rebuild_freeze_archive_script.py`
skips its positive case for the same reason, leaving the CI/release gate as the
authority.

**zlib degradation rule.** gzip output depends on the zlib deflate
implementation, so a different toolchain can produce different bytes from an
identical payload. In that case the script prints the reason and falls back to
content equivalence: per-entry sha256 of every file against the git tree at
`4e80ac2`, plus a normalized tar hash
(`tar --sort=name --mtime=@0 --owner=0 --group=0 --numeric-owner --format=gnu`)
that must equal `ea2d88c66b68370955dfbbe692b83e47f9f858319b495c774ac176a5adddac43`.
Byte equality is level 1; content equality is level 2; anything else fails.

**Reachability requirement.** Rebuilding needs commit `4e80ac2` to stay
reachable in the repository. Commit `4e80ac2` must remain reachable; if branch
cleanup ever puts it at risk, pin it with the tag `freeze/p1-recall-4e80ac2`
instead of trusting branch topology.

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

## 行尾冻结与豁免

以下 3 个文件的行尾（CRLF）是被 `MANIFEST.sha256` 的 sha256 现值钉死的输入，
不是风格选择：

- `src/ace_lite/plan_quick.py`
- `src/ace_lite/parsers/treesitter_engine.py`
- `pyproject.toml`

它们不得被任何 renormalize / 行尾统一提交改写。若要改变其行尾，必须重建
MANIFEST **并出新的冻结提交**（旧冻结仍以 tag `freeze/p1-recall-4e80ac2` 指向
`4e80ac2` 为准）。它们在 `.gitattributes` 中标为 `-text`，仓库的
`scripts/check_line_endings.py`（CI `quality` job 与 `scripts/run_quality_gate.py`
的 `line_endings` 步骤）有专门断言 C 防止被 renormalize；行尾策略与检查说明
见 `.github/workflows/ci.yml` 的 `Line ending policy` 步骤与 PR 描述中的 PLAN §3.C。

**基线漂移说明（aadf719）**：冻结提交 `4e80ac2` 之后的功能提交合法改写了
`pyproject.toml`（mypy 版本锁定与 typecheck 配置），因此 `4e80ac2` 的 MANIFEST
现值 `7774b82e77691e1cfa9d728a7c77ce70dc0459b30ceeb9bffcfd8dc880501d6b` 不再
覆盖当前 `pyproject.toml`；本基线以现行 CRLF 哈希
`3f04f0acd8a124591d759292ac374dfcc3346d3ec2483969c33f3be4020b3d22` 为锚，MANIFEST
本身不改。另两个豁免文件仍直接取 MANIFEST 现值。
