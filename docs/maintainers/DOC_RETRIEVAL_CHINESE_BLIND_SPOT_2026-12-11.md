# 评测盲区：冻结集 20 道题，中文问句 0 道

2026-12-11 · 起点 `0a554c6` · 承接 MANAGER 的中文词表发现

**这轮最重要的不是修了一个词表，而是发现整套门禁有一个结构性盲区：冻结集里没有任何中文问句。** 已补建中文用例集，中文侧从 **1/5 → 3/5**。

## 1. MANAGER 的发现与验证

中文侧的 `strong_doc_markers` 只有 how/why 两族，缺 what/which 族——**与英文侧完全对称的缺陷，换了个语种**。

| 族 | 英文 | 中文（修复前） |
| --- | --- | --- |
| how | doc_intent | doc_intent（如何/怎么） |
| why | doc_intent | doc_intent（为什么） |
| **what** | doc_intent | **general** ❌ |
| **which** | doc_intent | **general** ❌ |

修复加入 `什么`/`哪些`/`哪个`/`哪一个`（`41b1b22`）。

## 2. 为什么六轮都没发现：盲区本身

```text
冻结集 20 道题，中文问句数 = 0
```

中文只出现在**章节锚点**里（`"3. 依赖方向"`），从未作为问句出现。

这意味着：**任何以冻结集为准的门，对中文侧的任何缺陷都永远放行。** 这不是某次疏忽，是评测集的语种覆盖为零。

## 3. 补建中文用例集并实测

新增 [cases_zh.py](../../artifacts/doc_retrieval_replay/cases_zh.py)（5 题，覆盖同一批文档）+ [run_zh_cases.py](../../artifacts/doc_retrieval_replay/run_zh_cases.py)。

**刻意独立于 `cases_frozen.py`**：加中文题不能悄悄移动英文基线，所以它是自己的用例集、自己的 runner。

### 修复前后对比（同一冷语料、同一入口）

| 题 | 修复前 | 修复后 |
| --- | --- | --- |
| `zh-what-crates-exist` | general ✗ | **doc_intent ✓** |
| `zh-which-dependency-directions` | general ✗ | **doc_intent ✓** |
| `zh-which-directory-each-stage` | general ✗ | general ✗ |
| `zh-how-does-docs-channel-load` | doc_intent ✗ | doc_intent ✗ |
| `zh-why-core-cannot-be-named-core` | doc_intent ✓ | doc_intent ✓ |
| **合计** | **file 1/5** | **file 3/5** |

**中文侧提升 +2，而这个提升在原有门禁里完全不可见。**

## 4. MANAGER 明确没改的三处（我复核认可）

| 项 | 判定 | 依据 |
| --- | --- | --- |
| `目录`/`文件` 不是缺词 | ✅ 认可 | 它们在 `QUERY_CODE_INTENT_MARKERS` 里，`code_intent` 按设计优先；`哪些目录…`→general、`哪些限制…`→doc_intent，同义替换即翻转 |
| 截断变体 `crat`/`allow` | ✅ 认可 | 确有误匹配（`crat` 多命中 15 个 `.scratch/` 文件），但丢弃后 file 18→18 零收益，只留探针 |
| 其余词表中英对称 | ✅ 认可 | `has_bugfix_markers`、`is_definition_lookup`、`QUERY_CODE_INTENT_MARKERS` 均对称 |

**它没有为了凑收益而放宽设计上正确的守卫**，这符合契约。

## 5. 一处数字修正

我此前的文档写「2952 passed」，MANAGER 实测开头 **2961**、现在 **2979**。差的就是各轮新增的测试项。

**以后引用测试数一律以实跑为准，不抄文档。**

## 6. 输入/输出侧经验的第三条

| 突破 | 缺陷位置 |
| --- | --- |
| 停用词污染 | 查询**输出**侧（功能词进了 BM25） |
| 疑问词缺失（英） | 查询**输入**侧（词表缺词） |
| 疑问词缺失（中） | 同上，**但换语种后无门可见** |

**词表缺陷的盲区 = 评测集的语种覆盖。**

## 7. 已纳入常驻回归门

中文用例集**已接入 `regression_gate.py` 作为第三个模式 `zh`**，与 `refs`/`snippet` 并列，复用同一套逐题比较逻辑。

基线现为：

```text
refs     file=18/20  section=4/10  symbol=2/9  answer=4/10  mrr=0.475476
snippet  file=18/20  section=3/10  symbol=2/9  answer=3/10  mrr=0.475476
zh       file=3/5    section=0/0    symbol=0/0  answer=0/0   mrr=0.157143
```

### 已验证门禁会红

撤销中文标记（签出到 `0a554c6` 的 `policy.py`）后立即触发：

```text
zh       file=1/5 ...
GATE FAILED:
  - zh: zh-what-crates-exist lost file_hit
  - zh: zh-which-dependency-directions lost file_hit
  - zh: file_hits regressed 3 -> 1
```

**这正是过去六轮做不到的事：中文侧退化现在会当场报警，而不是静默通过。**

设计上刻意独立：`cases_zh.py` 是自己的一份用例集、`run_zh_cases.py` 是自己的 runner，加中文题不会移动英文基线。

## 8. 状态

| 项 | 值 |
| --- | --- |
| 全量测试 | **2979 passed / 5 skipped / 0 failed**（实跑） |
| 回归门 | `GATE PASSED`（18/4/2/4 · 0.475476） |
| 上限复核 | 7/7 |
| 中文用例集 | **file 3/5**（新基线，未纳入门） |
| `src/` 改动 | 仅 `policy.py` 加 4 个中文标记 |

剩 2 题未解：`doc-lib-rs-rules`（`code_intent` + `source` 双重锁定）、`layout-stage-gate`（RANK_GAP，名次 150）。符号层 5/6 维持原判定。
