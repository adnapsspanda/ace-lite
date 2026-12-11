# 第四轮：中文侧真正缺的不是词表，是分词

2026-12-11 · 起点 `34d8188` · 承接 [CHINESE_BLIND_SPOT](DOC_RETRIEVAL_CHINESE_BLIND_SPOT_2026-12-11.md)

**一句话：`zh-which-directory-each-stage` 走 `general` 的表象下，藏着更根本的问题——中文查询 `extract_terms` 返回空列表。10 道中文问句里 4 道零词元、6 道零中文词，全部靠英文复合短语表硬撑。**

## 1. 先确认门禁（含中文模式）

| 门 | 实跑结果 |
| --- | --- |
| pytest | **2979 passed / 5 skipped / 0 failed** |
| gate | `GATE PASSED`，三模式：refs 18/4/2/4 · 0.475476、snippet 18/3/2/3、**zh 3/5** |
| ceilings | 7/7 |

**我自己复核了「中文门会红」这条**（不只采信报告）：签出 `0a554c6` 的 `policy.py` 后，`zh 3/5 → 1/5`，门禁逐题报 `zh-what-crates-exist lost file_hit`、`zh-which-dependency-directions lost file_hit`。**中文侧退化现在确实当场报警。**

## 2. 任务一：`目录` 的 code_intent 不对称——是真缺陷，但改了无收益

lead 的判断方向是对的，实测确认：

```text
asymmetric: 代码/源码/文件/函数/方法/类/模块/路径/目录/接口  均无对应英文项
目录: zh=general(code=True)  en=doc_intent(code=False)   <<< 语言翻转路由
文件: zh=general(code=True)  en=doc_intent(code=False)   <<< 语言翻转路由
路径: zh=general(code=True)  en=doc_intent(code=False)   <<< 语言翻转路由
模块: zh=general(code=True)  en=doc_intent(code=False)   <<< 语言翻转路由
```

4/4 组里，同一问题只换语种就翻转路由。中文 10 个**通用名词**全在 `QUERY_CODE_INTENT_MARKERS`，英文对应词全不在（英文表 29 项主要是 `.py`/`.rs`/`src/` 这类文件名与路径，天然无中文对应）。

**标注证据**：`目录` 的英文形态出现在**文档题** `doc-session-store-naming` 里，说明它不专属于代码意图；而 `函数` 出现在代码题 `subagent-delegation-digest` 里，是真代码词。

### 我改了真实代码让门禁裁决

把 `目录` 从表里移除后：

```text
zh-which-directory-each-stage   general -> doc_intent   ✅ 路由修正
file_hits = 3/5 -> 3/5                                  ❌ 零收益
gate: PASSED（refs/snippet 均不变）
```

**路由修好了，文件仍不命中。** 按 CHARTER「指标不变且未修掉症状」→ **已回滚，生产代码零改动**。

## 3. 找到真正的根因：中文查询分词缺失

顺着「路由对了为什么还是没命中」往下查，命中了一条比词表严重得多的事实：

```text
每个阶段哪些目录被允许存在      -> extract_terms = []        <<< 空！
检索里有什么规则                -> extract_terms = []        <<< 空！
会话存储在哪里实现              -> extract_terms = []        <<< 空！
规则                            -> extract_terms = []        <<< 空！
哪些依赖方向在 crate 之间被允许  -> ['crate']                 (只剩一个英文词)
文档通道如何加载章节            -> ['docs_channel','docs_channel.py','docs/','workflow','mechanism','overview']
工作区里有什么 crate            -> ['worktree_prior','vcs_worktree.py','index_cache','crate']
```

**10 道中文问句：4 道零词元，另 6 道零中文词。**

根因：`extract_terms` 用 `re.findall(r"[a-z0-9_]+", query_lower)` 抽原始词元，**对中文什么都不抽出**。中文能进检索，全靠那张写死的英文复合短语表（`"文档通道"→docs_channel`、`"工作区"→worktree_prior`）；表没覆盖到，词元列表就是空的。

**这正是 M3 修过的同一缺陷的另一半**：M3 给**章节**加了 CJK bigram（`docs_channel_loading`），章节可匹配了；但**查询词元**从来没加。

## 4. 试修：中文 bigram 进查询词元 —— 证伪

按 M3 的形状给查询加 bigram（整段 + 二元），走真实 `add_token` 规则（去重/停用词/16 词上限），跑真实入口：

| 题 | 修复前 | 修复后 |
| --- | --- | --- |
| `zh-what-crates-exist` | ✓ 名次 7 | **✗ 丢失** |
| `zh-which-dependency-directions` | ✓ 名次 7 | ✓ 名次 8 |
| `zh-which-directory-each-stage` | ✗ | ✗ |
| `zh-how-does-docs-channel-load` | ✗ | ✗ |
| `zh-why-core-cannot-be-named-core` | ✓ 名次 2 | **✗ 丢失** |
| **合计** | **3/5** | **1/5** |

**严重回归，丢 2 题。拒绝，不改生产代码。**

### 为什么（这是有价值的知识）

中文 bigram 把原本有效的英文信号**稀释**了：`工作区里有什么 crate` 原本靠 `worktree_prior`/`index_cache` 这些高区分度的英文词命中；加入 6 个噪声 bigram（`工作`/`作区`/`区里`/`里有`/`有什`/`什么`）后，这些 bigram 在 1825 个章节里到处都是（IDF 极低），却挤占了 16 词的配额，把有效英文词挤掉或压低。

**这与停用词污染是同一种病，只是从英文功能词换成了中文 bigram。**

### 探针可靠性说明（我自己的验证边界）

第一版探针直接 `append` bigram，绕过了 `_STOPWORDS`、去重和 `EXTRACT_TERMS_MAX`。我随后按真实 `add_token` 规则重写并重跑——**结果完全一致（3/5 → 1/5）**，所以这个回归不是探针实现造成的。

## 5. 两题的真实现状（分层）

| 题 | 路由 | 证据 | 深度 |
| --- | --- | --- | --- |
| `zh-which-directory-each-stage` | general（`目录` 挡住） | 0 | **词元层**：`extract_terms=[]`，池为空 |
| `zh-how-does-docs-channel-load` | doc_intent ✅ | 8 条 | **排序层**：无截断名次 83，top-8 被其他 docs 文件占满 |

第二题的 top-8 全是别的文档（`h21-acp-bridge.md`、`six-month-optimization-plan.md` …），目标是 `directory-conventions.md`。这不是通道没开，是同一批文档里排不出来。

**两题都不是改一个词表能解决的。** 第一题需要「中文查询能被切出有区分度的词」，第二题需要中文文档排序质量。

## 6. 任务三：第三处输入/输出侧缺陷——找到了，但形状不同于预期

lead 猜的是「`extract_terms` 截断变体在中文侧有对称问题」。实测更严重：**不是截断变体的对称问题，是整个中文查询分词缺失**（第 3 节）。

| 突破 | 缺陷位置 | 盲区原因 |
| --- | --- | --- |
| 停用词污染 | 输出侧 | 没人看查询词本身 |
| `what`/`which` 缺失（英） | 输入侧 | 同上 |
| `what`/`which` 缺失（中） | 输入侧 | 评测集无中文题 |
| **中文查询分词缺失** | **输入侧（更上游）** | 同上；且被复合短语表**部分掩盖** |

最后一条的隐蔽性更强：复合短语表让 6/10 的中文题"看起来能工作"，所以不查词元列表就不会发现另外 4 道是零词元。**局部兜底会掩盖整体缺陷。**

## 7. 状态

- **生产代码零改动**（`src/`、`tests/` 均无 diff）
- 三门全绿：pytest 2979 · gate PASSED（refs 18/4/2/4 · snippet 18/3/2/3 · zh 3/5）· ceilings 7/7
- 新增探针 6 个，全部调用真实入口/真实谓词
- 本轮**无指标进展**：中文 3/5 保持，英文件 18/20 保持

## 7.1 一处发现：跑门 1 时出现过的时序抖动（已记录，未处置）

第一次全量复跑出现 **1 failed**：

```text
FAILED tests/integration/test_runtime_fingerprint_large_repo.py
       ::test_runtime_fingerprint_stays_within_budget_on_large_dirty_repo
1 failed, 2978 passed, 5 skipped
```

查证结论：**时序敏感测试，与代码正确性无关，且非本轮引入**。

- 该测试断言 `fingerprint.elapsed_ms <= 2000.0`，并在内部 `git init` + 160 个文件 + 96 处改动，靠真实 `git subprocess` 计时；
- 全量套件并行跑时机器负载高，偶尔越过 2000ms 预算；
- **单跑连续 3 次全过**（14.22s / 13.64s / 8.03s），全量复跑也 2979 passed 自愈；
- 本轮对 `src/`、`tests/` **零 diff**（`git diff --stat 34d8188..HEAD -- src/ tests/` 为空），所以该失败不可能由本轮改动引入。

**没有去改这个测试。** 它是时间预算测试，改断言等于降低它的价值；正确处置是让它容忍机器抖动，那是独立议题，不属于本轮授权范围。记在这里供后续决定。


## 8. 需要人类决定 / 后续方向

1. **中文查询分词**需要新机制，且不能是 naive bigram（已证伪）。可行方向：只对「复合短语表未覆盖」的查询补 CJK 词元（避免稀释已达标的信号）——但这需要先有判断"是否已覆盖"的规则，属设计决策。
2. `zh-how-does-docs-channel-load` 是中文文档排序质量问题，与英文 `layout-stage-gate`（RANK_GAP）同类。
3. 符号层 5/6 零词元交集：维持原判定（需外部模型）。
