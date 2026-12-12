# `reuse-crate-count` 章节召回缺口：分层诊断

2026-12-12 · 起点 `5337bb9` · MANAGER 第 16 轮 · **只诊断，零代码改动**

## 0. 结论先行

`v2-reuse-crate-count` 的缺口**不是词元层，也不是索引层，是章节层内的同文件内竞争**。

| 层 | 判定 | 依据 |
| --- | --- | --- |
| 索引层 | ✅ 无缺口 | 目标文件在语料里；`1.3` 章节被正常切出（pool idx 1086） |
| 路由层 | ✅ 无缺口 | 两臂 `docs.enabled=True`、`reason=ok` |
| 词元层 | ✅ 无缺口 | 目标章节 `matched_terms=['crate']`，**有交集**，不是零交集 |
| **章节层** | ❌ **在此** | 同一文件的 **`1.6` 章节以 4.8688 排第 10，压过 `1.3` 的 4.5351（第 20）** |
| 证据→文件层 | ❌ 次级缺口 | B 臂文件确实进了 evidence 第 8 位（但靠的是 1.6），文件仍未进 `candidate_files` |

**一句话**：`crate` 这个词在目标文件里出现 23 次、分布在 24 个章节，查询只有一个 `crate` 特征可用，于是「谁 `crate` 出现得多谁赢」——`1.6`（10 次）赢过目标 `1.3`（4 次）。这是**章节选择问题**，不是召回问题。

## 1. 目标与查询

| 项 | 值 |
| --- | --- |
| case | `v2-reuse-crate-count` |
| 目标文件 | `docs/dsh-reuse-policy.md` |
| 目标章节 | `1.3 crate 数量对账（三个数都不一样）`（line 61-76） |
| 查询 A | `how many crates are there really` |
| 查询 B | `why do the reported crate counts disagree` |

## 2. 逐层实测

### 2.1 索引层与路由层：干净

```text
section pool size : 1825
target section    : pool idx 1086  (lines 61-76)
docs.enabled      : True      docs.reason : ok   （两臂相同）
```

目标文件存在于语料，章节被正常切出，文档通道在两臂都开启。**排除 INDEXING_GAP 与 ROUTING_GAP。**

### 2.2 词元层：有交集，不是零交集

查询 B 的词元链（真实 `extract_terms` + `expand_query_terms`）：

```text
extract_terms : ['reported','report','crate','counts','count','disagree']
expanded      : ['reported','report','crate','counts','count','disagree']   applied={}
query tokens  : ['reported','crate','counts','disagree','report','count']
```

目标章节的匹配：

```text
1.3 matched_terms = ['crate']        score = 4.5351
```

**这是本节最重要的事实：`crate` 命中了。** 所以 KNOWN_CEILINGS 4.1 描述的「零词元交集」语义鸿沟在此题**不适用**。

### 2.3 章节层：真正的缺口

两臂都没进前 8，且**两臂的目标章节都被同文件的其他章节压过**：

| 臂 | 查询 | 目标 `1.3` 名次 | 第 8 名分数 | 差距 |
| --- | --- | ---: | ---: | ---: |
| A | `how many crates are there really` | **16 / 423** | 6.9789 | **+1.0868（18.4%）** |
| B | `why do the reported crate counts disagree` | **20 / 165** | 4.8847 | **+0.3496（7.7%）** |

B 臂差距极小（7.7%），但被 19 个章节挡住。关键：**同一文件里有 24 个章节，`1.6` 排第 10，高于目标的第 20。**

```text
# 10  score=4.8688   1.6 "199 个 crate" 的真实规模                  mt=['crate']
# 17  score=4.5788   1.9 crate 产出与原 TS 包组的分布               mt=['crate']
# 19  score=4.5511   1.4 绑定技术分布（202 个 crate 全量扫描）      mt=['crate']
# 20  score=4.5351   1.3 crate 数量对账（三个数都不一样）  ← 目标   mt=['crate']
```

注意 #17/#19/#20 的分数几乎相同（4.579 / 4.551 / 4.535），全部 `mt=['crate']`——它们**在竞争同一个特征**，排名基本由长度归一化后的抖动决定。

A 臂更糟：`crates`+`crate` 两个特征都在，但目标仍是第 16 名、差 18.4%，说明**加词元不解决问题**（这与上一轮 `rs` 的结论一致：词元到位 ≠ 指标到位）。

### 2.4 为什么 1.6 赢过 1.3：term frequency

两个章节长度几乎相同，但 `crate` 的密度差 2.5 倍：

| 章节 | `weighted_len` | `body['crate']` 次数 | 得分 |
| --- | ---: | ---: | ---: |
| `1.6` | 322 | **10** | 4.8688 |
| `1.3` | 328 | **4** | 4.5351 |

`1.3` 的正文前几项 token：`core`(5) `台账`(5) `crate`(4) `session`(4) `surface`(4) `目录`(4) `实测`(4) `190`(3)`的`(3)…

**`1.3` 是一张对账表**（`| 来源 | 数量 | 说明 |`），信息密度分散在 `202`/`199`/`190` 三个数字和「台账」「实测」「为准」等中文词上；而查询里没有任何词能接住这些中文（查询 B 里 `disagree`/`reported`/`counts` 都对不上「三个数都不一样」这个真正的语义）。**唯一的桥梁是 `crate`，而 `crate` 在 1.6 里更多。**

## 3. 真实管线 vs 直接调 `_rank_sections`：一处必须说明的差异

这是本轮最容易误判的地方，单独列出。

| 读取方式 | 目标章节是否出现 | 出现的是什么 |
| --- | --- | --- |
| 直接 `_rank_sections` | 第 20 名 | `1.3`（正确章节，但排不上） |
| 真实 `run_plan` 的 evidence | **第 8 位有该文件** | **`1.6`，不是 `1.3`** |

真实管线 B 臂的 evidence（实跑原文）：

```text
 7. 7.378445 docs/c07-desktop.md                sec=没有新 crate              mt=['crate']
 8. 7.287510 docs/dsh-reuse-policy.md           sec=1.6 "199 个 crate" 的真实规模  mt=['crate']  <== 目标文件
```

**所以 `probe_neither_recall.py` 给出的 `EVIDENCE_TO_FILE_GAP: target in evidence, file not delivered` 是「文件级」判定，具有误导性**：它只看 `path`，看不见 evidence 里命中的是 `1.6` 而非 `1.3`。文件「在 evidence 里」这个事实，恰恰掩盖了**正确章节根本不在**这个真正的问题。

同时，两套读取方式的绝对分数不同（真实管线 7.28–10.59，直调 4.88–7.88），因为真实管线在 evidence 阶段还有 `intent_weight` 与章节证据加分。**结论（章节内竞争、1.6 压 1.3）在两种读数下一致**，差别只在绝对值。这符合探针文档里「不得自建排序」的告诫——我用真实管线读结论，直调只用于拿 `matched_terms` 和同文件内相对名次。

## 4. 与 KNOWN_CEILINGS 4.2「三方死结」的关系（前置说明）

lead 要求先说明「为什么这次与三方死结不同」。**我需要如实回答：本题与 4.2 死结在结构上并不相同，但这不代表本条路可行。**

**不同的地方**：

| 4.2 三方死结 | 本题 |
| --- | --- |
| 代码题被误判为文档题（**路由错**） | 路由正确（`enabled=True`, `reason=ok`） |
| 靠代码偏向 prior 悄悄兜住误判 | 无 prior 参与 |
| 需要无法穷举的词表做守卫 | **不需要新词表**，需要的是**章节判别信号** |
| 缺口在「是否开文档通道」 | 缺口在「开对了通道，但选错了章节」 |

**所以本题绕开了 4.2 的死结**——它不在路由层，不需要守卫词表。

**但**：真正阻挡的不是死结，是**第 2.4 节的 term frequency 劣势**加上查询与目标章节之间**没有语义桥**（查询说 "counts disagree"，章节说「三个数都不一样」）。要跨越它，要么给章节加判别特征（标题形态、表格结构），要么引入语义匹配——后者违反离线/无外部依赖前提。

## 5. 候选方向（本轮不实施，供 lead 定夺）

按「是否触及设计前提」排序：

| 方向 | 内容 | 风险 |
| --- | --- | --- |
| **D1** | 同文件内章节去重后聚合：一个文件只保留最高分章节，但若同文件有其他章节在前 N 内则合并保留 | 会改变现有 evidence 分布，可能触发 symbol/section 层退化，**四条判据必须先测** |
| **D2** | 标题形态加权：标题含阿拉伯数字编号（`1.3`）+ 正文是表格 → 对「数量/对账/清单」类查询加权 | 需要查询意图分类，**接近被证伪的「路由类」方向** |
| **D3** | 识别「同文件多章节争抢同一 token」并降权重复文件 | 可能伤及 `directory-conventions.md`（它贡献了大量正确 evidence） |
| **D4** | 放弃：本题属真实语义鸿沟 | 零风险，零收益 |

**D2 与 KNOWN_CEILINGS §3.2 的「路由类」四项高度相似**，我不建议重试。**D1/D3 触及全局排序**，属跨文件改动，按 lead 指令「若需跨文件大改，停下汇报」——本轮到此停止。

## 6. 待验证的关键假设（下一轮若要继续）

**假设**：`1.6` 抢占 `1.3` 是本题的真实主因，而非 `1.6` 恰好也正确。

检验方式（便宜、不碰生产代码）：把 `1.6` 章节从语料里临时移除，看 `1.3` 是否进入第 8。若进入 → 假设成立，D1 有戏；若不进入 → `1.3` 还差在别处（例如 #17/#19 也会抢），D1 收益有限。

**这是本轮唯一建议的下一步**，且它仍属诊断（改的是临时语料副本，不是 `src/`）。

## 7. 门禁

本轮**零代码改动**（`src/` 与 `tests/` 零 diff，`git diff --stat` 已验证为空），三门与起点一致：

| 门 | 结果 |
| --- | --- |
| pytest | **3025 passed / 5 skipped / 0 failed** |
| regression_gate | **`GATE PASSED`**（逐列不变：refs 18/20·4/10·2/9·4/10·mrr 0.49006；zh 3/5；para 2/11） |
| known_ceilings | **7/7**（inventory 8 · dependency 1 · stage-gate 3 · lib-rs 0,1 · symbol 零交集 3 of 6） |

### 7.1 一条必须记下的操作教训：门禁不要并行

本轮第一次跑门 1 时**并行**跑了门 3（`known_ceilings.py`），结果 2 例失败：

```text
FAILED tests/integration/test_cli_runtime.py::test_cli_runtime_doctor_groups_settings_stats_cache_and_integration
FAILED tests/integration/test_cli_runtime.py::test_cli_runtime_doctor_can_record_synthetic_runtime_event
```

而 `src/` 当轮**零改动**。排查结果：

- 这两例单独跑：`48 passed in 43.20s`；
- 门 1 单独重跑：`3025 passed / 5 skipped`。

根因：两者都通过 `StageArtifactCache(repo_root=...)` 操作文件系统缓存，而 `known_ceilings.py` 在 `$env:TEMP` 下解语料并写缓存，并发时互相踩踏。

**结论：三道门必须串行跑。** 并行会让门 1 出现与代码无关的伪失败，浪费一整轮排查。这条应写进任何人接手时的操作守则。

实跑记录追加于 PROGRESS.md 第 16 轮。

## 8. 复跑

```powershell
# 同文件全部章节的名次与 matched_terms
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\probe_reuse_crate_count.py
```

## 9. 给人类的一句话

`reuse-crate-count` **不是找不到文档，是找不到那一节**：目标文件第 8 位就进了 evidence，但命中的是 `1.6`（`crate` 出现 10 次），而正确的 `1.3` 只出现 4 次、排第 20、差 7.2%。它绕开了「三方死结」，卡在**章节级 term frequency 竞争**上。
