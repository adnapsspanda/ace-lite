# 检索已知上限（可复核）

2026-12-11 · 起点 `85cf7a7` · 汇总 T-02 / M3 / N2 / R / S 六轮实验的否证结论

> **2026-12-11 重要修正**：本文档原先把 `doc-crate-inventory` 41 名、`doc-stage-gate` 15 名记为上限定论，并据此关闭了 WS-D 排序质量工作流。事后查明 **WS-D 的 D3「表格正文处理」从未实现**（只在 docstring 里），且 **M5 的词形归一探针只测了六道代码题、未覆盖文档题**。
>
> 补做后发现的真实缺陷是**查询词里的停用词污染了 BM25 打分**。修复后三项上限被突破：`doc-crate-inventory` 41→**15**、`doc-dependency-direction` 2→**1**、`doc-stage-gate` 15→**3**；冻结集 file 15→**16**、section 2→**4**、answer 2→**3**、mrr 0.352976→**0.400476**。
>
> 详见 [STOPWORD_FIX](DOC_RETRIEVAL_STOPWORD_FIX_2026-12-11.md)。**下表已更新为新水位。**


**这份文档的唯一用途：阻止后来者重复已经做过的实验，并让每条否证可被重新测量。** 全部数字可用一条命令复核：

```powershell
.\.venv\Scripts\python.exe artifacts\doc_retrieval_replay\known_ceilings.py out.json
```

七项上限当前全部复现；脚本自身也已用注入违例验证**会报红**（[verify_ceilings_fail.py](../../artifacts/doc_retrieval_replay/verify_ceilings_fail.py)）。

## 1. 当前基线（不可再靠调参改善）

| 列 | 分子/分母 |
| --- | --- |
| file | 16/20 |
| section | 4/10 |
| symbol | 2/9 |
| answer | 3/10 |
| mrr@8 | 0.400476 |

回归门：`.\.venv\Scripts\python.exe artifacts\doc_retrieval_replay\regression_gate.py` → `GATE PASSED`。

## 2. 七项已知上限

| 项 | 值 | 含义 |
| --- | ---: | --- |
| `docs_crate_inventory_full_pool_rank` | 15 | 停用词过滤后全池第 15（修复前 41），仍差 7 位 |
| `docs_dependency_direction_full_pool_rank` | **1** | M3 分词 321→2，停用词过滤 2→1 |
| `docs_stage_gate_full_pool_rank` | 3 | 停用词过滤 15→3（修复前 15） |
| `doc_lib_rs_rules_rank_under_general` | 0 | 走 `general` 时目标文件缺席 |
| `doc_lib_rs_rules_rank_under_doc_intent` | 1 | 强制日志通道即第 1 —— **只差路由** |
| `symbol_cases_with_zero_token_overlap` | 5 / 6 | 6 道符号题里 5 道的符号名与查询词**零词元交集** |
| `symbol_case_count` | 6 | 分母 |

## 3. 已证伪的手段（请勿重复）

### 3.1 调参类

| 手段 | 实测结果 | 出处 |
| --- | --- | --- |
| λ（章节证据权重）0 vs 2.2 | 2.2 在已验策略下零回归，但**无净增空间** | M2/M6 |
| 证据窗口 8 → 24 | `doc-crate-inventory` 41→41，`doc-dependency-direction` 321→321 | T-03 E1 |
| FTS 上限 96 → 400 | 只让第 322 名「可见」，仍进不了 top8 | T-03 E2 |
| 标题权重 2.5x → 4x | `doc-crate-inventory` 41→**42**（更差） | M4 WS-D（注：当时目标本身被查询噪声压制，见 STOPWORD_FIX） |
| 标题路径权重降半 | 41→41 | M4 WS-D |
| 词形归一（stemming） | 6 题 stem_hits 全为 0 或 1 | M5（**仅覆盖代码题**，未测文档题） |
| 同文件 `tests.*` 符号惩罚 | 惩罚生效但目标仍不进来；`legacy-zstd-decode` 池里 0 个测试符号照样不中 | M5 |

### 3.2 路由类

| 手段 | 实测结果 | 出处 |
| --- | --- | --- |
| 全局规范性谓词 | file **15→14**，`doc-stage-gate` 掉出前八 | M3 WS-C |
| 「规则词 + 文件名」窄口径路由 | 只翻转 1 条问句，**零收益**（单独应用冻结集无变化） | S |
| 同上 + 策略名门控 prior | section 2→4、mrr +9.7%，但 `legacy-zstd-decode` 丢 file、`mcp-child-reaping` 丢 symbol | S |
| 前缀式「代码机制」守卫 | 误拦真实架构题（`how does auth architecture work`） | R |
| 前缀 + 代码实体词表守卫 | 词表无法穷举（`logs`/`decoded` 不在表内），回归重现 | R |

### 3.3 prior 门控类

| 手段 | 实测结果 | 出处 |
| --- | --- | --- |
| 按 `source` 门控（策略名） | 两处固定回归：代码题被误判成文档题后失去兜底 | R |
| **按证据分数门控** | **信号无区分力**：同组 spread 跨 6 倍，代码题 6.70 落在文档题区间；且**一半文档题证据数为 0** | S |

### 3.4 章节内竞争与单 token 判别力耗尽

| 手段 | 实测结果 | 出处 |
| --- | --- | --- |
| 移除同文件最强竞争章节（`1.6`）以救 `1.3` | `1.3` 名次 **#20→#19**，差距 +0.3496→+0.3506；接手者是同文件另外三节（`1.9` #16、`1.4` #17、`0. 一句话结论` #25），全部仅匹配 `crate`。删除 `1.6` 还使目标文件整体掉出 evidence，该节是其唯一入口 | 第 17 轮 `c606de0` |
| 每文档 evidence 条数 cap | cap=2 破坏负样本检测；cap=3 零收益。失败主因是目标不在候选池，腾位无用 | R 轮复核 |

> **单 token 在同一文件的 24 个章节里竞争时，term frequency 无法区分「数量对账」与「规模统计」。** 移除最强竞争者后仍有三个等价竞争者。这不是去掉一条章节就能修复的排序问题。

## 4. 为什么这些路走不通（根因）

### 4.1 语义鸿沟（符号层）

6 道符号题里 5 道的符号名与查询词零词元交集：

```text
main_with  vs "how does the cli wire config, profile and sessions together at startup"
```

任何基于词元重叠的打分都无法把这两者连起来。代码题 `writer-backpressure`、`approval-digest-enforced` 的文档证据数为 0 —— 但四道**文档题**证据数也是 0。

### 4.2 三方死结（文档层）

```text
路由把代码题误判为文档题
  → 代码偏向 prior 悄悄兜住误判（所以误判一直隐形）
    → 想帮文档题就得放宽 prior
      → 放宽就暴露误判
        → 想靠守卫挡误判，守卫需要无法穷举的词表
```

### 4.3 循环依赖（证据门控）

```text
证据是文档通道的输出
文档题要先有召回才有证据
而需要帮助的文档题，正是因为召回失败才没有证据
```

用「召回是否成功」决定「是否帮召回」，逻辑上不成立。

## 5. 唯一未排除的方向

**词法匹配之外的方法**（嵌入 / 学习排序）。但与设计前提冲突：

- 仓库内的 `HashEmbeddingProvider` 是逐 token 特征哈希，本质仍是词法重叠，**不解决问题**；
- 真正带语义的后端（BGE / SentenceTransformers / Ollama）需要外部模型托管或下载数百 MB 权重；
- 该工具的设计前提是**离线、确定性、无外部依赖**。

**这是产品决策，不是技术选择。** 若要推进，需显式接受「可选外部后端 + 默认关闭 + 缓存键版本化」，并按 M2 的方式做四臂消融选型。

## 6. 这不是「没努力」

六轮实验的否证清单覆盖四个层面共 14 项手段，每项都有可复跑的探针。**当前 15/20 是这套词法机制的真实能力边界。**

已修复并合入的真实 bug（供参照，说明该修的确实修了）：

| 修复 | 效果 |
| --- | --- |
| 中文 bigram 分词 + 概念映射 | `doc-dependency-direction` 321→**2**；file 14→15 |
| 符号词元边界匹配 | `reap_child` symbol 分 1.4→2.5；两道符号名次前移 |
| PowerShell 函数提取 | 61→64 符号，`Fail`/`Check`/`Visit` 首次被识别 |
| 章节证据加分 | 正确章节从全池第 743 名升至第 11 名 |
| 摘录窗口按查询词选段 | snippet 从缺 `dsh-core` 到双事实齐全 |
| 重叠回退按覆盖率折算 | 一行交叠从满额 2.2 降至 0.1 |

## 7. 使用约定

- **要否定某条上限**：先跑 `known_ceilings.py` 确认它仍成立，再提出改动；改完后该脚本必须仍全绿，或明确说明哪条上限被突破、依据是什么。
- **新增上限**：同时加入 `CEILINGS` 字典与本文档表格，并说明探针路径。
- **不要**在没有新机制的前提下重试第 3 节列出的任何手段。
