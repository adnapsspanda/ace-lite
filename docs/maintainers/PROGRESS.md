# 检索项目进展日志

由 MANAGER 每轮追加。人类每天只看最新一节。

---

## 2026-12-11 · 建队

```markdown
## 一句话
搭建「常驻技术经理 + worker」机制，未改动生产代码。

## 指标
file 15/20 · section 2/10 · symbol 2/9 · answer 2/10 · mrr 0.352976（基线，无变化）

## 提交
8ca3ab7 docs(retrieval): freeze the six rounds of negative results into a checkable record

## 门禁
pytest 2945 passed · gate PASSED · ceilings 7/7

## 需要人类决定
无
```

**说明**：契约见 [TEAM_CHARTER](DOC_RETRIEVAL_TEAM_CHARTER_2026-12-11.md)。未来每轮由 MANAGER 按该契约第 6 节格式追加。

---

## 2026-12-11 · 第 1 轮（P3 技术债：修好一个已断的探针）

```markdown
## 一句话
P1/P2 无可推进项（无新机制），转做唯一还开着的 P3；发现并修好 R 轮列为「可复跑」的探针 r_attribute_regression.py
——它引用的 patch_narrow_routing.py 已被 f8228f6 删除，实测 exit 1 跑不通。零指标收益。

## 指标
file 15/20 · section 2/10 · symbol 2/9 · answer 2/10 · mrr 0.352976（与建队轮完全一致，无变化）

## 提交
68035b4 chore(retrieval): keep the R attribution probe runnable after its patch was retired

## 门禁
pytest 2945 passed / 5 skipped · gate PASSED · ceilings 7/7

## 需要人类决定
1. backlog 的 P1/P2 四项已全部证伪，P3 本轮已收尾 → 契约第 7 节「停止条件」命中，需人类决定项目走向。
2. 是否接受「可选外部语义后端（默认关闭 + 缓存键版本化）」这一产品决策。
```

### 本轮做了什么

1. **三门实测先跑，不采信记忆**：pytest `2945 passed, 5 skipped`（200.63s）；`GATE PASSED`；七项上限逐位复现（41 / 2 / 15 / 0 / 1 / 5 / 6）。
2. **P1 / P2 判定为不可推进**：两项 P1 的前提是「新机制」，而 KNOWN_CEILINGS 第 3 节已把调参、路由、prior 门控三类共 14 种手段全部否证；P2 符号层需外部模型，属人类授权范围。**未做任何凑数改动。**
3. **P3 落地一处真实缺陷修复**（不是风格清理）：
   - R 轮文档 §10 把 `r_attribute_regression.py` 列为新增**可复跑**探针；
   - 它在第 116 行调用 `patch_narrow_routing.py`，而该脚本已在 `f8228f6` 被删除；
   - **实测原状：`exit 1`，报 `[Errno 2] No such file or directory`** —— 探针实际是断的，文档声称的可复跑性不成立；
   - 同时修掉一个假告警：工作树干净时 `git stash push` 成功但不产生条目，`stash pop` 会误报 `WARNING: No stash entries found`。

### 修法（为什么这样修）

窄口径路由这一实验组的结论在 `f8228f6` 已定论（KNOWN_CEILINGS 3.2：单独应用仅翻转 1 条问句，冻结集零收益零回归），**不重建已退休的 patch**，而是让探针在 patch 缺席时跳过该臂并显式打印原因，基线臂照常测量。这样既保住可复跑性，也不伪造已删除的证据。

### 修复后实测

```text
[baseline]
   refs     file 15/20  section 2/10  symbol 2/9  answer 2/10  mrr 0.352976
   snippet  file 15/20  section 2/10  symbol 2/9  answer 2/10  mrr 0.352976
skip routing-only arm: patch_narrow_routing.py was removed in f8228f6 (KNOWN_CEILINGS 3.2); baseline arm still measured

routing-only regressions: none
```

`exit 0`；`src/` 与 `tests/` **零 diff**；基线臂数值与门禁逐位吻合。

### 顺带核实（未发现问题）

- `verify_guard_fires.py` 实跑正常（注入违例后 guard 报 `exit 1` 并按预期还原）。这一类「探针确实会报红」的自证仍然成立。
- 全仓 `.md` 未引用任何 `patch_*.py`，故 15 个 patch 脚本属历史证据而非证据链；**本轮不删除**，是否清理留给人类（删了会削弱 A/B 可复跑性）。

### 结论

**本轮无指标进展，这是正确结果。** 15/20 仍是纯词法机制的真实能力边界；契约第 8 节预期的输出就是这一条。唯一产出是把一处「文档声称可复跑、实际跑不通」的探针修回可运行。

---

## 2026-12-11 · 突破：停用词污染

```markdown
## 一句话
查出前六轮 14 种手段全部无效的真因：查询词里的停用词进了 BM25，`in`/`the` 匹配胜过内容词。修复后指标全面突破。

## 指标
file 15/20 → **16/20** · section 2/10 → **4/10** · symbol 2/9（不变）· answer 2/10 → **3/10** · mrr 0.352976 → **0.400476**

## 提交
见本轮提交（src: docs_channel_ranking.py + tests: test_docs_query_stopwords.py）

## 门禁
pytest 2952 passed · gate PASSED · ceilings 7/7

## 需要人类决定
无（符号层 5/6 零词元交集仍未解，那是真语义鸿沟，需外部模型，维持原判定）
```

### 怎么找到的

复核既有上限时发现两条判定依据不成立：
1. WS-D 的 D3「表格正文处理」**只写在 docstring，代码里没实现**（M4 却报「三项实验均无效」并关闭了该流）；
2. M5 的词形归一探针遍历的是六道**代码题**，`doc-crate-inventory` 从未被测过。

补做后：内容词 `crates`/`workspace` **已命中**目标章节（所以不是分词/词形问题），但目标第 41 名得分 4.956，而第 1 名靠匹配 `in`/`the`/`exist` 拿到 21.593。

### 根因
BM25 的 IDF 在奖励罕见的功能词。查询 token 流里 `what`/`in`/`the` 全是噪声。

### 修复
`build_query_tokens` 出口过滤英文停用词，附守卫：全功能词查询降级保留原列表（避免空 token 静默关闭通道）。

### 修正的旧判定
| 原判定 | 修正 |
| --- | --- |
| `doc-crate-inventory` 41 是上限 | 已到 15 |
| `doc-stage-gate` 15 是上限 | 已到 3 |
| WS-D「排序质量到顶」 | D3 从未实现；真因在查询侧 |
| M5「词形归一无效」 | 仅对代码题成立 |

---

## 2026-12-11 · 第 2 轮（复核蔓延面 + file 层重新分层）

```markdown
## 一句话
复核停用词缺陷是否蔓延到其他打分路径：**没有蔓延**（代码通道与 chunk 排序实测免疫）。
但查出一条更重要的结构性事实——**文档通道默认被路由关闭**，所以
「章节层第 1、文件层却缺席」不是排序问题，是开关问题。

## 指标
file 16/20 · section 4/10 · symbol 2/9 · answer 3/10 · mrr 0.400476（与上轮一致，无变化）

## 提交
aa733b9 test(retrieval): measure whether the stopword defect reaches the other scoring paths

## 门禁
pytest 2952 passed / 5 skipped · gate PASSED · ceilings 7/7

## 需要人类决定
1. 文档通道默认关闭（policy_disabled）。强制 doc_intent 可让 file 16→18，
   但丢 3 处命中（legacy-zstd-decode、negative-weak-doc-single-evidence），
   按 CHARTER 3.1 必须拒绝。要不要为「默认开启文档通道」设计一条不伤负样本的路由，属产品决策。
2. 符号层 5/6 零词元交集维持原判定：真语义鸿沟，需外部模型 = 需人类批准。
```

### 本轮做了什么

lead 给的四个任务，逐条给结果：

**1. 三门先跑，不采信自述** — pytest 2952 passed；`GATE PASSED`（16/4/2/3 · 0.400476）；ceilings 7/7（15/1/3/0/1/5/6）。全绿。

**2. 其他打分路径是否有同样缺陷** — 三处路径分别测，结论**都没有**：

| 路径 | 是否用查询词打分 | 实测结论 |
| --- | --- | --- |
| 代码通道 `rankers/bm25.py` | 是 | **免疫**。依赖上游 `extract_terms` 过滤；补上缺的 47 词后 top-8 顺序完全不变 |
| `rankers/heuristic.py` | 是 | **死代码**。定义 `_STOPWORDS` 却从不引用；手工套用后 top-10 全不变 → 零收益，**不修** |
| `source_plan/chunk_ranking.py` | **否** | **结构性免疫**。只累加上游分数，不接触查询 |

补测：两套停用词表不一致（`terms` 65 词 vs `docs` 105 词），缺的 47 词确实漏进代码通道（`between`、`each`），但**对排序零影响**——因为代码通道匹配的是路径/符号名，功能词在那里不出现。

**3. file 层剩余 4 题重新分层**（不沿用旧上限假设）：

| 题 | 分层 | 无截断名次 |
| --- | --- | ---: |
| `doc-crate-inventory` | RANK_GAP | 158 |
| `doc-lib-rs-rules` | RANK_GAP | 137 |
| `layout-stage-gate` | RANK_GAP | 150 |
| `doc-dependency-direction` | **POOL_GAP** | 0 |

**没有一道是 EVAL_GAP**（不存在"进了 top-8 却被算 miss"的评测 bug）。

**4. 意外收获（比原问题更重要）**：`doc-dependency-direction` 章节层全池第 1、文件层却 0 名。实测根因：

```text
policy=None        docs.enabled=False  reason=policy_disabled  pool=0     file_rank=0
policy=doc_intent  docs.enabled=True   reason=ok               pool=1825  file_rank=2
policy=general     docs.enabled=False  reason=policy_disabled  pool=0     file_rank=0
```

**文档通道默认整条关闭**。`known_ceilings.py` 测的章节名次是绕过路由直接调 `_load_sections` 得到的，所以「上限表说第 3 名」与「真实管线里这文件根本不进池」同时为真、互不矛盾。

### 强制 doc_intent 的爆炸半径（post-fix 重测）

R 轮曾以「两处固定回归」否决路由改动，但那是在**停用词修复之前**测的。按本轮教训重测：

```text
file hits: default=16  doc_intent=18
GAIN  doc-crate-inventory / doc-dependency-direction / doc-lib-rs-rules / doc-stage-gate
LOSS  legacy-zstd-decode               file_hit + answer
LOSS  negative-weak-doc-single-evidence section  + answer
```

**按 CHARTER 3.1：有回退即拒绝，总分不能抵消 → 不动路由。**

但回归构成与 R 轮记录**不同**：`mcp-child-reaping` 未复现，新增负样本回退。说明「路由一开就撞代码题兜底」的机械解释不完整——真实代价是**负样本被文档通道污染**。

### 结论

**本轮无指标进展。** 但把「另一个更大的缺陷可能藏在这里」这个假设**证伪了**（三条路径都干净），并新查出一条比原问题更根本的结构事实（文档通道默认关闭），把 file 层 4 道题从"未知"变成"三类可区分缺口"。

探针 5 个全部可独立复跑，`src/` 与 `tests/` 零 diff。

---

## 2026-12-11 · 突破 2：疑问词表缺失

```markdown
## 一句话
三道文档题失败的全部原因是问句以 `what`/`which` 开头，而文档标记表只收了 `how`/`why`。补齐后 file 18/20。

## 指标
file 16/20 → **18/20** · section 4/10（不变）· symbol 2/9（不变）· answer 3/10 → **4/10** · mrr 0.400476 → **0.475476**

## 提交
本轮的 policy.py + test_policy_question_words.py

## 门禁
pytest 2952 passed · gate PASSED · ceilings 7/7

## 需要人类决定
无（剩 2 题：doc-lib-rs-rules 被 source 门控锁着；layout-stage-gate 属 RANK_GAP）
```

### 怎么找到的

MANAGER 的分层表有矛盾：`doc-crate-inventory` 章节全池第 15、文件第 158。探针发现三道题的 `docs_weight=0.0`——文档通道整个是关的。

对比问法：`why can the core crate...` → doc_intent（命中），`what crates exist...` → general（失败）。

`strong_doc_markers` 里有 `"how "`、`"why "`，**没有 `"what "`、`"which "`**。四道失败题里三道以这两个词开头。

### 修复
标记表加入 `"what "`、`"which "`。定位类、缺陷类、`code_intent` 守卫全部保留。

### 测量教训（本轮第二次踩）
先写了个「模拟路由」探针，测出 file 18 零回退——**但探针基线是 15，真实是 16**。探针自己实现路由、不产生 `source` 字段，绕开了 prior 差异。
改为「直接改真实谓词，让回归门裁决」，真实路径确认 18/20。
**结论：任何重写路由逻辑的探针都不可信。**

### 两次突破的共性
| 突破 | 缺陷位置 |
| --- | --- |
| 停用词污染 | 查询**输出**侧（功能词进了 BM25） |
| 疑问词缺失 | 查询**输入**侧（词表缺词） |

前六轮 14 种手段全在中间层调，没人检查查询词进出两头。

---

## 2026-12-11 · 第 3 轮（输入侧词表的对称缺口）

```markdown
## 一句话
查出中文侧存在与英文完全对称的 `what`/`which` 缺词并修掉。但**所有指标都看不见它**——
冻结集 20 道题里中文题数是 0。零指标收益，按 CHARTER 3.1 允许合入。

## 指标
file 18/20 · section 4/10 · symbol 2/9 · answer 4/10 · mrr 0.475476（**不变**，预期内）

## 提交
41b1b22 fix(policy): the Chinese what/which question words were missing too

## 门禁
pytest 2979 passed / 5 skipped · gate PASSED · ceilings 7/7

## 需要人类决定
是否把中文问句纳入冻结集。现在中文侧任何词表缺陷都永远绿，因为评测集全英文。
这会让基线变动，需要你点头。
```

### 本轮做了什么

**1. 先跑门确认** — pytest、`GATE PASSED`（18/4/2/4 · 0.475476）、ceilings 7/7。

⚠️ **一处数字对不上**：我实测 pytest 是 **2961 passed**，但本轮开始时的任务书和 QUESTION_WORD_FIX §8 都写 2952。差的 9 项正是那个 commit 自己新增的 `test_policy_question_words.py`。文档数字没跟着更新，后续引用请以实跑为准。

**2. 本轮所有探针都调真实谓词**（不再重写路由）。上一轮我踩过这个坑，基线算出 15/20 而真实是 16/20。

**3. 找到对称缺口**：

| 族 | 英文 | 中文 | 一致 |
| --- | --- | --- | --- |
| how | doc_intent | doc_intent（如何/怎么） | ✅ |
| why | doc_intent | doc_intent（为什么） | ✅ |
| **what** | doc_intent | **general** | ❌ |
| **which** | doc_intent | **general** | ❌ |

英文表刚补了 `what `/`which `，中文表却只有 how/why 两族。**同一个缺陷，换了个语种。**

**4. 为什么六轮都没发现（这是本轮最重要的发现）**：

```text
冻结集 20 道题，中文题数 = 0
```

中文只出现在章节锚点里（`"3. 依赖方向"`），从没作为问句出现。所以任何以冻结集为准的门都放它过去——**词表缺陷的盲区 = 评测集的语种覆盖**。

**5. 修复**：`strong_doc_markers` 加 `什么`/`哪些`/`哪个`/`哪一个`。新增 18 项测试，**双向验证**：撤掉改动红 6 项，加回全绿。

**6. 边界（没放宽）**：`目录`/`文件` 在 `QUERY_CODE_INTENT_MARKERS` 里，`code_intent` 按设计优先于疑问词。实测同义替换即翻转（`哪些目录…`→general，`哪些限制…`→doc_intent），证明是**守卫在起作用，不是缺词**。与 `lib.rs` 拉回英文题是同一设计，**不动**。

**7. 截断变体 `crat`/`allow`**：确实产生真实误匹配（`crat` 多命中 15 个 `.scratch/` 文件，`allow` 命中 `command_allowlist`），但丢弃后 **file 18→18，零收益**。按 CHARTER 不改生产代码，只留探针。

**8. 其余词表复核**：`has_bugfix_markers`、`is_definition_lookup`、`QUERY_CODE_INTENT_MARKERS` 中英均对称，**无缺口**。`elsewhere`/`nowhere`/`undefined` 的子串漏洞实测未触发。

### 结论

**零指标收益**，但修掉一个真实用户缺陷（中文提问下文档通道 100% 不开启），并把「输入/输出侧」这条经验补上第三条：**评测集覆盖不到的地方，词表缺陷永远绿。**

探针 5 个，全部调真实谓词；`src/` 只有 policy.py 一处改动。

---

## 2026-12-11 · 评测盲区：冻结集零中文题

```markdown
## 一句话
发现整套门禁的结构性盲区：冻结集 20 题全是英文，中文侧任何缺陷永远绿。已补建中文用例集并纳入回归门，验证过会红。

## 指标
英文：file 18/20 · section 4/10 · symbol 2/9 · answer 4/10 · mrr 0.475476（不变）
中文：file **3/5**（新基线；修复前 1/5）

## 提交
本轮 regression_gate.py + cases_zh.py + run_zh_cases.py + 文档

## 门禁
pytest **2979 passed**（实跑）· gate PASSED（refs/snippet/zh 三模式）· ceilings 7/7

## 需要人类决定
无
```

### MANAGER 的发现（已验证）
中文 `strong_doc_markers` 只有 how/why 族，缺 what/which 族——与英文侧完全对称的缺陷换了个语种。修复加 `什么`/`哪些`/`哪个`/`哪一个`（`41b1b22`）。

### 为什么六轮都没发现
```text
冻结集 20 道题，中文问句数 = 0
```
中文只出现在章节锚点里，从未作为问句出现。**任何以冻结集为准的门，对中文侧缺陷永远放行。**

### 补建与接入
- `cases_zh.py`：5 题，覆盖同一批文档，刻意独立于 `cases_frozen.py`
- `run_zh_cases.py`：自己的 runner
- `regression_gate.py`：`MODES` 加入 `zh` 作为第三模式
- 前后对比：中文侧 **1/5 → 3/5**

### 已验证会红
撤销中文标记 → `zh: file_hits regressed 3 -> 1`，门禁立即 FAIL。

### 数字纪律
我此前文档写「2952 passed」，MANAGER 实测 **2979**。以后引用测试数一律实跑，不抄文档。
