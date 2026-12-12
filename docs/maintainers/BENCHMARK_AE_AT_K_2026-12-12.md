# T9：新增 `AE@k`，让 benchmark 重新具备区分度

2026-12-12 · 起点 `332e580` · 落实 [NEXT-STEPS 审校](NEXT_STEPS_AUDIT_2026-12-12.md) §5.1 的首项

**`recall_at_k` 只要任意一个 expected key 命中就给 1.0，在这套 case 上饱和到 17/17，无法检测回归。新增 `AE@k`（全部证据找齐）后，同一窗口下能稳定区分「只命中一个」与「全部命中」。纯加法，不改旧字段。**

## 1. 问题

`case_evaluation_matching.py` 的旧逻辑：

```python
recall_hit = 1.0 if expected and expected_hits else 0.0
```

`expected_hits` 是「任一 key 命中」的非空判定，所以：

- 20 个 case 只要每个都中一个 key，`recall_at_k` 就是 1.0
- 一个 case 从「全部证据到齐」退化成「只到一个」，指标纹丝不动

这正是审校 D2 判定的核心缺陷，也是为什么此前所有检索实验只能靠自建门禁（`artifacts/doc_retrieval_replay/`）裁决、无法进正式 benchmark 的原因。

## 2. 改法

`AE@k` = 所有 `expected` key 都在同一个 top-k 窗口内出现。

```python
ae_at_k = 1.0 if expected and len(expected_hits) == len(expected) else 0.0
missing_expected_keys = [key for key in expected if key not in set(expected_hits)]
```

`missing_expected_keys` 一并输出——只看 `ae_at_k=0.0` 无法知道缺了哪条证据，而这是修复回归时的第一手信息。

**保留 `recall_hit` 不动。** 替换会让历史报告不可比；加法则两边都能读。

## 3. 接线（五处）

| 文件 | 改动 |
| --- | --- |
| `case_evaluation_matching.py` | 计算 `ae_at_k`、`missing_expected_keys` |
| `case_evaluation_row.py` | 两个新参数**带默认值**放在签名末尾，输出到行 |
| `case_evaluation_payload_support.py` | `ROW_ARGUMENT_NAMES` 加入两个名字（白名单驱动传参） |
| `summaries.py` | `aggregate_metrics` 求均值，输出 `ae_at_k` |
| `report_metrics.py` | `METRIC_ORDER` 加入 `ae_at_k`（零值表由 `ALL_METRIC_ORDER` 自动覆盖） |

**默认值这一步是必需的，不是可选。** 第一版把两个参数写成必填，`test_benchmark_case_evaluation_row.py` 立刻 4 个用例 `TypeError: missing 2 required keyword-only arguments`——现有调用方全部阵亡。`AE@k` 是增量测量，未迁移的调用方报 `0.0 / []` 即可。

## 4. 验证

### 区分度（决定性）

```text
top_candidates=[src/validation.py], expected=["validation","nonexistent_key"]
  recall_hit = 1.0     ← 饱和
  ae_at_k    = 0.0     ← 报出来了
  missing_expected_keys = ["nonexistent_key"]
```

聚合层面：

```text
rows = [{recall_hit:1.0, ae_at_k:0.0}, {recall_hit:1.0, ae_at_k:1.0}]
recall_at_k = 1.0    ae_at_k = 0.5
```

### 红绿

回滚 `case_evaluation_matching.py` 后，新增 4 个用例全部失败（`KeyError: 'missing_expected_keys'`）；恢复后 7 passed。

### 门

| 项 | 结果 |
| --- | --- |
| 定向（matching / metrics / row / payload / seam） | 18 passed |
| 全量 | **3037 passed / 5 skipped** |
| 旧字段行为 | 未变（`recall_hit` 逻辑一字未动） |

## 5. 用途（下游）

这是 T8（词项回灌）、T10（DPP）能被验收的前提：那两条改动都是「让更多证据进窗」，而唯一能量出「进没进齐」的指标就是 `AE@k`。没有它，两条改动只能用审校 D2 已判定为坏的尺子验收。

## 6. 边界

- `AE@k` 复用的是同一套 `expected_keys` 词法匹配，所以它修的是**饱和**，不是**真值质量**。`expected_keys` 是人工关键词、会奖励词法匹配这个问题（D2 第二条）仍然存在，需要 T4（PR changed-files 作真值）才能解决。
- 本仓库当前 20 个 case 的 `expected` 多是单 key，`AE@k` 对它们的实测值会接近 `recall_at_k`；区分度主要体现在多 key case 与后续新增 case 上。
