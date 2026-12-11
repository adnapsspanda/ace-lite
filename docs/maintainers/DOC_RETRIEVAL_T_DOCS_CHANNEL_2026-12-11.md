# T 轮：文档通道默认关闭，但开启它的代价无法用证据信号消除

2026-12-11 · 起点 `6ca57cb` · 承接 MANAGER 的「文档通道默认关闭」发现

**打开文档通道能让 file 16→18，但会丢 1 处命中；而这个「丢」无法用任何证据信号避免。** 本轮证伪了三种开启策略，`src/` 零 diff。

## 1. 先纠正 MANAGER 的一处误报

MANAGER 报告说强制 `doc_intent` 丢两处：

```text
LOSS legacy-zstd-decode               file_hit + answer
LOSS negative-weak-doc-single-evidence section  + answer
```

逐题实测**只有 5 处变化，其中 4 处是 GAIN**：

| 题 | 列 | 变化 |
| --- | --- | --- |
| `doc-crate-inventory` | file | ✗→**✓** |
| `doc-dependency-direction` | file | ✗→**✓** |
| `doc-lib-rs-rules` | file | ✗→**✓** |
| `doc-lib-rs-rules` | section | ✗→**✓** |
| `legacy-zstd-decode` | file | ✓→**✗** |

**`negative-weak-doc-single-evidence` 完全没变化。** 那道题的 section spec 是 `heading_anchor="\u0000never-matches"`——设计上永远不可能命中，不存在「丢失」。

真实的账是 **18/20 vs 16/20，只付一道题**，不是「丢三处」。

## 2. 那道题为什么丢

不是路由误判，是**名额开销**：

```text
default      target=Y rank=7
   ['crates/.../jsonl/mod.rs', 'crates/.../verify.rs', 'crates/.../batch.rs',
    'docs/archive/reviews/code-review-2026-12-05.md', 'docs/h23-desktop-install-verified.md', ...]

doc_intent   target=N rank=0
   ['docs/archive/reviews/code-review-2026-12-05.md', 'crates/.../jsonl/mod.rs',
    'docs/h23-desktop-install-verified.md', 'docs/c07-desktop.md', ...]
```

**4 份文档占了前八的位置**，把 `legacy_zstd.rs` 挤到第 9。

## 3. 三种开启策略，全部失败

### 策略 1 · 证据分数门控（在 collector 入口试算）

想法：`enabled=False` 时先试算一次，有证据就打开。

**失败原因（架构性）**：`collect_docs_signals` 收到的 `enabled` 已经是上游判定值，返回数据下游也不采用。实测 5 个阈值（5/10/15/20/30）**全部零变化**。

### 策略 2 · 用证据分数区分「真文档题」与「代码题」

对全部 20 题测 `enabled=True` 时的证据画像：

| 类别 | top score 范围 |
| --- | --- |
| 需要文档的题 | 8.9 ~ 29.0 |
| 需要代码的题 | 11.2 ~ 30.9 |

**两类完全重叠，且代码题整体更高**：

```text
layout-stage-gate        (代码题)  30.91   <- 全场最高
mixed-layout-gate        (需文档)  29.04
approval-digest-enforced (代码题)  27.99
doc-lib-rs-rules         (需文档)  23.81
negative-weak-doc        (需文档)  21.97
doc-dependency-direction (需文档)  13.67   <- 需文档的里倒数第二
writer-backpressure      (代码题)  11.25
doc-crate-inventory      (需文档)   8.93   <- 需文档的里最低
```

**没有任何阈值能分开这两列。** 这是 R/S 两轮同一结论的第二次独立确认。

### 策略 3 · `distinct_docs`（命中的不同文档数）区分

同样重叠：需文档题 1~7 份，代码题 6~8 份。反而代码题命中的文档更多——因为问题越宽泛，碰巧匹配的章节越多。

## 4. 策略 4 · 只注入「查询点名的那份文档」（探针有收益，真实路径仍为零）

想法：不按分数，按**问题是否点名文件**来判断。冻结集里只有 `doc-lib-rs-rules` 点了名（`lib.rs`）。

探针结果（显式传 `retrieval_policy="doc_intent"`）：

| 臂 | file | section | gain/loss |
| --- | ---: | ---: | --- |
| default | 16 | 4 | — |
| forced | 18 | 5 | +4 / −1 |
| **named** | **17** | **5** | **+2 / −0** |

**看起来是零代价净收益。**

### 但真实路径没有收益

合入后跑回归门：**16/4，与基线完全相同**。用全新语料复核也是 16/4，`doc-lib-rs-rules` 仍 FAIL。

根因（第三块钱的同一枚硬币）：

```text
auto          -> 路由返回 doc_intent，但 source="auto"
                 代码偏向 prior 生效，前八是 model-provider/src/lib.rs 等
显式 doc_intent -> source="configured"，文档排第 1
```

**`source` 门控让「同名的策略」因到达路径不同而行为不同。** 探针显式传参绕过了 `source`，所以测到的不是真实行为。

### 加上 priors 那一半：大幅提升但两处固定回退

| | file | section | symbol | answer | mrr |
| --- | ---: | ---: | ---: | ---: | ---: |
| 基线 | 16/20 | 4/10 | 2/9 | 3/10 | 0.400476 |
| 路由 + priors | 16/20 | **5/10** | 2/9→1 | **4/10** | **0.507976** |

**mrr 提升 26.8%，section 5、answer 4。** 但回归门抓到：

```text
refs:    legacy-zstd-decode lost file_hit
snippet: mcp-child-reaping  lost symbol_hit
```

**与 R 轮完全相同的两处。** `source` 门控一旦放开，所有被判成 `doc_intent` 的代码题（这两道就是）失去代码 prior 兜底。

按契约第 3.1「有回退即拒绝，总分不能抵消」→ **回滚 priors 那一半**。

### 最终：路由单独零收益，也回滚

只留路由：**16/4，零变化**。无收益的改动不留，`src/` 回到零 diff。

## 5. 结论

**「开文档通道」和「不伤代码题」在当前机制下互斥**，且已在四种策略上独立验证：

| 策略 | 结果 |
| --- | --- |
| 证据分数门控（collector 试算） | 架构上不可行，5 个阈值全零变化 |
| 证据分数阈值区分 | 两类完全重叠（需文档 8.9~29.0 vs 需代码 11.2~30.9） |
| `distinct_docs` 区分 | 同样重叠（代码题反而命中更多文档） |
| 只注入点名文档 | 探针有收益，真实路径因 `source` 门控为零 |
| 上述 + `source` 门控修复 | mrr +26.8%，但两处固定回退 |

根因不是信号选得不对，而是**文档注入按「命中即注入」实现，且 `source` 门控让同名策略行为不一致**。后者是 R 轮就已发现、至今未解的可解释性缺陷。

要真正解决，需要**相关性判断**而非分数阈值——这正是词法匹配做不到的事，与符号层的语义鸿沟同源。

## 6. 对下一步的判断

现在 file 16/20。剩下 4 题：

| 题 | 现状 |
| --- | --- |
| `doc-crate-inventory` | 章节已达全池 15，文件层缺席 |
| `doc-lib-rs-rules` | 只差 `source` 门控这一处 |
| `layout-stage-gate` | 分层为 RANK_GAP，无截断名次 150 |
| `doc-dependency-direction` | 分层为 POOL_GAP，真实管线里不进池 |

**`doc-lib-rs-rules` 是最接近的一题**：路由已能正确判定，只差 `source` 门控。但修 `source` 会连带放开 `legacy-zstd-decode`、`mcp-child-reaping` 的兜底。

**除非先让那两道代码题不再被判成 `doc_intent`**，否则 `source` 门控不能动。而那正是六轮路由实验反复失败的地方。

## 7. 状态

- `src/` 零 diff
- 全量 2952 passed（沿用，未改代码）
- 回归门 `GATE PASSED`（16/4/2/3 · 0.400476）
- 上限复核 7/7
- 新增探针：[verify_negative_regression.py](../../artifacts/doc_retrieval_replay/verify_negative_regression.py)、[probed_docs_channel.py](../../artifacts/doc_retrieval_replay/probed_docs_channel.py)、[docs_evidence_profile.py](../../artifacts/doc_retrieval_replay/docs_evidence_profile.py)、[named_document_injection.py](../../artifacts/doc_retrieval_replay/named_document_injection.py)
