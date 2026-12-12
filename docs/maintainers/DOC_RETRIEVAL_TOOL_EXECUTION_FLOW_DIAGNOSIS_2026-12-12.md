# `v2-tool-execution-flow` 章节召回缺口：分层诊断

2026-12-12 · 起点 `0e73112` · MANAGER 第 19 轮 · **只诊断，零代码改动**

> 探针：[`probe_tool_execution_flow.py`](../../artifacts/doc_retrieval_replay/probe_tool_execution_flow.py)

## 0. 结论先行

| 臂 | 查询 | 判定 | 关键数字 |
| --- | --- | --- | --- |
| A | `what are the steps of a tool execution` | **EVIDENCE_LOST（SECTION_GAP）** | 目标章节全池第 **20/99** 名，距第 8 名 **+1.2831（+29%）**；仅匹配 1 个词元 `tool`，目标文件在 evidence 与 candidate_files 中完全缺席 |
| B | `how does a tool call get validated, approved and executed` | **HIT（DELIVERED）** | 目标章节真实管线 evidence **第 1 位**、文件 `candidate_files` **第 1 位**；直调第 1/161 名，领先第 8 名门槛 **12.0172** |

**归类：B-only（措辞敏感）。** 与此前背景一致：B 臂修复后从 EVIDENCE_LOST 变为 DELIVERED，本轮复核为 **files#1**（优于旧记录的 #5，doc-self 配额已足够）。

**不是 ZERO_OVERLAP**：目标章节正文含 `tool`(2)、`call`(1)、`validate`(1)、`execute`(1)、`approval`(1)；A 臂能命中 `tool`，只是词元覆盖太少（1/3）。
**主因是跨文件覆盖压制，不是同文件竞争**：A 臂同文件内仅 `5.1 概念定义`（#16，4.6620）压过目标（#20）。真正占满 evidence 前 8 位的是归档计划文档（`dsh-rust-three-worktree-development-plan.md` 出现 5 次、`dsh-rust-implementation-plan-v2.md` 出现 2 次），它们同时匹配 `tool`+`execution` 两个词元。

## 1. 目标与查询词元

| 项 | 值 |
| --- | --- |
| case | `v2-tool-execution-flow` |
| 目标文件 | `docs/dsh-rust-architecture-v2.md` |
| 目标章节 | `8.2 标准执行流程`（line 389-426，`weighted_len=155`） |
| A 查询 | `what are the steps of a tool execution` → `steps, tool, execution` |
| B 查询 | `how does a tool call get validated, approved and executed` → `tool, call, get, validated, validate, approved, approve, executed, execute` |

目标章节 heading（中文）：`标准/准执/执行/行流/流程/标准执行流程`——与两条英文查询的共享面都为 **0**；全部命中都在英文正文的流程图与规则中（`Model proposes Tool Call … Validate schema … Policy check … Approval required?`）。

## 2. A 臂：单词元命中，被双词元跨文件章节压垮

- 目标章节：直调第 20 名，`matched_terms=['tool']`（1 个）。`steps` 与 `execution` 在正文出现 **0 次**（正文同义表述为 `persist` 5 次、`审批` 4 次、中文「执行流程」标题）。
- 同文件内压过者：`5.1 概念定义` 第 16 名（4.6620，mt=`['tool']`，匹配数同样是 1，仅靠长度归一化领先 0.2758）。
- 跨文件压制者（真实管线 evidence 前 8）：`R2-03 Tool Execution Journal`、`Developer C — Tool Execution & …`、`总体决策`、`必须冻结的内容`、`Developer A — Runtime Architecture…` 等，mt 多为 `['tool','execution']`（2 个词元）。
- 与第 8 名差值：直调口径 +1.2831（4.3862 vs 5.6693）；真实管线口径目标文件未进 evidence，**无可比分数**（只能记为「不在 top-8」）。

判别信号缺口：`steps` 与 `execution` 需要映射到正文里的 `persist/审批/流程` 或标题。A 臂概念映射 `applied={}`（零扩展），缺这座桥。

## 3. B 臂：四词元命中，断层领先

- 目标章节直调第 1 名，mt=`['tool','call','validate','execute']`（4 个），分数 21.0477，是第 8 名门槛（9.0305）的 2.3 倍，领先 **12.0172**。
- 真实管线：evidence 第 1 位（分数 0.03252247），`candidate_files` 第 1 位。**DELIVERED，优于背景记录的 files#5。**
- 同文件其余章节（`5.2 Turn 状态` #4、`5.1 概念定义` #6 等）匹配数 2-3 个，分数差都在 8 分以上，非竞争威胁。

## 4. 定性

1. **与三方死结（4.2）无关**：两臂路由干净（`enabled=True`），无 prior 参与；A 臂失败发生在已开启的文档通道内部，是章节排序缺口。
2. **与语义鸿沟（4.1）部分同源**：A 臂 `steps/execution` ↔ 正文 `persist/流程` 的鸿沟真实存在，且概念映射在 A 臂**未触发**（`applied={}`，查询词 `steps/execution` 不在映射键中）。但「判别信号不足」比「零交集」准确：A 臂有 1 个真实命中，只是被 2 词元命中跨文件章节压制。
3. **与 `reuse-crate-count`（第 16/17 轮）的差异**：那一例是同文件 24 节共享一个高频 token；本例同文件内只有 1 节领先目标，压制发生在跨文件层面。补同文件去重（已证伪 D1）对此题无效。

## 5. 处置

**只诊断，不修复，不立项。** 理由：

- B 臂已断层命中（第 1 名），机制本身可用；A 臂的修法（给 `steps/execution` 增加概念映射，或按正文动词扩桥）是全局查询侧语义变更，需要先量化噪声面（`execution`/`steps` 是高频通用词，误伤面未经测量）。这是独立一轮，需 lead 授权。
- 本组已在 KNOWN_CEILINGS §3.5 按 B-only 登记归档（`564d312`），本轮读数与之**一致，无差异需要指出**；`para` 分层计数复核不变（`both=2 a_only=3 b_only=4 neither=2`）。

## 6. 门禁（串行，CHARTER §3.0；结果见 PROGRESS 第 19 轮）

本轮零代码改动（`src/`、`tests/` 零 diff）。探针与本文档为唯一交付物；三道门串行执行：门 1 → 门 2 → 门 3。

## 7. 复跑

```powershell
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\probe_tool_execution_flow.py
```
