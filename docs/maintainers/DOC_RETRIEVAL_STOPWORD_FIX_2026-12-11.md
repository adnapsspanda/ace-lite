# 突破：查询词里的停用词一直在污染 BM25 打分

2026-12-11 · 起点 `85cf7a7` · 推翻 [KNOWN_CEILINGS](DOC_RETRIEVAL_KNOWN_CEILINGS_2026-12-11.md) 中的两项判定

**前六轮共 14 种手段全部无效，原因不在下游：查询词本身带着噪声进了 BM25。** 修掉之后 file 15→**16**、section 2→**4**、answer 2→**3**、mrr 0.352976→**0.400476**，零回归。

## 1. 怎么发现的：两条上限的判定依据不成立

### 疑点 1 · WS-D 的 D3 从未实现

M4 出口写「三项实验均无效」并关闭了排序质量工作流。但读 `m4_ws_d_experiment.py`：

```python
D3  table/body handling -- table rows tokenise poorly; check whether the ...
```

**D3 只存在于 docstring，代码里只有 D1（标题权重）和 D2（标题路径权重）。**

### 疑点 2 · M5 的 stemming 测错了对象

上限表把「词形归一无效」归给 M5。但 `m5_morphology_probe.py` 遍历的是 `m5_symbol_classify.TARGETS`——那六个是**代码题**。`doc-crate-inventory` 从未进过那个探针。

**两条上限都建立在对目标题未覆盖的实验上。**

## 2. 补做 D3：不是词形，也不是长度

直接测量目标章节被排进第 41 名时的真实状态：

```text
body tokens        : 185
query terms in body: ['crates', 'workspace']     <- 内容词确实命中了
after plural stem  : ['crates', 'workspace']     <- 词形归一没有额外收益
looks like a table : True (pipes=80)
```

**内容词已经命中，所以不是分词、不是词形。** 继续往排序层查：

```text
rank 1   matched=['exist', 'in', 'the']        score 21.593
target   matched=['crates', 'workspace']       score  4.956   (rank 41)
平均 weighted_len=236，目标 len=305
```

**第 1 名匹配的是 `in`、`the`、`exist` 三个功能词，却拿到 4.4 倍于目标的分数。** 长度只差 29%，解释不了 4.4 倍。

## 3. 根因：BM25 的 IDF 在奖励停用词

`in`、`the` 这类词在大多数章节出现频繁，IDF 本该很低。但它们在某些文档里罕见，**在这个语料上 IDF 被抬高了**——于是匹配两个零信息的词，胜过匹配两个内容词。

查询 token 流实测：

```text
query tokens: ['what', 'crates', 'exist', 'in', 'the', 'workspace', 'crat']
```

`what`、`in`、`the` 全是噪声，`crat` 是 `extract_terms` 产生的截断变体。

## 4. 修复

在 `build_query_tokens` 出口过滤英文停用词（`docs_channel_ranking.py`），保留原有顺序与去重逻辑。

**关键守卫**：若过滤后为空（查询全由功能词组成），返回原始列表。空 token 列表会静默关闭文档通道，比弱匹配更糟。

### 效果（全池名次）

| 题 | 修复前 | 修复后 |
| --- | ---: | ---: |
| `doc-crate-inventory` | 41 | **15** |
| `doc-dependency-direction` | 2 | **1** |
| `doc-stage-gate` | 15 | **3** |
| `core-crate-naming` | 7 | **1** |

`core-crate-naming` 此前带进 8 个停用词（`why`、`can`、`the`、`not`、`be`、`and`、`what`、`is`）。

### 冻结集指标

| | file | section | symbol | answer | mrr |
| --- | ---: | ---: | ---: | ---: | ---: |
| 基线 | 15/20 | 2/10 | 2/9 | 2/10 | 0.352976 |
| 修复后 | **16/20** | **4/10** | 2/9 | **3/10** | **0.400476** |

**零已命中项丢失，mrr +13.5%，section 翻倍。**

## 5. 为什么前六轮都没找到

所有 14 种手段都在**查询被分词之后**调整：标题权重、路径权重、λ、证据窗口、FTS 上限、词形归一、测试符号惩罚、prior 门控、路由谓词。

**没有人检查「送进 BM25 的查询词本身是否该被送进去」。**

这也解释了为什么那些实验的结论看起来都「合理」却全都无效——它们确实都在调正确的东西，只是问题在更上游。

## 6. 对既有结论的修正

| 原判定 | 修正 |
| --- | --- |
| WS-D「三项实验均无效，排序质量到顶」 | **D3 从未实现**；补做后确认不是排序旋钮问题，是查询侧缺陷 |
| M5「词形归一无效」 | 该结论只对六道代码题成立，**未覆盖文档题** |
| `doc-crate-inventory` 41 名是上限 | 已到 **15**，非上限 |
| `docs_stage_gate` 15 名是上限 | 已到 **3**，非上限 |

KNOWN_CEILINGS 的 `CEILINGS` 字典与文档表格已同步更新，复核脚本 7/7 全绿。

## 7. 验证

| 门 | 结果 |
| --- | --- |
| 全量测试 | **2952 passed / 5 skipped / 0 failed** |
| 回归门 | `GATE PASSED`，refs + snippet 双模式零回退 |
| 上限复核 | 7/7 复现（三项已更新为新水位） |

新增 `tests/unit/test_docs_query_stopwords.py` 7 项，覆盖停用词移除、全功能词降级、空查询、纯函数性、技术词不误删、terms 参数同样过滤。

## 8. 还没解决的

符号层 **5/6 零词元交集**未变 —— `main_with` 与「how does the cli wire config…」之间依然没有共享词。这条是真正的语义鸿沟，停用词过滤帮不上。

file 16/20 剩下的 4 题：`doc-crate-inventory`（章节已到 15，文件层仍缺席）、`doc-dependency-direction`、`doc-web-contract` 类、`layout-stage-gate`。**下一步应先重跑分层，看是文件层还是章节层的缺口**，而不是沿用旧的「上限」假设。
