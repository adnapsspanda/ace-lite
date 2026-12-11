# M5 出口：符号层根因定性为语义鸿沟，D3 判定已落地，不强行改打分

2026-12-11 · 起点 `8675e77` · 依据 [六个月规划](DOC_RETRIEVAL_SIX_MONTH_PLAN_2026-12-11.md) M5

**M5 的核心发现：5/6 未命中符号与查询词零词元交集，这是语义鸿沟，不是打分或词形问题。** 三个实验方向全部证伪，按停损规则不合入打分改动。D3 的判定语义已在 M1 落地并被验证。全量 **2939 passed / 0 failed**，`src/` 本轮零改动。

## 1. 逐题定性：全部「池内深度不足」

| 题 | 目标符号 | 文件内名次 | 池 | 公开结果里是什么 |
| --- | --- | ---: | ---: | --- |
| `approval-registry-ttl` | `ApprovalRegistry` | 14 | 305 | `tests.pending_request_is_denied_not_waited_on` 等 |
| `cli-entry-assembly` | `main_with` | 24 | 400 | `list_sessions`、`search_sessions` |
| `writer-backpressure` | `enqueue_response` | 25 | 400 | `outbound_response_queue_full`、测试符号 |
| `legacy-zstd-decode` | `decode_zstd_file` | 97 | 151 | `decode_one_frame`、`ZstdFrameError.*` |
| `jsonl-tail-policy` | `TailPolicy` | 111 | 275 | `JsonlEventStore.TailPolicy`（字段） |
| `approval-digest-enforced` | `consume` | 247 | 305 | 全是 `tests.consume_*` |

符号**全部可发出**（emittable），只是名次深。

## 2. 三个实验方向，全部证伪

### 实验 1 · 同文件内 `tests.*` 符号惩罚

假设：测试符号挤占实现符号。`tests_path_penalty` 只看文件路径，同文件内的 `tests.xxx` 不受影响——这确实是个缺口。

结果：惩罚**生效了**（p=4 时 `tests.notification_queue_full_*` 被挤出 top3），但**目标符号仍不进来**。因为目标自己的分数就低（`writer-backpressure` 的 `enqueue_response` 只有 11.2 分、第 25 名）。

更关键的反证：`legacy-zstd-decode` 池里**测试符号数为 0**，同样未送达。测试符号不是主因。

### 实验 2 · 词形归一（stemming）

假设：`response`/`responses`、`queue`/`queued` 的词形不一致导致漏匹配。

结果：stem_hits **全为 0**（`approval-registry-ttl` 为 1）。词形不是瓶颈。

### 实验 3 · 词元交集直接度量（决定性）

| 符号 | 词元 | 与查询词的交集 |
| --- | --- | --- |
| `enqueue_response` | {enqueue, response} | **NONE** |
| `consume` | {consume} | **NONE** |
| `TailPolicy` | {tail, policy, tailpolicy} | **NONE** |
| `decode_zstd_file` | {decode, file, zstd} | **NONE** |
| `main_with` | {main, with} | **NONE** |
| `ApprovalRegistry` | {approval, registry, …} | `approval` |

**5/6 零交集。** 问「how does the cli wire config, profile and sessions together at startup」时，符号叫 `main_with`——任何基于词元重叠的打分都不可能把两者连起来。

## 3. 为什么不合入任何打分改动

这是**语义鸿沟**：自然语言问句与代码标识符之间没有共享词汇。可在有界代价内尝试的手段（词元边界、词形归一、测试符号惩罚）已全部实测无效。剩下的路是嵌入/学习排序，属新机制，不是 M5 范围内能安全落地的改动，且 M4 已冻结权重类旋钮。

按规划 M5 停损：「实验无净增只留探针不合入」。三个探针已提交，`src/` 零改动。

## 4. D3 已落地（M1 完成，本轮回验）

规划 M5.1 要求「实现限定名+kind 身份判定；字段命中不再冒充类型」。这在 M1 已完成并在本轮再次验证：

```text
jsonl-tail-policy 诊断输出：
  TailPolicy: same_tail_different_symbol:JsonlEventStore.TailPolicy
```

公开入口返回的仍是 `JsonlEventStore.TailPolicy`（字段），gate **判红并给出原因**，不再冒充类型命中。这条是 D3 的核心收益，已成立。

规划 M5.1 还要求「父名匹配改为独立、封顶、默认关的诊断特征」——由于父名匹配从未作为加分特征存在（只是排序结果的自然现象），无需实现开关。

## 5. 混合题（WS-F）

M1 已定性：`mixed-core-naming-and-impl`、`mixed-layout-gate-and-script` 的失败在**文件层**（含文档腿），不属符号层。M3/M4 后 `mixed-layout-gate-and-script` 已文件命中（第 3），但章节仍缺席——与 WS-C 同一约束：文件层第 3、章节层无余量。

`layout-stage-gate`（脚本文件级缺席）按 M1 结论单列，不混入文档流。

## 6. 出口门核对

| 门 | 要求 | 结果 |
| --- | --- | --- |
| M5 符号列严格提高 | 限定名口径下较基线提高 | ❌ **未达成**：2/9 不变。根因是语义鸿沟，非判定问题 |
| v1+v2 双模式零已命中项丢失 | 无回退 | ✅ 未改动任何行为，自然成立 |
| D3 判定语义落地 | 字段不冒充类型 | ✅ 已完成（M1） |
| 缓存新增字段同步 | 有新增须进缓存键 | ✅ 本轮无新增 |

## 7. 结论与给 M6 的建议

1. **符号列 2/9 是当前机制的真实上限**，与文档层的 41 名同类：不是某个 bug，是「词元重叠」这一整套机制对自然语言问句的天花板。
2. **M6 的扩仓门应判定为不通过**：规划 M6.2 要求「v2 留出集上 section 列有净增」才允许跨仓复测。v2 的 11 题在强制文档通道下 file 仅 2/11，section 列没有净增依据。
3. 若要突破符号层，需要**嵌入或学习排序**，属新立项（规划已把 λ/窗口/FTS 上限全部冻结，不宜在现有机制上加剂量）。
4. **可发布的结论是本仓库已验的部分**：M3 的中文分词修复（file 14→15、`doc-dependency-direction` 321→2）是真实、可复现、零回退的收益。

## 8. 交付物

- [m5_symbol_classify.py](../../artifacts/doc_retrieval_replay/m5_symbol_classify.py)：逐题定性（可发出性、名次、同尾竞争者、公开结果）
- [m5_test_symbol_penalty.py](../../artifacts/doc_retrieval_replay/m5_test_symbol_penalty.py)：测试符号惩罚四臂
- [m5_morphology_probe.py](../../artifacts/doc_retrieval_replay/m5_morphology_probe.py)：词形归一探针
- 本文档

`src/` 零 diff，全量 2939 passed / 5 skipped / 0 failed。
