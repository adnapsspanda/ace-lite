# 章节送达三题分层（doc-crate-inventory / dependency-direction / stage-gate）

2026-12-12 · 起点 `b628722` · **只诊断 + 一次上限试探（无增益，已回滚），`src/` 零 diff**

## 结论先行

三题的文件都已投递，章节未命中不是同一断点：

| 题 | Python 直调 | FTS5 | 融合 evidence（窗口 8） | chunk / 门禁判定 |
| --- | ---: | ---: | --- | --- |
| `doc-crate-inventory`（真值 §2.1 58–74） | #8 | #20 | #13（不在证据窗） | 目标文档在文件窗第 2，但 §2.1 chunk 不在最终 chunks |
| `doc-dependency-direction`（真值 §3 90–126） | 子节 §3.1 #1 | §3.2 #4 | §3.2 #1；父 §3 不在证据 | 父章节 chunk `90–156` 从未被选入；子节 chunk 也没有覆盖父范围 |
| `doc-stage-gate`（真值 §7 317–354） | 父节 #3 | 首个命中子节 §7.1 #2 | §7.1/§7.3 在证据，父节不在 | 最终 chunks 有 §7.1/§7.3 子节，但门禁要求 chunk 覆盖 `317–354`，子节 `319–332`/`337–340` 不覆盖 |

门禁的 `section_hit` 不是“标题出现即可”：它要求最终 chunk 的行范围完整覆盖真值范围（`artifacts/doc_retrieval_replay/gate.py:247`）。因此：

- `inventory` 的 §2.1 在 fused evidence 第 13，被 8 窗口切掉；这是融合排序与同文件多节竞争，不是索引或路由缺口。
- `dependency` 的 Python 排名首位是子节 §3.1（92–109），FTS 首位也是子节/兄弟节；父节 §3（90–156）本身没有作为独立 chunk 被选中，且没有任何已选 chunk 完整覆盖 90–126。
- `stage-gate` 的父节 §7 在 Parser 中是 `317–354` 的完整 section 符号，子节 chunk 已进最终结果，但都不覆盖父范围；这是 chunk 粒度与门禁覆盖判据之间的结构性错位，不是简单调权重能解决的问题。

## 试探：Markdown section 每文件上限 2→3

在 `doc_intent` 策略中临时加入 `markdown_section_per_file_limit=3`（默认 2），四模式门结果与基线完全一致：

```text
refs/snippet file=19/20 section=5/10(refs)/4/10(snippet) answer=5/10(refs)/4/10(snippet) mrr=0.54006
```

**零增益**，已回滚。原因是上限不是当前瓶颈：目标父章节要么未进 fused evidence 窗口，要么其 chunk 未被原始分数带进 preselect；放宽每文件条数不会改变这两层的相对排序。

## 定性

- `inventory`：融合排序层（Python #8 → FTS #20 → 融合 #13）的同文件竞争；与 ceilings 记录的“全池第 8”是 Python 口径，不等同于真实 fused evidence。
- `dependency` / `stage-gate`：父章节 chunk 的覆盖/选入问题。它涉及 section chunk 生成、每文件上限、preselect 与多样性选择的组合，不是一个已证伪的单参数旋钮。
- 三题均不应通过放宽 doc-self 配额或全局权重修复；那类改动此前已实测造成两题 file 回退。

## 后续修复（2026-12-12）

三层名次实测后确认父章节加分被错误归属：父 chunk 完整包含多个证据子行时，旧逻辑选择行距最近的子行并按该子行覆盖率缩放，导致父节加分远低于其最佳子节。现按文档内最佳排名的包含证据行归属，覆盖率仍按重叠行数/父 chunk 行数计算，整篇文档 chunk 不会因此获得满额。

同时试探了两项放行：

| 试探 | 结果 | 处置 |
| --- | --- | --- |
| 有章节证据的 chunk 免 token 预算 | 无额外收益 | 不保留 |
| 有章节证据的 chunk 免每文件上限 | `snippet` 的 `mcp-child-reaping` 丢失 symbol_hit（2→1） | 回滚 |

保留的只有证据归属修复。四模式门禁与基线一致：`refs 19/20 · section 5/10 · answer 5/10 · mrr 0.535893`，`snippet section 4/10`，`zh 4/5`，`para neither=1`；ceilings 7/7；全量 3032 passed。

这说明父节排名问题已从“加分被算小”收窄为真正的全局选择竞争，不能再通过扩大上限或预算绕过。

## 处置

归属修复已合入；三题的 section 未命中仍按融合证据窗、父 chunk 全局选择与排序竞争归档，不再改生产代码。

## 复跑

```powershell
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\probe_section_delivery.py
```
