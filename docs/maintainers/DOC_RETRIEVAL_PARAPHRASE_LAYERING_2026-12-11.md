# paraphrase 门已建，但「5/11 不一致」这个描述漏了更严重的一半

2026-12-11 · 起点 `7d28cca` · 独立复核 MANAGER 的 paraphrase 发现

**MANAGER 建的门是对的，我复现并验证了它会红。但它给出的「不一致 5/11」把两种性质完全不同的问题混在一起了——其中 4 组是「两种措辞都失败」，比措辞敏感严重得多。**

## 1. MANAGER 的发现成立

`cases_v2.py` 自带 11 组「同一问题两种措辞」对照，M1 出口文档明确写过「paraphrase 对必须双绿」，但**没有任何门禁读取它**。

我核实了它的三个声明：

| 声明 | 核实 |
| --- | --- |
| 四模式门禁全绿 | ✅ refs 18/20 · snippet · zh 3/5 · para 6/11 |
| 基线 diff 只增不删 | ✅ **236 行新增、0 行删除** |
| 门禁会红 | ✅ 篡改基线后报 `para: v2-session-actor-owner lost file_hit`，`file_hits regressed 7 -> 6` |
| `src/` 零改动 | ✅ 只新增 `tests/unit/test_paraphrase_gate.py` |

判据设计也正确：**以「两种措辞是否一致」为判据，不以命中数为判据**，否则 A 增 B 减可以互相抵消——而那正是要抓的病。

## 2. 但「5/11 不一致」这个分类漏掉了更严重的一半

我按四类重新分层，结果：

| 形态 | 组数 | 含义 |
| --- | ---: | --- |
| `both`（两措辞都命中） | **2** | 真正健康 |
| `A-only` | 3 | 措辞敏感 |
| `B-only` | 2 | 措辞敏感 |
| `neither`（**两措辞都失败**） | **4** | **不是措辞问题** |

**11 组里只有 2 组真正通过。**

MANAGER 把 5 组不一致描述为「A 增 B 减、B 增 A 减，形态相反所以难判断哪种措辞才对」。但实际是：

- 真正的不一致（A-only + B-only）= **5 组** ← 这部分它说对了
- 但它没提 **4 组两措辞都失败**——这些题在任何措辞下都不会命中，与措辞无关

## 3. 那 4 组是召回失败，不是措辞问题

实测这 4 组时，文档通道都**开启且有证据**，但**目标文档从未出现在 evidence 里**：

```text
v2-dependency-direction       target=docs/dsh-rust-architecture-v2.md
  evidence: ['docs/archive/plans/five-month-development-plan.md',
             'docs/directory-conventions.md', ...]          <- 目标不在
v2-reuse-crate-count          target=docs/dsh-reuse-policy.md
  evidence: ['docs/h06-gate-split.md', 'docs/h18-team-workflow.md', ...]
v2-capability-session-storage target=docs/capability-matrix.md
  evidence: ['docs/h19-capabilities-cli.md', ...]
```

**这是纯召回失败**：问句问的东西，目标文档里确实讲了，但章节匹配没把它捞出来。

### 3.1 其中一个案例暴露了另一处测量不一致

`v2-capability-session-storage` 更奇怪：

```text
全池直接排序：  capability-matrix.md 的「二、Session、模型与存储」排第 2 名
真实管线：      文档通道开启（reason=ok, sections=8），但 evidence 里没有它
               evidence 分数密集在 14.27 ~ 16.30
```

**同一个目标章节，绕过路由直接排序是第 2，真实管线里却进不了 8 条 evidence。**

这已经是本轮第三次遇到「探针与真实管线不一致」（前两次是 `source` 字段绕开 prior、缓存命中）。说明**任何绕过 `run_plan` 的测量都不可信**，包括我自己反复用的 `dc._load_sections` + `dc._rank_sections` 组合。

后续若要诊断这类题，必须从真实管线的 `docs.evidence` 入手，而不是自建排序。

## 4. 对「该不该修」的回答

MANAGER 说「没有证据说明哪种措辞的命中才是对的」，所以建议先跑一阵。**这个谨慎对 5 组 A/B 不一致是合理的**，但对那 4 组不适用——

对 `neither` 的 4 组，**答案是明确的：两种措辞都是失败的**，不存在「哪种才算对」的歧义。它们属于召回缺口，可以独立于 paraphrase 议题去查。

## 5. 三条盲区经验，补第四条

| 盲区 | 形态 | 为什么绿 |
| --- | --- | --- |
| 中文 | 冻结集无中文题 | 语种覆盖为零 |
| 中文查询分词 | 复合短语表局部兜底 | 6/10 看起来能工作，掩盖 4/10 零词元 |
| paraphrase | 有对照集但门禁不读 | M1 定了验收项，没落地成门 |
| **汇总口径** | **单一数字掩盖子类分布** | **「不一致 5/11」藏住了「两措辞都失败 4/11」** |

最后一条是这一轮新学到的：**aggregate metric 会把性质不同的失败折叠成同一个数字**。看门禁输出时应当要求分层，而不是只看分子。

## 6. 状态

| 模式 | 结果 |
| --- | --- |
| refs | file 18/20 · section 4/10 · symbol 2/9 · answer 4/10 · mrr 0.475476 |
| snippet | file 18/20 · section 3/10 · symbol 2/9 · answer 3/10 · mrr 0.475476 |
| zh | file 3/5 |
| **para** | **file 6/11**（= both 2 + A-only 3 + ... 的一致计数口径，见门禁实现） |

`para` 的分层真相是 **both 2 / A-only 3 / B-only 2 / neither 4**。

三门全绿，`src/` 零 diff，全量 **2984 passed**。

## 7. 交付物

- 独立复核探针：[paraphrase_disagreement.py](../../artifacts/doc_retrieval_replay/paraphrase_disagreement.py)（四类分层 + 每组的实际投递结果）
