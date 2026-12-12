# `v2-capability-session-storage` 章节召回：分层诊断

2026-12-12 · 起点 `ca63660` · MANAGER 第 20 轮 · **只诊断，零代码改动**

> 探针：[`probe_capability_session_storage.py`](../../artifacts/doc_retrieval_replay/probe_capability_session_storage.py)

## 0. 结论先行

| 臂 | 查询 | 判定 | 关键数字 |
| --- | --- | --- | --- |
| A | `which session and storage capabilities are supported` | **已投递（贴边）** | 目标章节真实管线 evidence **第 4 位**（mt=`session,storage,存储,能力`），文件 `candidate_files` **第 8 位** |
| B | `what does the product support for sessions and persistence` | **EVIDENCE_LOST（跨文档竞争）** | 目标文件在 evidence 中缺席、文件名次 0；直调第 **183/531** 名，距第 8 名 **+6.8709（+243%）**，仅匹配 `session` 1 个词元 |

**归类：A-only。** 与旧预期（A 失败/B 成功）相反——当前形态是 A 成功、B 失败，与 lead 补充复测一致，我的读数逐项相同。

**口径差异已标注（任务要求 2）**：A 臂直调第 2 名（17.6924）与真实管线第 4 名方向一致，但名次不同，因为真实管线走融合后端 `mirror_fts5_bm25+python_bm25`，直调是单通道口径；B 臂直调第 183 名与真实管线缺席方向一致。**结论一律以真实管线为准，直调只作相对核对。**

## 1. 目标与词元

| 项 | 值 |
| --- | --- |
| case | `v2-capability-session-storage` |
| 目标文件/章节 | `docs/capability-matrix.md` :: `二、Session、模型与存储`（line 39-57，`weighted_len=361`） |
| A 查询词元 | `session, storage, capabilities, capability, supported, support` + 概念扩展 `会话/存储/能力` |
| B 查询词元 | `product, support, sessions, session, persistence` + 扩展 `会话/持久化` |

目标章节 heading 含 `session` 与 `存储`；正文含 `session`(5)、`storage`(3)，但 **`persistence`/`持久化`/`product` 出现 0 次**。正文是能力矩阵表（场景/入口/平台/状态），高频词是 `test/cli/packages/windows/cargo`。

## 2. A 臂：已投递，但贴边（文件第 8 位，第 8 名）

- 真实管线 evidence 第 4 位，分数 0.029828，第 8 名门槛 0.027289——章节本身在 evidence 内有 0.0025 的余量；
- 文件在 `candidate_files` 第 8 位（最后一席），**贴边投递**：evidence 分和文件分是两套账，文件层只差一位就会 RECALL_MISS；
- 直调口径第 2 名（17.6924，领先第 8 名门槛 7.0574），说明章节层信号很强（4 词元命中：标题 `session+存储`、正文 `session+storage`），贴边发生在**其他文件**（`session-store` 代码文件占 candidate 前列）的文件层竞争，不在章节层；
- 同文件其余章节最高仅第 120 名，无同文件竞争。

## 3. B 臂：跨文档竞争 + 判别信号缺失

- 真实管线：目标文件不在 evidence、不在 candidate_files。evidence 前 8 主要是 archive/plans（`dsh-rust-three-worktree-development-plan.md` 出现 3 次含 `Persistence & Re…`、`M4 — Product Expansion`）与其他文档；
- 压制来源是 `persistence`：计划文档正文/标题里 `persistence` 是高频词且与 `session` 共现，单点命中多词元；目标章节 `persistence` 0 次、`product` 0 次、`会话/持久化` 扩展在正文也无命中，只剩 `session` 1 个词元（章节层第 183 名）；
- B 臂还差的判别信号：**① `persistence` 与目标章节 `storage/存储` 的等价桥**（概念映射现有 `persistence→持久化`，但章节用的是 `storage/存储`，桥对不上）；**② `product` 的落点**（章节的同义表达是能力矩阵表头「状态/已验证」，无 product 词）。

## 4. 定性

1. **与三方死结（4.2）无关**：两臂路由干净（`enabled=True`，后端 `mirror_fts5_bm25+python_bm25`），无 prior 争论。
2. **与语义鸿沟（4.1）部分同源**：B 臂 `persistence/product` ↔ 目标章节 `storage/状态矩阵` 无词元交集（`session` 本身有交集），属于「概念等价未桥接」而非全域零交集。A 臂的 `storage→存储`、`capabilities→能力` 桥接是 A 臂成功的原因，互为镜像证据。
3. **A-only 定性成立，且与 `tool-execution-flow`（第 19 轮 B-only）方向相反**——同一机制（概念映射桥接数量）在两个方向都成立。

## 5. 处置

**只诊断，不修复，不立项。** 真正的修法（`persistence→存储` 等价桥）是概念映射扩表，属全局查询侧语义变更，需先量化噪声面（`persistence` 在 plans 文档中高频，扩桥可能把 plans 抬得更高反而更糟，需要四臂消融）。这与第 15/18/19 轮「不补桥，先量化」的既定纪律一致。

建议登记（等 lead 裁决，本文档不自改 ceilings）：`v2-capability-session-storage` = A-only；A 贴边投递（文件第 8），B 因 `persistence/product` 缺等价桥而跨文件落榜。

## 6. 门禁（串行，CHARTER §3.0；结果见 PROGRESS 第 20 轮）

本轮零代码改动（`src/`、`tests/` 零 diff）。三门串行：门 1 → 门 2 → 门 3。

## 7. 复跑

```powershell
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\probe_capability_session_storage.py
```
