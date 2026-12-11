# M4 出口：WS-D 关闭（实验无效），WS-E 根因 A 合入

2026-12-11 · 起点 `86938ea` · 依据 [六个月规划](DOC_RETRIEVAL_SIX_MONTH_PLAN_2026-12-11.md) M4

**WS-D（文档排序质量）按停损规则关闭；WS-E 根因 A（符号词元边界）合入。** 全量 **2939 passed / 5 skipped / 0 failed**。

## 1. WS-D：三项实验均无效，关闭该流

目标 `doc-crate-inventory` 全池第 41 名，证据窗口 8，差 33 位。

| 实验 | 结果 | 判定 |
| --- | --- | --- |
| D1 标题权重 2.5x → 4x | 41 → **42**（更差） | 无效 |
| D2 标题路径权重 2.0x → 1x | 41 → 41 | 无效 |

正文覆盖诊断解释了原因：

```text
2.1 完整清单：body tokens=185，heading tokens=4
   命中 body 的查询词 = ['crates', 'workspace']
   命中 heading 的查询词 = []
```

该章节是**表格型正文**（`| # | 目录 | [package] name | ...`），正文只命中了 `crates`（复数）而查询给的是 `crate` 单数，且表格行里的 `dsh-domain` 等标识符没有形成有用 token。标题只有 4 个 token，加权重也只能让它更靠前一点点，无法跨越 33 位。

**按 M4.1「若三项实验均不能把目标带进证据 top8，关闭本流并写明排序质量上限」执行。未改任何排序代码。**

排序质量上限记录：在当前「BM25 over token counts + 固定 8 条证据窗口」机制下，表格型章节的正文与问句词形不一致（单复数、带连字符标识符）无法靠权重修补。要修需**词形归一**（stemming / 单复数合并），那是对全文生效的改动，应独立立项并单独 A/B。

## 2. WS-E 根因 A：合入

`scoring.py` 的符号匹配改为词元边界：

| | 修复前 | 修复后 |
| --- | ---: | ---: |
| `McpClient.Child` 的 symbol 分 | 3.9 | 3.9 |
| `reap_child` 的 symbol 分 | 1.4 | **2.5** |

公开入口效果（20 题，refs，冷语料）：

| | M3 | M4 + WS-E |
| --- | ---: | ---: |
| file | 15/20 | 15/20 |
| section | 2/10 | 2/10 |
| symbol | 2/9 | 2/9 |
| answer | 2/10 | 2/10 |
| mrr@8 | 0.352976 | 0.352976 |

**零回归**，两道已命中符号的**名次前移**：

| 题 | 符号名次 |
| --- | --- |
| `subagent-delegation-digest` | 4 → **3** |
| `mcp-child-reaping` | 7 → **6** |

symbol 分子不变是预期的：其余 5 道题属**根因 B**（同名字段继承父名），M5 的 D3 范围。

## 3. 过程中修掉的两个真实缺陷

这两条都是测试暴露的，不是我预先想到的，记录以备查。

**缺陷 1 · camelCase 在 lowercase 之后才拆**

原实现先 `part.lower()` 再拆驼峰，`McpClient` 因此永远拆不开。改为先拆后小写。修正后 `McpClient.Child → {mcpclient, mcp, client, child}`。

**缺陷 2 · 正则里 `\\s` 的转义**

`r"[._:/\\s]+"` 中的 `\\` 在原始字符串里表示**反斜杠和字母 s**，于是 `s` 成了分隔符，`Close` 被拆成 `Clo` + `eOutcome`。改为单反斜杠 `[._:/\s]`。修正后 `CloseOutcome::RefusedActiveTurn → {closeoutcome, close, outcome, refused, active, turn, refusedactiveturn}`。

**附带回归**：正则修好后，`terms=["process_user"]` 这类「查询词等于完整符号名」的情况不再命中，`test_scoring_overlay` 变红。补充规则：查询词等于**完整限定名或符号名**时仍算精确匹配。这条不是权宜，语义上正确——直接点名符号就该拿精确分。

## 4. 出口门核对

| 门 | 结果 |
| --- | --- |
| WS-D 三实验进 top8 | ❌ 全部无效，按规则**关闭该流**并记录上限 |
| WS-E 夹具与公开入口均无回归 | ✅ 零回归，两道名次前移 |
| 不靠放宽 `top_k_chunks` / 每文件上限 | ✅ 未触碰 |
| token 预算不变 | ✅ 各题 tokens_used 未超 1200 |

## 5. 给 M5 的输入

1. **根因 B 是 symbol 列剩下的全部**：5 道未命中题（`enqueue_response`、`consume`×2、`decode_zstd_file`、`main_with`、`ApprovalRegistry`）需逐题确认是根因 A 残留还是 B，再按 D3 实现限定名+kind 身份。
2. **词形归一（stemming）是 WS-D 的续作**，但需独立立项与 A/B，不与 WS-E 混。
3. 混合题仍 0 命中，按 M1 分层结论属文件层，不属本流。

## 6. 状态

- `src/` 改动：`chunking/scoring.py` 30 行
- 新增测试：`tests/unit/test_chunking_symbol_tokens.py` 8 项
- 全量：2939 passed / 5 skipped / 0 failed
