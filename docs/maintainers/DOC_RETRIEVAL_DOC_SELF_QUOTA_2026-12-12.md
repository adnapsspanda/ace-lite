# doc-self 配额 4→7：救一题丢两题，已回滚

2026-12-12 · 起点 `a53b340` · 追查 `reuse-crate-count [B]` 的 `EVIDENCE_LOST`

**`reuse-crate-count` B 臂目标文档在 `doc_path_scores` 第 7 名。当前 doc-self 配额 4（`docs_self_expand_limit=4`）截断了它。试探性放到 7 后门禁报红：`legacy-zstd-decode` 与 `approval-registry-ttl` 各丢一个文件命中。已回滚。**

## 1. 断点定位（真实管线，只读）

捕获 `apply_candidate_priors` 实际入参：

```text
POLICY name=doc_intent docs_expand=True/3 self_limit=4 docs_weight=1.35
doc_path_scores:
  1 docs/development/gap-closure-plan.md        1.0
  2 docs/mcp-stdio-contract.md                 0.499744
  3 docs/directory-conventions.md              0.339861
  4 docs/archive/snapshots/month1-delivery.md  0.325413
  5 docs/development/n12-conditional-decision  0.23484
  6 docs/c07-desktop.md                        0.128401
  7 docs/dsh-reuse-policy.md                   0.109994   ← 目标文件在第 7
candidates_in_n=308（非空池，第二层已修）
rows_out top8 不含目标文件
summary: docs_self_injected=3, docs_self_promoted=1
```

注入逻辑按 `docs_weight * score` 排序后取前 `docs_self_limit`（=4）份文档。目标在第 7，**结构性进不来**，与候选池是否为空无关。

注意这里的 evidence 第 8 名在文档里指的是章节在 evidence 中的位置；该章节是 `1.6` 而非目标 `1.3`。因此文件级 `EVIDENCE_LOST` 的准确表述是：**目标文件进了 evidence 区（靠 `1.6`），章节选错（`1.6` 而非 `1.3`）**。本轮结论直接基于 `doc_path_scores` 排名，优先于证据/文件层标签。

## 2. 试探：`docs_self_expand_limit 4→7`

把策略值改到 7，足够覆盖第 7 名。预期：目标文档被注入。

## 3. 门禁结果：净负，立即回滚

```text
refs/snippet: file 18->16、mrr 0.490060->0.470833
  - legacy-zstd-decode lost file_hit
  - approval-registry-ttl lost file_hit
```

**这是配额放宽的必然代价**：多注入 3 份文档，挤掉两份原本命中的代码文件。`priors.py` 源码注释早已记录同型风险（「Widening it floods the window (measured: 5 docs displaced profile.rs, manager.rs and assembly.rs)」）。

## 4. 结论

| 值 | 结果 |
| --- | --- |
| 4（现状） | 目标文件第 7 名被截断，但无回退 |
| 7（试探） | 目标文件可进，但丢两题文件命中 |

**配额不是在这个维度上可调的旋钮。** 第 7 名的目标边缘文档与第 5–7 名的噪声文档无法用名次区分；放宽配额的代价是确定的两题，收益只可能覆盖到第 7 名的这一题。

`docs_self_expand_limit=4` 保留。`reuse-crate-count [B]` 归档为：**doc-self 配额截断（已证伪放宽）**。

## 5. 方法备注

本轮先扩大配额、再用门禁否决、回滚、复验恢复，完整走完判据 1–4 中最关键的「零已命中项丢失」。四列命中中 file 掉 2 即触发回滚，无需看 mrr。

`src/` 与 `tests/` 在回滚后零 diff；门禁复验 `GATE PASSED`（refs 18/20 · mrr 0.490060 · zh 4/5）。
