# R 轮：`source` 字段查清，并发现一个此前没人注意的耦合

2026-12-11 · 起点 `b312e6a` · 承接 [N1/N2 记录](DOC_RETRIEVAL_N1_N2_REPORT_2026-12-11.md) 列为「下一项」的 `source` 问题

**`source` 问题查清了，结论比预期重要：`tests_path_penalty` / `impl_path_boost` 这两个「代码偏向 prior」实际上在为路由误判兜底。** 移除它们会暴露路由问题，而不是修复它。两个候选改动均已回滚，工作树回到 `GATE PASSED`。

## 1. 现象与真实差异

同一句问法，同一条执行链：

```text
auto           -> ['crates/app-server-protocol/src/lib.rs', ...]   目标文档缺席
显式 doc_intent -> ['docs/directory-conventions.md', ...]           目标第 1
```

完整 policy payload 对比：**只有 `source` 一个字段不同**（`auto` vs `configured`），policy 名都是 `doc_intent`。

`priors.py` 有三处 `source == "auto"` 的分支：

| 行 | 行为 |
| --- | --- |
| 504 | `tests_path_penalty` 惩罚 `tests/` 路径 |
| 535 | `impl_path_boost` 奖励实现目录 |
| 579 | `rankers_focus_boost` |

## 2. 定位过程中的两个自我纠正

**纠正 1 · 上一轮的读写混用**

我上一轮用「patch `index_stage.policy.resolve_retrieval_policy`」来测 `source`，五次实验全部无变化，据此认为 `source` 不是原因。**那次 patch 从未生效**——该函数在 `pipeline.stages.index` 里被解析成全局引用后作为 callable 注入，patch 模块级函数无效。

正确做法是 patch `ace_lite.pipeline.stages.index.resolve_retrieval_policy`。改对之后，强制 `source="configured"` 立刻让目标文档进第 1。

**纠正 2 · 我上一轮说「窄口径路由生效但被 priors 抵消」是错的**

真相是：窄口径路由在当轮**根本没写进 policy.py**（被回滚了），所以「路由生效」这个前提不成立。本轮重新验证：窄口径路由单独应用时，42 条问句仅 1 条翻转，冻结集**零变化零回归**。

## 3. 单变量定位：是 `tests_path_penalty`

逐个把三处 gate 的权重归零：

| 实验 | 目标文档进前八 |
| --- | :--: |
| `tests_path_penalty = 0` | **是** |
| `impl_path_boost = 0` | **是** |
| `rankers_focus_boost = 0` | 否 |
| 三者全零 | 是 |

`tests_path_penalty` 与 `impl_path_boost` 是对称的一对，任一归零都够。

## 4. 尝试的修复：按「策略是谁选的」改为「选了哪个策略」

原 gating `policy_source == "auto"` 记录的是**谁选了策略**，但真正该判断的是**选了哪个策略**。一个 `doc_intent` 是文档策略，套用代码文件启发式意味着同一策略因到达路径不同而行为不同——不可辩护。

实现：`code_prior_eligible = source == "auto" and name not in {"doc_intent"}`，三处 gate 统一改用它。

### 结果：收益与回退并存

| | file | section | symbol | answer | mrr |
| --- | ---: | ---: | ---: | ---: | ---: |
| 基线 | 15/20 | 2/10 | 2/9 | 2/10 | 0.352976 |
| 修复后 | 15/20 | **4/10** | 2/9 | **3/10** | **0.387143** |

但回归门抓到两处丢失：

```text
refs:    legacy-zstd-decode  lost file_hit
snippet: mcp-child-reaping   lost symbol_hit
snippet: legacy-zstd-decode  lost file_hit
```

## 5. 归因：收益和回退都来自 priors 修复

用 stash 分离两个 patch 单独测量：

| 臂 | file | section | symbol | answer | mrr | 回归 |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 基线 | 15 | 2 | 2 | 2 | 0.352976 | — |
| 仅窄口径路由 | 15 | 2 | 2 | 2 | 0.352976 | **无** |

**窄口径路由是纯噪声**（不改任何结果）。全部收益与回退都来自 priors gating 修复。

## 6. 关键发现：那两个 prior 在为路由误判兜底

查这两道回退题的路由：

```text
legacy-zstd-decode  -> doc_intent      # 代码题被路由成文档题
mcp-child-reaping   -> doc_intent      # 同上
doc-lib-rs-rules    -> doc_intent
```

**三道题现在都是 `doc_intent`。** 后两者是纯代码题（"how is the mcp child process killed and reaped"），本不该走文档通道。

这解释了全部现象：

- auto 把代码题误判成 `doc_intent`；
- `tests_path_penalty` / `impl_path_boost` 作为**代码偏向 prior**，把 `crates/*.rs` 重新拉回前八，形成了事实上的兜底；
- 我按「文档策略不该用代码 prior」的推理移除兜底，**误判就暴露了**——文档上浮把 `legacy_zstd.rs` 挤出前八。

所以那两个 prior **不是设计缺陷，是补偿机制**。移除它等于撤掉安全网。

## 7. 后续尝试：先修路由再关 priors（也未合入）

按第 6 节推断的顺序，我实现了「路由守卫 + priors 放宽」的组合。

### 第一次尝试：收益显著但破坏意识

守卫用「问句开头 + 代码实体词」判断，priors 按策略名放宽。回归门结果：

| | file | section | symbol | answer | mrr |
| --- | ---: | ---: | ---: | ---: | ---: |
| 基线 | 15/20 | 2/10 | 2/9 | 2/10 | 0.352976 |
| 组合 | 15/20 | **3/10** | 2/9 | 2/10 | **0.477976** |

**零回归，mrr 提升 36%。** 但全量测试暴露 5 个失败：

```text
test_auto_policy_doc_intent_emits_docs_signals
test_resolve_retrieval_policy_selects_doc_intent_for_architecture_queries
```

原因：守卫用 `startswith("how does ")` 这类前缀，把真正的架构文档题也拦下了——

```text
"how does auth architecture work and why retry matters"  -> general (应为 doc_intent)
```

### 第二次尝试：收紧守卫后回归重现

给守卫加上「必须含代码实体词、且不含架构类词」的条件后，路由测试全绿。但回归门立刻变红：

```text
refs/snippet: legacy-zstd-decode lost file_hit; file_hits 15 -> 14
```

诊断：

```text
"how are old compressed session logs decoded frame by frame"
  开头匹配 how are    ✓
  代码实体词命中      ✗   （logs / decoded 都不在我的词表里）
  架构类词命中        ✗
  -> 仍被判 doc_intent
```

### 为什么这个方向不可持续

**用词表枚举「代码实体」无法泛化。** 加 `logs`、`decoded` 能修好这一题，下一题又会有新词。这是过拟合，不是修复。

而且这解释了整个问题的形状：

- 路由把代码题误判成文档题（`legacy-zstd-decode`、`mcp-child-reaping`）；
- 代码偏向 prior 兜住了误判的后果；
- 想让文档题受益就必须放宽 prior，放宽就暴露误判；
- 想靠守卫挡住误判，守卫本身需要一份无法穷举的词表。

**这是一个三方死结，不是某个参数没调对。**

## 8. 决定：全部回滚

| 改动 | 处置 | 理由 |
| --- | --- | --- |
| 窄口径路由（规则+文件名） | 回滚 | 单独应用零收益零回归，纯噪声 |
| priors gating 修复 | 回滚 | 有 36% mrr 收益但造成回退，根因在路由误判 |
| 路由守卫（前缀） | 回滚 | 拦下真实架构文档题 |
| 路由守卫（前缀+实体词） | 回滚 | 词表无法泛化，回归重现 |

工作树已回到基线，回归门 `GATE PASSED`（15/20、2/10、2/9、2/10、mrr 0.352976），全量 2945 passed。

## 9. 这轮真正得到的结论

**1. `source` 之谜解开了。** auto 与显式 `doc_intent` 的差异全部来自 `source` 门控的三个代码偏向 prior。这条本身是有价值的可解释性发现。

**2. 那两个 prior 在为路由误判兜底。** 这是此前四轮（T-02、M3、N2、本轮）所有路由改动失败的共同原因——每次都在没有修干净路由的前提下动 downstream，每次都被同一个兜底反噬。

**3. 要突破，必须先让路由能可靠区分「代码机制题」与「文档政策题」。** 而词表法做不到。可能的出路：

- **行为特征而非词汇**：问题是否点名了具体文件/符号（`lib.rs`、`reap_child`）——本轮已验证「规则词 + 文件名」的窄口径路由是**零噪声**的，可以安全保留，只是它单独不产生收益；
- **让 prior 的开关跟着文档证据走**：若 docs 通道有高置信命中，就放宽代码 prior；没有则保留兜底。这是**按证据动态切换**，不依赖路由判定。

第 2 条是新思路，本轮没试。它绕开了「路由必须先判对」这个死结。

### 补充：本轮试了第 2 条，但受阻于架构位置

实现了「按文档证据分数门控 prior」的探针（[r_evidence_gated_priors.py](../../artifacts/doc_retrieval_replay/r_evidence_gated_priors.py)），结果为零变化。查因：

```text
证据分数范围：53.3 / 28.7 / 28.3 / 22.4    阈值 12 应当触发
但 patch 未生效：apply_candidate_priors 同样经 deps 注入，
不是模块属性，patch 模块名无效。
```

尝试用已验证可行的 `resolve_retrieval_policy` 间接控制，发现**架构上做不到**：该函数在 candidate generation 之前执行，此时 docs evidence 还不存在。

所以证据门控必须在 `priors.py` 内部实现（它有 `docs_payload` 参数），不能从路由层做。这需要改生产代码 + 缓存键版本，属于下一轮的正式改动，不是探针能定论的。

## 10. 状态

- `src/` 零 diff
- 全量 2945 passed / 5 skipped / 0 failed
- 回归门 `GATE PASSED`
- 新增探针：[r_source_investigation.py](../../artifacts/doc_retrieval_replay/r_source_investigation.py)、[r_attribute_regression.py](../../artifacts/doc_retrieval_replay/r_attribute_regression.py)、[r_combined_experiment.py](../../artifacts/doc_retrieval_replay/r_combined_experiment.py)
