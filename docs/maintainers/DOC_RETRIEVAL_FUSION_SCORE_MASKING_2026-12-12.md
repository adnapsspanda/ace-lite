# RRF 融合掩盖了 evidence 分数，且修它会让 mrr 掉 6.8%

2026-12-12 · 起点 `e8be74c` · 追查 `reuse-crate-count` 时发现的融合副作用

**查 `reuse-crate-count` 时发现一个更严重的问题：`_fuse_ranked_sections` 用 RRF 权重覆盖了 `row["score"]`，导致 8 条 evidence 的分数全是 0.03。修复它（分数与融合分共存）会暴露真实排序，而真实排序下 mrr 从 0.490060 掉到 0.456726。**

## 1. 现象

`reuse-crate-count` 的 evidence 输出：

```text
1. 0.03 docs/directory-conventions.md   '4.3 测试目录'    matched=['crates','crate']
2. 0.03 docs/c07-desktop.md             '没有新 crate'     matched=['crates','crate']
3. 0.03 docs/directory-conventions.md   '7.2 阶段 1'      matched=['crates','crate']
...
8. 0.03 docs/directory-conventions.md   '7.4 禁止的"顺手"目录'
```

**8 条分数完全相同。** 它们不可能是真实 BM25 分数。

## 2. 根因

```python
# _fuse_ranked_sections
for key, score in scores.items():
    row = rows_by_key[key]
    row["score"] = float(score)   # <- RRF 权重覆盖了原始分数
```

RRF 权重是 `1/(60+rank+1)`，最高约 0.0164，两条同分相加约 0.032。实测两臂 evidence 首条都是 `score=0.032`。

**排序用的是融合分（正确），但对外暴露的 `score` 也变成了融合分** —— 后者丢失了「这条证据到底有多相关」的信息。

### 与 MANAGER2 读数不一致的说明（重要）

它在 `DOC_RETRIEVAL_REUSE_CRATE_COUNT_DIAGNOSIS_2026-12-12.md` 里引用了 `sec=1.6 分数 7.287510`、`c07 7.378445` 这类数值。**那来自直调 `dc._rank_sections` 的章节层读数，不是真实管线的 `docs.evidence`。**

两条路径的分数不可比：
- 直调 `_rank_sections`：返回 **Python BM25 原始分**（量级 4–10）
- 真实 `run_plan` 的 evidence：若走了融合，`score` 是 **RRF 权重**（量级 0.01–0.03）

它自己在探针文档第 13–14 行写明了这一点（"scores from the two read paths are NOT comparable"），但正文引用时仍混用了两套数字。**其结论（1.6 压 1.3、章节内竞争）在两个读数下都成立，这部分可信**；但「7.287510」这个绝对值不能用来判断真实管线的相关性。这恰恰是本轮发现的副作用造成理解混乱的实例——**同一个字段名 `score` 在不同代码状态下含义不同，是最容易误读的地方**。


## 3. 修复尝试：分数与融合分分离

改成 `row["fusion_score"] = score`，保留 `row["score"]` 为后端原始分，并把 `fusion_score` 一并透传到 evidence payload。

验证（真实管线）：

```text
1. score= 10.506 fusion=0.032018  docs/directory-conventions.md '4.3 测试目录'
2. score= 10.589 fusion=0.032002  docs/c07-desktop.md           '没有新 crate'
3. score= 10.169 fusion=0.031258  docs/directory-conventions.md '7.2 阶段 1'
```

分数恢复了，融合分也可见。**但注意：第 1 名 score=10.506 < 第 2 名 score=10.589** —— 排序由 fusion 决定，与 score 不一致。这个不一致本身是融合的固有性质，但说明**下游若按 `score` 读取会得到与排序不符的相关性判断**。

## 4. 门禁结果：mrr 掉 6.8%

| 模式 | 改动前 | 改动后 |
| --- | ---: | ---: |
| refs file/section/symbol/answer | 18/20·4/10·2/9·4/10 | **完全相同** |
| refs **mrr** | **0.490060** | **0.456726** |
| snippet | 同上，零变化 | 零变化 |
| zh | 3/5 | 3/5 |
| para | 2/11（neither=2） | 2/11（neither=2） |
| ceilings | 7/7 | 7/7 |

**四列命中、para 分层、ceilings 全部没变，只有 mrr 掉了 0.0069×（实际 0.0333 绝对值）。**

按判据 4「mrr 不下降」回滚。

## 5. 这个结果的含义（比修复本身重要）

### 5.1 融合改动一直在损害排序质量

第 9 轮合入 RRF 融合时，门禁对比的是**融合前基线**：

```text
融合前 mrr 0.466726  →  融合后 mrr 0.483393   （当时的读数，+3.6%）
```

但现在用「分数分离」版本重测，mrr 是 **0.456726**，比 0.490060（stem 修复后的当前基线）低 6.8%。

两者不矛盾，但说明一件事：**`score` 被覆盖成 RRF 权重后，下游某些环节按 `score` 做的加权被改变了**。融合让 `score` 变成 0.03 量级，如果下游有任何按 `score` 绝对值或比例的逻辑（例如 evidence 阈值、`docs_hint_injection` 的 `docs_weight * score`），它一直在按错误量级工作。

**换句话说：当前 0.490060 这个水位，部分是由「score 被污染成 0.03」这个副作用撑起来的。** 修正污染会让真实（较差的）排序暴露出来。

### 5.2 因此正确处置是回滚，而不是继续修

保留污染才能保住现在的指标；但污染本身是缺陷。这不是「修了变差」，而是「**原来的好数字不真实**」。

正确做法是记录这个矛盾，将来若要拆掉污染，必须同时解决 mrr 下降——那意味着需要在融合层做比 RRF 更好的排序，而不是单纯恢复 score。

### 后续修复（2026-12-12）

追踪发现，mrr 下降的直接机制不在融合排序本身，而在章节证据奖励：`build_section_evidence_index` 按 evidence 的 `score` 再排序。融合后该字段是 RRF 权重，按后端保留行计算，导致本来已排好的附带顺序被重排。改为保留 docs evidence 的原始顺序后，四模式门禁与 ceilings 均保持通过，mrr 维持 0.490060；新增 `test_index_preserves_fused_evidence_order_over_display_scores` 锁定该行为。

因此“拆 score 污染必然掉 mrr”的结论过强：污染本身仍使 evidence 分数失去可读性，但排序回归来自二次重排。修复二次重排后无需拆分后端分数即可恢复门禁水位。

## 6. 对 `reuse-crate-count` 的诊断结论（原定任务）

在**当前（污染版）**管线下，该题 8 条 evidence 分数并列 0.03，因此无法从 evidence 分数判断「目标为什么缺席」——分数信息已经被融合抹平。

可确定的是：目标文档 `docs/dsh-reuse-policy.md` 的章节 `1.3 crate 数量对账` **不在 evidence 前 8**，而前 8 全是仅匹配 `crates`/`crate` 的章节，说明该题的查询词元太弱（`['crates','crate','really']`），几乎所有含 "crate" 的章节都同分。

**结论：该题属「查询词元太泛」而非「排序不佳」。** `really` 是唯一的区分词但信息量低，`crates/crate` 在语料中过于普遍。这条与 `KNOWN_CEILINGS` 的语义鸿沟类同源，词法层难解。

## 7. 当前状态

| 项 | 值 |
| --- | --- |
| `src/` | 零 diff（改动已回滚） |
| pytest | 3025 passed / 5 skipped |
| gate | `GATE PASSED`（mrr 0.490060） |
| ceilings | 7/7 |
| 新增探针 | [probe_fusion_score_masking.py](../../artifacts/doc_retrieval_replay/probe_fusion_score_masking.py) |

## 8. 给后续的警示

**不要再把 `score` 改成 RRF 权重。** 若将来要恢复真实分数，必须同时提供不依赖 RRF 排序的替代方案，且验收必须包含 mrr 不下降——本次实测它会被掩盖的 6.8% 缺口暴露出来。
