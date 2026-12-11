# 突破 2：`what` / `which` 不在文档标记表里

2026-12-11 · 起点 `77936cc` · 承接 MANAGER「文档通道默认关闭」的发现

**三道文档题失败的全部原因：它们的问句以 `what` / `which` 开头，而 `strong_doc_markers` 只收了 `how` / `why`。** 补齐后 file 16→**18**、answer 3→**4**、mrr 0.400476→**0.475476**，零回退。

## 1. 怎么找到的：从一个数字矛盾入手

MANAGER 的分层表里有一处矛盾：`doc-crate-inventory` 的**章节在全池第 15 名，文件却排第 158 名**。章节排得这么好，文件为什么这么差？

探针实测四道题的策略：

```text
doc-crate-inventory        general      docs_w=0.0  docs_enabled=False
doc-dependency-direction   general      docs_w=0.0  docs_enabled=False
doc-lib-rs-rules           general      docs_w=0.0  docs_enabled=False
core-crate-naming          doc_intent   docs_w=1.35 docs_enabled=True   <- 唯一命中的
```

**三道题的文档通道整个是关的**（`docs_w=0.0`）。所以「章节第 15」和「文件第 158」并不矛盾——章节名次是绕过路由直接加载算出来的，而真实管线里通道根本没开。

## 2. 为什么只有 `core-crate-naming` 进去了

看这两句问法的差别：

```text
why can the core crate not be named core...        -> doc_intent   ✓
what crates exist in the workspace                 -> general      ✗
which dependency directions... are allowed         -> general      ✗
```

`strong_doc_markers` 的清单里：

```python
"how ", "why ", "architecture", "design", "mechanism", "workflow",
"principle", "overview", "explain", ... 中文项 ... "docs", "readme", ...
```

**只有 `how ` 和 `why `，没有 `what ` 和 `which `。**

四道失败题里三道以 `what`/`which` 开头。这不是排序问题、不是召回问题、不是语义问题——**是问句词表缺了两个最常见的疑问词**。

## 3. 修复

在 `strong_doc_markers` 加入 `"what "` 和 `"which "`（带尾空格，避免匹配 `whatever` 之类）。

下游守卫保持原样，仍然优先：

- 定位类问题（`where` / `defined` / `implemented` / `located`）仍走 `general`
- 缺陷类问题仍走 `bugfix_test`
- `code_intent` 仍强于疑问词

## 4. 效果

| | file | section | symbol | answer | mrr |
| --- | ---: | ---: | ---: | ---: | ---: |
| 修复前 | 16/20 | 4/10 | 2/9 | 3/10 | 0.400476 |
| 修复后 | **18/20** | 4/10 | 2/9 | **4/10** | **0.475476** |

**file +2，answer +1，mrr +18.7%，零已命中项丢失。**

`refs` 与 `snippet` 双模式均通过，回归基线已更新到新水位。

## 5. 一处测量教训

我先用「模拟路由」的探针测过这个改动，结果是 `what+which` → file 18、零回退。**但那个探针的基线是 15/20，不是真实的 16/20。**

探针自己实现了一份路由逻辑，只判断策略名，不产生 `source` 字段，因此绕开了代码偏向 prior 的差异——这已经是本轮第二次踩同一个坑（上一次是 `named_document_injection.py`）。

**所以这次改用「直接改真实谓词，让回归门裁决」**，不预先模拟。结果真实路径上确实是 18/20，与探针方向一致但数值不同。

教训：**任何自己重写路由/策略逻辑的探针都不可信**，必须改真实代码或用真实入口。

## 6. 这道题为什么不是 `doc-lib-rs-rules`

`doc-lib-rs-rules`（`what are the rules for lib.rs in a crate`）仍然落在 `general`——因为 `lib.rs` 触发 `code_intent`，那是比疑问词更强的守卫。

它需要的是**另一条路径**（点名文件的文档题），而那条路径被 `source` 门控锁着，已在前几轮记录。测试里专门写了一条断言固定这个行为，避免误以为它被这次修复覆盖。

## 7. 剩下 2 题

| 题 | 状态 |
| --- | --- |
| `doc-lib-rs-rules` | 需 `source` 门控修复，被两道误判代码题锁着 |
| `layout-stage-gate` | 分层 RANK_GAP，无截断名次 150 |

file 18/20 是本项目迄今最好水位。

## 8. 验证

| 门 | 结果 |
| --- | --- |
| 全量测试 | **2952 passed / 5 skipped / 0 failed** |
| 回归门 | `GATE PASSED`，refs + snippet 双模式零回退 |
| 上限复核 | 7/7 复现 |

新增 `tests/unit/test_policy_question_words.py` 9 项，覆盖 `what`/`which` 路由、定位类守卫、缺陷类守卫、显式策略优先。**无修复时 3 项红**。

## 9. 两个「词表缺陷」的共性

这两次突破有同一个形状：

| 突破 | 缺陷 | 位置 |
| --- | --- | --- |
| 停用词污染 | 查询词里的功能词进了 BM25 | 查询**输出**侧 |
| `what`/`which` 缺失 | 疑问词不在文档标记表 | 查询**输入**侧 |

**前六轮的 14 种手段全都在排序/召回/路由的中间层调，没有人检查查询词进出两头是否被正确处理。**

这条经验写在这里，供后续优先检查同类位置。
