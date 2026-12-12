# 符号题 chunk 截断：上限不是杠杆，预算 + 全局分数才是

2026-12-12 · 起点 `bd06667` · 承接第 35 轮「同文件压制」定性

**七道符号题的目标 chunk 都存在于索引、都能在单文件宽池排出名次（第 9–136 名），但真实管线最终 chunks 全部缺席。判别实验把「每文件上限」排除，把「token 预算 + 全局分数名次」定为真实闸门。**

## 1. 目标 chunk 在单文件宽池的名次（top500，无 cap）

| 用例 | 目标符号 | 文件内名次 | symbol 分 | 本文件内压过它的兄弟 |
| --- | --- | ---: | ---: | --- |
| `approval-registry-ttl` | `ApprovalRegistry` (type) | **9** | 2.5 | `tests.pending_request_is_denied_not_waited_on`、`tests.consume_rejects_expired_approval` |
| `jsonl-tail-policy` | `TailPolicy` (type) | **15** | 0.0 | 两个 `tests.*` |
| `cli-entry-assembly` | `main_with` | **17** | 0.0 | `Invocation.Sessions`、`list_sessions`、`search_sessions` |
| `writer-backpressure` | `enqueue_response` | **20** | 3.9 | `outbound_response_queue_full`（17.0） |
| `legacy-zstd-decode` | `decode_zstd_file` | **22** | 2.5 | `decode_one_frame`、`ZstdFrameError…DecodeFailed` |
| `mixed-approval-doc-and-code` | `consume` | **133** | 0.0 | `DomainError::ApprovalDigestMismatch` 系列 |
| `approval-digest-enforced` | `consume` | **136** | 0.0 | `tests.consume_rejects_changed_digest`（19.1） |

两个 `consume` 用例的 symbol 分为 **0.0**：查询里的 `rejects/approval/digest/changed` 没有一个出现在 `consume` 这个名字里。其余五题得分来源是 `file_prior + path + module`，symbol 项只在 `writer-backpressure`/`ApprovalRegistry`/`decode_zstd_file` 上非零，而这三者仍被更贴词的兄弟压住。

## 2. 真实管线最终 chunks：七题全缺席

在 top8 与 top400 两种文件池下，七题的目标 chunk 都未进入最终 `candidate_chunks`（`symbol_chunk_rank=0`）。所以不是文件没投递，是 chunk 层被挤掉。

## 3. 判别实验：谁在截断

固定真实文件候选与词元，只动 chunk 选择参数：

```text
A  top_k=24  cap=3   预算=1200  多样性开
B  top_k=24  cap=40  预算=1200  多样性开     ← 只放宽每文件上限
C  top_k=24  cap=40  预算=1200  多样性关
D  top_k=200 cap=40  预算=1200  多样性开
```

| 用例 | A | B | C | D |
| --- | --- | --- | --- | --- |
| `writer-backpressure` | — | — | **#20** | — |
| `legacy-zstd-decode` | — | — | — | **#40** |
| 其余五题 | — | — | — | — |

读法：

1. **每文件上限不是闸门。** B 把 cap 从 3 提到 40，七题全无变化；真实默认下每文件实际只选出 2–3 条，cap 根本没有触顶。这与之前「cap 实验零收益」一致，此处再次定量确认。
2. **token 预算 1200 是硬闸门。** 所有臂的 `budget_used` 都卡在 1094–1200 之间，说明窗口是被预算填满而不是被名额填满。
3. **真正的排序闸门是全局分数。** 唯一在 C 臂进窗的 `writer-backpressure` 目标分 13.76，且该臂把 `unique_files_in_chunks` 压到 1，等于用掉整个窗口换一个文件；`legacy-zstd-decode` 目标分 6.97，要到 top_k=200、cap=40 才排到第 40 位——而预算 1200 只能容纳约 40–45 条 chunk。**目标分数低于窗口内可容纳的最低分**，这是分数问题，不是参数问题。

## 4. 与已归档结论的关系

- 第 35 轮（`0c432e1`）说「同文件压制」——机制正确，但容易读成「放宽同文件上限就能救」。本实验否掉了那个读法。
- `KNOWN_CEILINGS` 里「cap=2 破坏负样本、cap=3 零收益」这次得到了正面解释：cap 从来不是有效杠杆。
- 这一层的真实约束是 **token 预算 × 全局分数名次**。要改它必须动预算形状或分数公式，两者都会改变现有已命中项的窗口占用，属于全局排序改动，不是窄修。

## 5. 结论

七道符号题的首次丢失层统一为：**chunk 窗口的全局分数排序**（目标分 6.97–18.1，窗口预算 1200 token，可容纳约 14–45 条）。其中两题（`consume` ×2）更靠前一层——`symbol` 分为 0，查询词与符号名字面零交集，属语义鸿沟，与 `KNOWN_CEILINGS` 的既有判定同源。

**处置：归档，不再以「放宽每文件上限」或「调预算」立项。** 前者已两次定量否证；后者会挤占已命中项，与前几轮「放宽即回退」同型。

## 6. 复跑

```powershell
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\probe_symbol_wide.py
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\probe_chunk_gate.py
```
