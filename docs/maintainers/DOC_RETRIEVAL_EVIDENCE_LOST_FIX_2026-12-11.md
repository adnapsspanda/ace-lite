# EVIDENCE_LOST 修好了：doc-self 配额默认值截断了第 4 份文档

2026-12-11 · 起点 `2c8dcc1`（MANAGER 中断处）· 承接 `probe_evidence_to_file` 的 `EVIDENCE_LOST` 单例

**文档通道已经找到正确答案（evidence 第 4 名），但注入配额只给 3 个名额，于是它被截掉了。** 修好后该案例从 `EVIDENCE_LOST` 变成 `DELIVERED files#5`，`para_neither 4→3`，零回退。

## 1. 起点：一个被 `neither` 标签掩盖的案例

MANAGER 拆开 `recall → deliver` 后留下了唯一一个 `EVIDENCE_LOST`：

```text
v2-tool-execution-flow [B]   EVIDENCE_LOST   evidence#4   not-in-files
问句：how does a tool call get validated, approved and executed
目标：docs/dsh-rust-architecture-v2.md
```

四态计数 `RECALL_MISS 7 / EVIDENCE_LOST 1`。这是**唯一一个「已经召回却投递失败」**的样本，性质上与 7 个「没召回」不同，所以值得单独查。

## 2. 根因：归一化后排名第 4，配额是 3

真实管线（只读 `docs.evidence` 与 `prior_applied`，不自建排序）的关键数据：

```text
docs.hints.doc_path_scores（归一化后）:
  1. docs/archive/snapshots/month1-release-notes.md      1.0
  2. docs/archive/snapshots/preview-delivery.md          0.49804
  3. docs/archive/snapshots/FINAL-DELIVERY.md            0.310027
  4. docs/dsh-rust-architecture-v2.md                    0.20955   ← 目标
  5. docs/h17-mcp-resources.md                           0.164151
  ...

prior_applied:
  docs_expand_candidates: true
  docs_expand_limit: 3
  docs_self_injected_candidate_count: 3     ← 只注入 3 份
```

而 `priors.py` 里 doc-self 的配额是：

```python
docs_self_limit = max(0, int(policy.get("docs_self_expand_limit", docs_expand_limit) or 0))
```

**`doc_intent` 策略从未设置 `docs_self_expand_limit`，于是回落到 `docs_expand_limit = 3`，第 4 名被截断。**

源码注释本身写明了这个默认值是「刻意相等」的，理由是「加宽会灌满窗口（实测 5 份文档挤掉 profile.rs / manager.rs / assembly.rs）」。这个顾虑对**加宽到 5+** 成立，但它把「第 4 名是否该进」也一起牺牲掉了。

## 3. 修复：`docs_self_expand_limit = 4`

只加一行：

```python
"docs_self_expand_limit": 4,
```

**选 4 而不是更大的值**，理由有三：

1. 第 4 名正是被截断的那一份，4 刚好覆盖；
2. 源码注释记录的「5 份文档挤掉代码文件」是实测结论，5 及以上不碰；
3. 最小改动，改动面可解释。

## 4. 效果

### 4.1 那个案例被救回

```text
修复前:  v2-tool-execution-flow [B]  EVIDENCE_LOST  evidence#4  not-in-files
修复后:  v2-tool-execution-flow [B]  DELIVERED       evidence#4  files#5

四态计数:  RECALL_MISS 7 / DELIVERED 1   （原 RECALL_MISS 7 / EVIDENCE_LOST 1）
```

### 4.2 门禁四模式全绿，`para_neither` 下降

```text
refs     file=18/20  section=4/10  symbol=2/9  answer=4/10  mrr=0.466726
snippet  file=18/20  section=3/10  symbol=2/9  answer=3/10  mrr=0.466726
zh       file=3/5
para     file=2/11   layers: both=2 a_only=3 b_only=3 neither=3
```

`neither` 从 **4 降到 3**——这正是那个 `EVIDENCE_LOST` 案例变成 `a_only/b_only` 的结果。`both` 仍是 2、`para file` 仍是 2/11，因为该案例的 A 措辞仍是 `RECALL_MISS`（换措辞才召回），按判据不算一致。

### 4.3 一处必须如实报告的代价

**mrr 从 0.475476 降到 0.466726**（−0.00875），`file/section/symbol/answer` 四列不变。

原因：多注入一份文档，挤掉了一个代码文件在窗口里的位置，使某题的 `file_rank` 后移一位。这是**真实的精度代价**，虽然没有任何题目因此从命中变成未命中。

按契约第 3.1「有回退即拒绝」，`*_hits` 无损失，门禁 PASSED；但 mrr 下降必须记录，不能当成纯收益。

## 5. 验证清单

| 项 | 结果 |
| --- | --- |
| 全量测试 | **2989 passed / 5 skipped / 0 failed**（新增 1 项） |
| 四模式回归门 | `GATE PASSED`，`para_neither 4→3` |
| 已知上限复核 | **7/7** 全部复现 |
| para 门自检 | `both→neither` 仍被抓（`neither grew 3 -> 4`），措辞敏感性仍被容忍 |
| 新增测试 | `test_docs_self_fourth_ranked_document_injected_when_limit_is_four` + 策略值断言 `docs_self_expand_limit == 4` |

新增的两条测试分别锁定「第 4 名可注入」的行为和「策略值不被悄悄改回 3」，后者是防止这个修复被无声回退。

## 6. 这轮的方法论

MANAGER 中途失败，我接手后**没有重跑它的全部实验**，而是：

1. 读它留下的探针，确认 `EVIDENCE_LOST` 可复现；
2. 从真实管线的 `prior_applied` 读数，而不是自建排序（这是前几轮反复吃过的亏）;
3. 改真实代码、让四模式门禁裁决，而不是先写模拟探针。

**关键读数只有两个**：`doc_path_scores` 里目标是第 4，`docs_self_injected_candidate_count` 是 3。两者一对比，根因就闭合了。

## 7. 仍未解决的

`RECALL_MISS 7/8` 仍是主要矛盾，本轮没有触及：

- **2 组 ZERO_OVERLAP**（`v2-dependency-direction`、`v2-tool-execution-flow` A 措辞）：语义鸿沟，需外部模型 = 需人类批准
- **5 组有交集但排不进 evidence**：与 KNOWN_CEILINGS 4.2「三方死结」同源

本轮修的 `EVIDENCE_LOST` 是**唯一一个「已经找到却丢掉」**的案例，性质上最接近可修，现已修好。剩下 7 个都是「根本没找到」。

## 8. 交付物

- [probe_evidence_to_file.py](../../artifacts/doc_retrieval_replay/probe_evidence_to_file.py)：四态链条（复用 MANAGER 的）
- [debug_evidence_lost.py](../../artifacts/doc_retrieval_replay/debug_evidence_lost.py)、[debug_evidence_lost2.py](../../artifacts/doc_retrieval_replay/debug_evidence_lost2.py)：根因定位（evidence、hints、prior_applied、候选文件全量对照）
- 生产改动：`src/ace_lite/index_stage/policy.py` 一行
- 测试：`tests/unit/test_index_priors.py` +1、`tests/unit/test_index_policy.py` +1 断言
