# M1 出口：测量尺子已修准

2026-12-11 · 起点 `1d8e764` · 依据 [六个月规划](DOC_RETRIEVAL_SIX_MONTH_PLAN_2026-12-11.md) M1

**M1 三项交付全部完成，出口门通过。** 限定名误判红例成立，v2 题集冻结入库（4 份不同文档，破单文档偏差），四道未分层题的分层结论已写入。未改 `src/`。

## 1. D3 落地：符号身份 = 限定名 + kind

[gate.py](../../artifacts/doc_retrieval_replay/gate.py) 的 `SymbolSpec` 新增 `qualified_name` 与 `kind`，并给出 `try_match()` 诊断原因：

```text
same_tail_different_symbol:JsonlEventStore.TailPolicy   <- 同尾但不同符号
kind_mismatch:function                                  <- 名字对、kind 不对
tail_mismatch:<got>                                     <- 短名不匹配
```

迁移是**加法式**的：未填 `qualified_name` 的旧 spec 仍走末段名规则，避免一次改动影响全部题。9/9 符号真值已全部迁移，且每个限定名与 kind 都从 `report_symbol_identity.py` 的实际产出读取，不靠推断。

### 红例成立（规划要求的那一条）

`jsonl-tail-policy` 的真值是类型 `TailPolicy`。修复前后：

| | 旧规则 | D3 |
| --- | --- | --- |
| 返回 `JsonlEventStore.TailPolicy`（字段） | **判命中** | 判红 |
| 诊断 | 无 | `same_tail_different_symbol:JsonlEventStore.TailPolicy` |

这正是 D3 存在的理由：公开入口返回的是那个**字段**，旧规则把它当成了类型命中。

实测证据（chunker 对这个文件同时产出三个同尾符号）：

```text
kind=type  qn=TailPolicy                    <-- 问题问的类型
kind=type  qn=JsonlEventStore.TailPolicy    <-- 字段
kind=type  qn=JsonlConfig.TailPolicy        <-- 字段
```

`test_gate.py` 25 项（新增 6 项 D3 红绿）全绿。

## 2. 题集 v2 冻结：破单文档偏差

v1 的 6 道文档题**全部指向同一份文件**，section 列实际是单文档指标——规划点名的口径风险。

v2 新增 11 题，覆盖 **4 份不同文档**：

| 文档 | 题数 |
| --- | ---: |
| `docs/dsh-rust-architecture-v2.md` | 4 |
| `docs/dsh-reuse-policy.md` | 3 |
| `docs/capability-matrix.md` | 2 |
| `docs/c01-web-contract.md` | 2 |

全部锚点用 `list_doc_sections.py` 从语料读出后写入，`cases_v2.py` 自带校验（11 题 0 问题）。每题配了**同义改写对**（paraphrase），供 WS-B 检测「学到了措辞还是学到了概念」。

## 3. 路由影子记录：一个必须先知道的事实

规划要求「不改行为地记录 auto 选中通道」。结果比预期严重：

**v2 的 11 道题，主问句只有 2 道打开文档通道。**

| 题 | 主问句 | 改写问句 |
| --- | --- | --- |
| v2-session-actor-owner | doc_intent | doc_intent |
| v2-dependency-direction | general | general |
| v2-event-envelope | general | **doc_intent** |
| v2-tool-execution-flow | general | **doc_intent** |
| v2-reuse-grade-b | general | general |
| v2-reuse-forbidden | general | general |
| v2-reuse-crate-count | doc_intent | doc_intent |
| v2-capability-session-storage | general | general |
| v2-capability-mcp-trap | general | **doc_intent** |
| v2-web-auth | doc_intent | **general** |
| v2-web-transport | general | **doc_intent** |

**5 组同义改写让通道开闭翻转。** 同一道题的两种问法，一个能拿到文档、一个拿不到——这说明当前 auto 判定对措辞高度敏感，而不是对意图敏感。这为 D2 的「成对落地」提供了比 T-02 那次净回归更直接的证据。

## 4. 未分层题的首次丢失层

规划要求补测 `layout-stage-gate` 与两道 mixed 题。结果：**四道全部丢在文件层**（`file_rank=0`），包括 mixed 的文档腿。

| 题 | 锚点 | auto | 强制 doc_intent |
| --- | --- | --- | --- |
| layout-stage-gate | `scripts/check-layout.ps1` | 文件缺席 | 文件缺席 |
| mixed-core-naming-and-impl | `docs/directory-conventions.md` | 文件缺席 | 文件缺席 |
| | `crates/core/Cargo.toml` | 文件缺席 | 文件缺席 |
| mixed-layout-gate-and-script | `docs/directory-conventions.md` | **证据命中但文件缺席** | **证据命中但文件缺席** |
| | `scripts/check-layout.ps1` | 文件缺席 | 文件缺席 |

一条值得注意的异常：`mixed-layout-gate-and-script` 的文档**进了 docs 证据**，文件却仍不在前八。这是「证据与文件提升脱节」的活样本，应并入 WS-C 的成对验收观察项，单列不作结论。

分层结论决定归属：这四题**不进 WS-F**（不是混合题特有的失败），而是与 `layout-stage-gate` 同属**脚本/Cargo.toml 类非源码文件召回**问题，建议单独立项，不混入文档流。

## 5. 基线（D3 口径下重测）

v1 20 题，refs，冷语料：

| 列 | 分子/分母 | 与 T-01 基线 |
| --- | --- | --- |
| file | 14/20 | 不变 |
| section | 2/10 | 不变 |
| symbol | **2/9** | 数量不变，**判定语义已修正** |
| answer | 2/10 | 不变 |
| mrr@8 | 0.340476 | 不变 |

symbol 数量恰好不变是因为「假阳性转真」与「真阳性」数量重合，但**判定已不同**：`jsonl-tail-policy` 从「字段冒充类型命中」变成「明确判红并给出原因」。

v2 11 题，refs，冷语料：

| 场景 | file@8 |
| --- | --- |
| 默认 auto（当前路由） | **0/11** |
| 强制 `doc_intent` | **2/11** |

这个 0→2 是 D2 预言的形状：路由是必要条件，远非充分条件。

## 6. 出口门核对

| 门 | 结果 |
| --- | --- |
| v2 题集冻结入库 | ✅ 11 题 / 4 文档，锚点全对 |
| 限定名误判红例成立 | ✅ `same_tail_different_symbol` 有测试钉住 |
| 四道未分层题分层结论写入 | ✅ 全部文件层，建议单独立项 |

## 7. 给 M2（WS-B）的输入

1. **v2 的 11 题里 2/11 在强制文档通道下命中**，9 题连强制都不行——WS-B 有足够样本观察机制是否有效。
2. **paraphrase 对必须双绿**，否则视为学到措辞。
3. **路由不稳定（5/11）是 WS-C 的硬证据**，M3 落地谓词时以「paraphrase 对路由一致」作为附加验收项，这是本轮新发现、原规划未写的门。
4. `mixed-layout-gate-and-script` 的「证据命中但文件缺席」单列观察。

## 8. 测试与状态

- `test_gate.py`：25 项通过
- 全量：2913 passed / 5 skipped / 0 failed（未改 `src/`，沿用上一轮实测）
- 工作树：`src/`、`tests/` 零 diff，仅 `artifacts/` 与 `docs/` 新增
