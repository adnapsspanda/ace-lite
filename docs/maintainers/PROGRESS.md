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
