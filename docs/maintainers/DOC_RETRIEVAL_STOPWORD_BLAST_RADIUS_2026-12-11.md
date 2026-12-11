# 复核：停用词缺陷是否蔓延到其他打分路径

2026-12-11 · 起点 `a420b16` · 承接 [STOPWORD_FIX](DOC_RETRIEVAL_STOPWORD_FIX_2026-12-11.md)

**一句话结论：缺陷没有蔓延。** 文档通道是唯一被污染的打分路径；代码通道、chunk 排序均免疫。但复核过程中查出一条比原问题更重要的结构性事实：**文档通道默认是关的**。

## 1. 复核方法

三处分打分路径分别标记、分别测量，因为它们失效方式不同：

| 路径 | 是否用查询词重新打分 | 有独立停用词过滤 |
| --- | --- | --- |
| A 代码通道 `rankers/bm25.py` | 是（`normalized_terms`） | **无**（依赖 `extract_terms` 上游过滤） |
| B `rankers/heuristic.py` | 是 | **定义了 `_STOPWORDS` 但从不使用** |
| C `source_plan/chunk_ranking.py` | **否**（只累加上游分数） | 不适用 |

探针：[probe_other_stopword_paths.py](../../artifacts/doc_retrieval_replay/probe_other_stopword_paths.py)

## 2. A 代码通道：基本干净，两处漏网但不影响排序

实测 `extract_terms` 之后进代码通道的词：

```text
doc-crate-inventory       leaked=[]                 terms=[crates, crat, exist, workspace]
doc-dependency-direction  leaked=['between']        terms=[..., between, crates, crat, allowed, ...]
doc-stage-gate            leaked=['each']           terms=[directory, allowed, allow, exist, each, stage, ...]
doc-lib-rs-rules          leaked=[]                 terms=[rules, rul, lib, crate, 规则, 规范]
```

停用词表存在**两套且不一致**：

```text
terms._STOPWORDS      65 词
docs ENGLISH_STOPWORDS 105 词
仅 docs 有、terms 没有的 47 词：between each after over during under before
                                    about above again all also another any both ...
```

**那 47 词缺口实测对代码通道 top-8 零影响**：

```text
doc-crate-inventory  identical=True   （补上 47 词后 top-8 顺序完全不变）
doc-lib-rs-rules     identical=True
```

探针：[probe_stopword_table_gap.py](../../artifacts/doc_retrieval_replay/probe_stopword_table_gap.py)

**结论**：代码通道没有该缺陷。原因不是表更全，而是它的输入已被 `extract_terms` 过滤，且它本身匹配的是路径/模块/符号名——`between`、`each` 那些词在文件路径里根本不出现，命中也无分。**不需要修。**

## 3. B heuristic：一张死掉的停用词表

`rankers/heuristic.py:18` 定义 `_STOPWORDS`（65 词），但**打分循环从未引用它**，除了 `__all__` 里导出一次：

```text
references_in_scoring_body = []      is_dead_code = True
```

手工套用该表后，四道题的 top-10 顺序**全部不变**（`identical=True`）。

**结论**：死代码，但**不是缺陷**。heuristic 的分来自 path/module/symbol/import 匹配，功能词在那里天然拿不到分，过滤与否结果相同。清理它是 P3 级技术债，不是能力问题。**不建议为它改生产代码**——零收益且增加变更面。

## 4. C chunk 排序：结构性免疫

`rank_source_plan_chunks` 只把 `score_breakdown` 累加（`candidate` + `test_signal`），**不含任何对查询词的重新打分**（`scores_against_query_terms=False`）。它不接触查询，因此不可能有查询侧污染。

## 5. 顺带查出的更重要事实：文档通道默认关闭

复核 file 层剩余 4 题时，`doc-dependency-direction` 出现矛盾：**章节层全池第 1，文件层却完全缺席（wide rank 0）**。原因实测为：

```text
policy=None        docs.enabled=False  reason=policy_disabled  pool=0     file_rank=0
policy=doc_intent  docs.enabled=True   reason=ok               pool=1825  file_rank=2
policy=general     docs.enabled=False  reason=policy_disabled  pool=0     file_rank=0
```

**默认路由把文档通道整条关掉了**（`section_pool_size=0`），该文件因此根本不进入候选池——所以文件层和章节层看到的是两个世界：`known_ceilings.py` 测的章节名次（15/1/3）是在**绕过路由**直接调用 `_load_sections` + `_rank_sections` 得到的，而真实管线里这条通道是关的。

探针：[probe_docs_channel_gate.py](../../artifacts/doc_retrieval_replay/probe_docs_channel_gate.py)

## 6. file 层剩余 4 题逐题分层（不沿用旧上限）

探针：[probe_file_layer_misses.py](../../artifacts/doc_retrieval_replay/probe_file_layer_misses.py)

| 题 | 分层 | 进池名次（无截断） |
| --- | --- | ---: |
| `doc-crate-inventory` | RANK_GAP | 158 |
| `doc-lib-rs-rules` | RANK_GAP | 137 |
| `layout-stage-gate` | RANK_GAP | 150 |
| `doc-dependency-direction` | **POOL_GAP**（通道被路由关闭） | 0 |

**三类缺口需要三种不同的修法**：

- RANK_GAP（第 137–158 名）：文件已进池但排不进 top-8，属排序质量；
- POOL_GAP：不是排序问题，是通道没开；
- 没有一道是 EVAL_GAP（即没有"进了 top-8 却被算成 miss"的评测 bug）。

## 7. 强制 doc_intent 的完整爆炸半径（实测，post-stopword-fix）

R 轮曾以"两处固定回归"否决过路由改动。但那是在**停用词修复之前**测的。按本轮教训，旧输入上的结论不算证据，于是重测：

```text
file hits: default=16   doc_intent=18
GAIN  doc-crate-inventory   file_hit F->T
GAIN  doc-dependency-direction file_hit F->T
GAIN  doc-lib-rs-rules      file_hit F->T, section F->T, answer F->T
GAIN  doc-stage-gate        section F->T, answer F->T
LOSS  legacy-zstd-decode    file_hit T->F, answer T->F
LOSS  negative-weak-doc-single-evidence  section T->F, answer T->F
```

探针：[probe_doc_intent_blast.py](../../artifacts/doc_retrieval_replay/probe_doc_intent_blast.py)

**按 CHARTER 3.1：出现任一回退即视为回归，总分增加不能抵消 → 拒绝。**

但**回归的构成与 R 轮记录不同**，这点比结论本身重要：

| R 轮记录 | 本轮实测 |
| --- | --- |
| `legacy-zstd-decode` lost file_hit | **仍复现** |
| `mcp-child-reaping` lost symbol_hit | **未复现** |
| — | **新增** `negative-weak-doc-single-evidence` lost section/answer |

也就是说 R 轮的否决理由当时只对了一半；今天即使 routes 全开，代价已转移到**负样本**上。这说明"路由一开就撞代码题兜底"的机械解释**不完整**——真实代价是负样本被文档通道污染。

## 8. 对本轮 backlog 的重新判定

| 项 | 旧状态 | 新判定 |
| --- | --- | --- |
| 代码通道停用词缺陷 | 疑似 | **不存在**（实测免疫） |
| heuristic 死表 | 未知 | 死代码，零收益，**不修** |
| chunk 排序污染 | 疑似 | **不存在**（结构性免疫） |
| `doc-crate-inventory` 文件层 | 41 是上限 | **已到 158 名可见**，非上限，但是 RANK_GAP |
| `doc-dependency-direction` 文件层 | 未知 | **POOL_GAP**：通道默认关闭 |
| 符号层 5/6 零词元交集 | 语义鸿沟 | **维持原判定**（停用词过滤帮不上） |

## 9. 状态

- `src/` 与 `tests/` **零 diff**（本轮纯探针）
- 全量 **2952 passed / 5 skipped / 0 failed**
- 回归门 `GATE PASSED`（16/4/2/3 · 0.400476）
- 上限复核 7/7
- 新增探针 5 个，均可独立复跑

## 10. 还没解决的

`doc-dependency-direction` 的 POOL_GAP 是**当前最便宜的候选**：不是排序问题，而是一个开关。但直接打开会撞负样本回退（第 7 节），所以前提是先找到能区分"真文档题"与"负样本"的信号——而这正是 R/S 两轮都没找到的东西。

**没有人类批准前，不动路由。**
