# 第六轮：我造的 para 门把「两种措辞都失败」当成了通过

2026-12-11 · 起点 `6c762c6` · 承接 [PARAPHRASE_LAYERING](DOC_RETRIEVAL_PARAPHRASE_LAYERING_2026-12-11.md)

**一句话：lead 的纠正成立，而且比"输出没分层"更严重——我的判据本身有洞：`both`（两措辞都命中）和 `neither`（两措辞都失败）得分相同，所以一对从"都命中"滑到"都失败"时门禁完全看不见。已修判据并加分层输出。**

## 1. 先确认门禁

| 门 | 实跑 |
| --- | --- |
| pytest | **2984 passed / 5 skipped / 0 failed** |
| gate | PASSED（四模式） |
| ceilings | 7/7 |

## 2. 我错在哪：一个数字掩盖了一半

我上轮报 `para file=6/11`，描述为「不一致 5/11」。实际四类分解是：

```text
both      2   两措辞都命中
a_only    3
b_only    2
neither   4   ★ 两措辞都失败
----------------------------
total    11      2 + 4 = 6  <- 正是我报的那个数字
```

**6 = both(2) + neither(4)。** 也就是说：

- `neither` 那 4 组**两种措辞都失败**，与措辞敏感性无关，是纯召回缺口；
- 而我的门把它们的失败**记成了通过**。

这比「输出不够细」严重：它使门禁在**最该报警的方向上失明**。

## 3. 判据漏洞的实测证明

原判据：`file_hit = file_agree AND route_agree`——「两措辞结果一致」。

```text
both   命中/命中  -> agree=True  -> 通过
neither 失败/失败  -> agree=True  -> 也通过
```

实测构造 `both → neither` 的滑落：

```text
both->neither slide detected: False
  problems: (none -- slide is invisible)
```

**门禁确实看不见**。一个 pair 从"完全正常"退化成"完全失效"，只要两措辞一起退化，就无声通过。

## 4. 修复：判据改为「两措辞都命中」

```python
row["file_hit"] = row["class"] == "both"     # 原来是 file_agree and route_agree
```

`neither` 不再算通过。修正后的真实水位：

```text
para  file=2/11        <- 修正虚高后的真值
      layers: both=2 a_only=3 b_only=2 neither=4
```

**从 6/11 变成 2/11 不是退化，是把虚高改正。** 我在重写基线前验证了 refs/snippet/zh 三模式数值未变，确认只改了 para 的口径。

## 5. 分层进了门禁输出与判据

### 输出

```text
para     file=2/11 section=0/0 symbol=0/0 answer=0/0 mrr=0.0
         layers: both=2 a_only=3 b_only=2 neither=4 (both = delivery; neither = recall gap, not wording)
```

不需要人工再查 JSON。

### 判据

新增两个方向性守卫（`PARA_LAYER_COLUMNS`）：

| 列 | 守卫 | 理由 |
| --- | --- | --- |
| `para_both` | 不得**缩小** | 「两措辞都命中」减少就是真退化 |
| `para_neither` | 不得**增长** | 召回缺口扩大必须报警 |

`a_only`/`b_only` 允许双向移动——那是措辞敏感性，不是投递退化。

### 自证会红（两个方向分别验证）

**注入 `para_both 3`（真实 2）**：

```text
GATE FAILED:
  - para: file_hits regressed 3 -> 2
  - para: para_both shrank 3 -> 2
```

**注入 `para_neither 3`（真实 4）**：

```text
GATE FAILED:
  - para: para_neither grew 3 -> 4
```

两个守卫都独立触发，已还原为绿。新增 4 项单元测试锁定（共 9 项）。

## 6. 任务三：`neither` 四组的诊断（从真实管线 evidence 入手）

按 lead 的规则，全程只读真实管线的 `docs.evidence`，**不自建排序**。

### 6.1 先排除最简单的两种可能

| 检查 | 结果 |
| --- | --- |
| 目标文档是否在磁盘上 | **三份全在**（634 / 594 / 166 行）|
| 是否在章节池里 | **全部在池**（49 / 33 / 12 个章节）|
| 池是否被 `max_files=160` 截断 | 是，192 个文档只有 160 个进池，但**三个目标都没被截掉** |

所以**不是索引缺失，也不是池上限问题**。

### 6.2 四组分成两类，性质不同

| 组 | 分类 | 含义 |
| --- | --- | --- |
| `v2-dependency-direction` | **ZERO_OVERLAP** ×2 | 目标章节与查询词**零词元交集** |
| `v2-tool-execution-flow` | **ZERO_OVERLAP** ×2 | 同上 |
| `v2-reuse-crate-count` | **OUTRANKED** ×2 | **有交集**（A 组 1 个、B 组 4 个标题命中），但进不了前 8 |
| `v2-capability-session-storage` | **OUTRANKED** ×2 | 有交集（`session` 命中「二、Session、模型与存储」），但进不了前 8 |

**这两类需要完全不同的处理**：

- ZERO_OVERLAP 与 KNOWN_CEILINGS 4.1 记录的符号层语义鸿沟同源，词法机制无解，需外部模型 = 需人类批准；
- OUTRANKED 是**有匹配但排序不够**，理论上在词法机制内还有空间。

### 6.3 OUTRANKED 组的分数形态（有价值）

```text
capability A: 16.30 15.54 15.32 15.01 14.59 14.41 14.35 14.27   cutoff=14.27
capability B: 17.27 13.53 12.57 12.44 12.36 12.05 11.89 11.58   cutoff=11.58
reuse A     : 13.01 11.53  5.23  5.11  5.07  5.02  5.02  5.01   cutoff=5.01
reuse B     :  9.87  8.86  8.56  8.34  8.17  7.86  7.43  7.40   cutoff=7.40
```

`reuse A` 第 3-8 名分数挤在 5.01~5.23 —— **8 个 evidence 名额里有 6 个被近乎同分的低价值条目占住**。这解释了为什么有交集的章节进不来：不是目标分低，是名额被填满。

## 7. 我上轮判断的正确与错误

| 上轮说法 | 判定 |
| --- | --- |
| 「paraphrase 对照集没有门禁读」 | ✅ 成立 |
| 「5/11 不一致，形态相反所以难判断哪种措辞才对」 | ⚠️ 对那 5 组成立，但**漏了 4 组 neither** |
| 「建议先跑一阵再定要不要修」 | ❌ 对 neither 的 4 组不成立——**两措辞都失败，不存在"哪种算对"的歧义** |

## 8. 第四条盲区经验

| 盲区 | 形态 | 为什么绿 |
| --- | --- | --- |
| 中文 | 冻结集无中文题 | 语种覆盖为零 |
| 中文分词 | 复合短语表局部兜底 | 6/10 看起来能工作，掩盖 4/10 零词元 |
| paraphrase | 有对照集但门禁不读 | 定了验收项没落地成门 |
| **汇总口径** | **单一数字折叠性质不同的失败** | **「不一致 5/11」藏住「两措辞都失败 4/11」** |

本轮进一步：这条不只是"输出不够细"，**它会直接导致判据错误**——因为 `both` 和 `neither` 都被折叠成"一致"，判据就分不开它们，退化于是不可见。

> **汇总口径不只是显示问题，它会写进判据。**

## 9. 状态

| 项 | 值 |
| --- | --- |
| 全量测试 | **2984 passed / 5 skipped / 0 failed**（实跑） |
| 回归门 | `GATE PASSED`，四模式 |
| refs | 18/20 · 4/10 · 2/9 · 4/10 · 0.475476 |
| snippet | 18/20 · 3/10 · 2/9 · 3/10 · 0.475476 |
| zh | 3/5 |
| **para** | **2/11（both 2 / a_only 3 / b_only 2 / neither 4）** |
| ceilings | 7/7 |
| `src/` 改动 | **零** |

## 10. 本轮没做的

- 没修那 2 组 OUTRANKED（需要解决 evidence 名额被低分填充的问题，属召回机制改动，需先探针）
- 没碰 ZERO_OVERLAP 那 2 组（语义鸿沟，需人类批准外部模型）
- 没重试中文 bigram 变体（已封死）
- 没改时序抖动测试（独立议题）

## 11. 下一步建议

`reuse A` 的「6 个名额被近乎同分条目占住」（5.01~5.23）是可探针的具体形态。若要做，先测：
**这 8 条 evidence 里有多少是同一文档的重复章节？** 若是同文档多章节挤占，那是名额分配问题而非排序问题，可能不需要新机制。
