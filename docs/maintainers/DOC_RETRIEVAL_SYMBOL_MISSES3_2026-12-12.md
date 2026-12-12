# 三道符号未命中复核：文件已进前八，目标符号被同文件兄弟压制

2026-12-12 · MANAGER 第 35 轮 · **只读复核，零代码改动**

> 探针：[`probe_symbol_misses3.py`](../../artifacts/doc_retrieval_replay/probe_symbol_misses3.py)（初版键名误读 `symbols`，已修正为生产字段 `candidate_chunks[].qualified_name`；结论以修正后口径为准）

## 逐题实测（冷语料 5583019，真实 `run_plan`）

| case | 目标符号 | 文件宽池名次 | 文件 top8 名次 | 目标符号在 chunks（宽池400/top8） | 同文件入选兄弟符号 |
| --- | --- | ---: | ---: | --- | --- |
| `writer-backpressure` | `enqueue_response`（writer.rs） | **1**（分 26.3） | **1** | 均无 | `outbound_response_queue_full`、测试符号等（refs）；snippet 含 `Err.TrySendError::Full.Outbound::Response` |
| `approval-registry-ttl` | `ApprovalRegistry`（approval.rs） | **6**（分 14.11） | **6** | 均无 | refs：`tests.pending_request_is_denied_not_waited_on`、`tests.consume_rejects_expired_approval`、`ApprovalRequest` |
| `legacy-zstd-decode` | `decode_zstd_file`（legacy_zstd.rs） | **8**（分 13.23） | **8** | 均无 | `decode_one_frame`、两个 `ZstdFrameError…DecodeFailed` 变体 |

注：文件宽池 pool_returned 在 auto 下为 88–151 行（top_k=400 请求值，实际候选池即该数）；`legacy` 文件第 8 名贴边。

## 首次丢失层

三题同型：**被同文件其他符号压制（chunk 选入层）**。

- 文件层全部成功（1/6/8 名进 top8，文件分中 symbol 分量分别为 18.5 / 5.25 / 5.0，词元交集有效——此三题 diag 原为空、与零交集 6 项不同）；
- 目标符号在宽池 chunks（24 行）与 top8 chunks 中**均未出现**，同文件仅 3 个兄弟 chunk 入选；
- 同文件符号池极大（writer.rs `symbol_count=297`），每文件 chunk 配额为 3，目标符号的 chunk 分低于兄弟符号（其 `qualified_name` 与查询词的表面重叠反而更多，如 `outbound_response_queue_full` 含 queue/response 两词）。

不是「未选入候选池」（文件已进池并居前列），不是「词元交集失效」（文件 symbol 分证明交集有效），而是**文件内 chunk 竞争**。

## 处置

按 lead 要求只报告事实：不试探配额/权重改动。三题首次丢失层均为「被同文件其他符号压制」，与已归档的同文件竞争族同源；文件层贴边者（`legacy` 第 8 名）另叠加文件投递风险。
