# M2 出口：WS-B 跨语言召回选型结果

2026-12-11 · 起点 `1d8e764` · 依据 [六个月规划](DOC_RETRIEVAL_SIX_MONTH_PLAN_2026-12-11.md) M2

**M2 选型门通过：存在一个能让 `doc-stage-gate` 与 `doc-dependency-direction` 同时进入证据 top8 的机制。** 但机制与规划假设不同——不是「翻译映射」，而是「中文分词 + 概念映射」两者必须同时做，单独做任何一个都无效。**未合入生产代码**，M3 才落地。

## 1. 规划假设被测量推翻的地方

规划 D1 把 WS-B 定性为「跨语言/近义召回」，机制候选 (a) 是「版本化中英概念映射表注入查询词元」。

实测第一版（只注入映射，不动分词）：**所有名次一字未变**。

| 题 | before | after（只注入映射） |
| --- | ---: | ---: |
| doc-stage-gate | 缺席 | 缺席 |
| doc-dependency-direction | 322 | 322 |

追下去发现更基础的缺陷：

```text
ace_lite/index_stage/docs_channel_loading.py
_TOKEN_RE = [a-z0-9_]+            <- 纯 ASCII 正则
token_counts("7. 阶段门：目录何时允许存在") -> Counter()      # 空
```

**中文一个字都取不到 token。** 对加载的 1825 个章节（1768 个含中文标题）实测：

| | 数量 |
| --- | ---: |
| 中文标题且 `heading_tokens` **为空** | **1033 / 1768（58%）** |
| 中文标题且 `body_tokens` **为空** | 147 / 1768 |

所以 `doc-stage-gate` 得 0 分不是「中英对不上」，是**该章节从未被索引**。任何语言的查询都无法命中它。

## 2. 四臂消融（满足单变量要求）

一次改两件事无法归因，因此跑四个组合：

| 臂 | 章节侧 | 查询侧 |
| --- | --- | --- |
| A 基线 | ASCII token | ASCII 查询词 |
| B | **+ 中文 bigram** | ASCII 查询词 |
| C | **+ 中文 bigram** | **+ 概念映射** |
| D | ASCII token | **+ 概念映射** |

结果：

| 题 | A | B | C | D |
| --- | ---: | ---: | ---: | ---: |
| doc-stage-gate | 缺席 | **缺席** | **3** | 缺席 |
| doc-dependency-direction | 322 | **322** | **3** | 322 |
| doc-crate-inventory | 50 | 48 | 48 | 50 |
| `core-crate-naming`（对照） | 3 | 3 | 3 | 3 |
| v2-reuse-grade-b | 缺席 | 缺席 | 30 | 缺席 |
| v2-web-auth | 167 | 165 | 165 | 167 |
| v2-capability-mcp-trap | 3 | 3 | 3 | 3 |

**结论：B 与 D 单独都无效，只有 C（两者同时）让两道理查题进入 top8。**

这一点很重要：它意味着规划里「映射表」这一个机制本身不够，中文分词是前置条件。若按原计划只做映射，WS-B 会以「无效」结案，而真实原因被掩盖。

## 3. 选型门核对

规划 M2.3 要求：胜出机制须使两题**至少一题**目标章节进入证据 top8、另一题名次显著前移；代码题零回归。

| 门 | 结果 |
| --- | --- |
| 两题至少一题进 top8 | ✅ 两题**都**进（并列第 3） |
| 另一题显著前移 | ✅ doc-dependency-direction 322 → 3 |
| 对照题不回归 | ✅ `core-crate-naming` 3 → 3，`v2-capability-mcp-trap` 3 → 3 |
| 代码题零回归 | ✅ 扩展词对三道代码题**零命中**（`n_expansions=0`），代码组无任何词元被扩 |

## 4. 未达门 / 需注意的

1. **`doc-crate-inventory` 仍未进 top8**（50 → 48）。它属 WS-D 排序质量，不是跨语言，符合 M1 的分层结论。
2. **`v2-reuse-grade-b` 到 30 名**，`v2-web-auth` 167 → 165，都没有实质改善。这两题的目标文档不在 top8 文件层，即使章节排序前移也送不到，需 WS-D/路由配合。
3. **`v2-reuse-grade-b` 在 B 臂仍缺席**，说明它的中文标题（`2.2 B 档（语义样本）的判定标准`）里 "B 档" 这个词的映射覆盖不足——概念映射表需要继续补，但补词必须走 D4 的可审计路径。

## 5. 交付物与下一步（M3）

- [concept_map.py](../../artifacts/doc_retrieval_replay/concept_map.py)：候选映射（带 `MAPPING_VERSION`、每条带 provenance 字段），**生产代码未引用**
- [m2_cjk_tokenization.py](../../artifacts/doc_retrieval_replay/m2_cjk_tokenization.py)：CJK bigram 章节侧实验
- [m2_ablation.py](../../artifacts/doc_retrieval_replay/m2_ablation.py)：四臂消融
- [m2_concept_map_experiment.py](../../artifacts/doc_retrieval_replay/m2_concept_map_experiment.py)：第一版（已证不足）

**M3 必须先解决三项，才能合入：**

1. `_TOKEN_RE` 扩展：中文 bigram 进 `token_counts`，且**版本进缓存键**（否则旧 `docs_sections_cache.json` 会返回空 token 的旧章节，重演 T-03 的缓存教训）。
2. 概念映射表独立文件、版本化、懒加载、版本进缓存键；守卫测试扫描映射文件不得含冻结题面。
3. D2 的成对落地：路由谓词与上两项同时上，硬门「任一题文件掉出前八即回滚」，并新增本轮发现的**paraphrase 路由一致性**验收项（M1 记录 5/11 不稳定）。

`src/` 全程零 diff。
