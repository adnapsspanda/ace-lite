# 任务列表执行结果：T-01 完成，T-02 回滚

2026-12-11 · 起点 `4e4cc92` · 依据 [开发任务列表](DOC_RETRIEVAL_DEVELOPMENT_TASKS_2026-12-11.md) 与 [第三轮评审](DOC_RETRIEVAL_ROUND3_REVIEW_2026-12-11.md)

**T-01 完成并通过验收。T-02 按卡内规则回滚**：改动被实测证明是净回归，未达验收门，因此停在 T-02，不进入 T-03/T-04。全量 **2913 passed / 5 skipped / 0 failed**。

## T-01 · 两道符号金标校正与分母落地（完成）

### 符号校正

两个新真值先经固定快照核实存在，再确认能被 chunker 产出（否则真值即使"存在"也永远无法命中）：

```text
git grep enqueue_response 5583019 -- crates/app-server/src/writer.rs
  223:  match self.enqueue_response_with_deadline(response)?
  260:  fn enqueue_response(
git grep "pub fn main_with" 5583019 -- crates/cli/src/entry.rs
  45:  pub fn main_with<I, S, Out, Err>(...)
git grep "fn main" 5583019 -- crates/cli/src/main.rs
  21:  fn main() {
```

chunker 产出确认（`list_chunk_symbols.py`）：
`enqueue_response` → 255–303；`main_with` → 41–125。**两者都是独立 chunk**，真值可达。

- `writer-backpressure`：`send_parse_error` → **`enqueue_response`**。原真值只发解析错误帧，与「队列满不阻塞回复」无关。候选 `send_response`(210–242) 是公开外壳，`enqueue_response`(255–303) 才是有界等待的实现，故选后者。
- `cli-entry-assembly`：`main` → **`main_with`**。`main` 在 `main.rs:21`，不在真值文件里；`entry.rs` 公开的是 `main_with`。

### 分母已落地

`summarise()` 现在输出 `file/section/symbol/answer` 四个 `*_n` 与 `*_rate`；无题目声明某列时该列为 `None` 而非 0。

同时修掉一处口径缺陷：`symbol_hit=bool(symbol_rank) if truth.symbols else True` 会把**未声明符号的题默认记成命中**。现改为按 `requires_symbol` 显式区分，并把 `requires_symbol` 写进结果。这正是评审 §2.1 指出的分母虚高来源。

### 20 题逐题表（refs，默认 auto，独立冷语料）

| 列 | 分子/分母 |
| --- | --- |
| file | **14/20** |
| section | **2/10** |
| symbol | **2/9** |
| answer | **2/10** |

`mrr@8` = 0.340476。

逐题（f=file, s=section, y=symbol, a=answer）：

| case | 组 | f | s | y | a |
| --- | --- | --- | --- | --- | --- |
| writer-backpressure | code | ✓ | | | |
| approval-digest-enforced | code | ✓ | | | |
| jsonl-tail-policy | code | ✓ | | | |
| subagent-delegation-digest | code | ✓ | | **✓** | |
| mcp-child-reaping | code | ✓ | | **✓** | |
| legacy-zstd-decode | code | ✓ | | | |
| layout-stage-gate | code | | | | |
| cli-entry-assembly | code | ✓ | | | |
| approval-registry-ttl | code | ✓ | | | |
| core-crate-naming | docs | ✓ | **✓** | | **✓** |
| doc-session-store-naming | docs | ✓ | **✓** | | **✓** |
| doc-crate-inventory | docs | | | | |
| doc-dependency-direction | docs | | | | |
| doc-lib-rs-rules | docs | | | | |
| doc-stage-gate | docs | ✓ | | | |
| mixed-core-naming-and-impl | mixed | | | | |
| mixed-layout-gate-and-script | mixed | | | | |
| mixed-approval-doc-and-code | mixed | ✓ | | | |
| negative-weak-doc-single-evidence | negative | ✓ | | | |
| negative-adjacent-section-overlap | negative | ✓ | | | |

### 一处语义修正

`core-crate-naming` 曾出现 `answer_visible=True` 但 `missing_facts` 仍列两项的自相矛盾行——顶层取的是 payload（refs 模式无正文），二次读取后又只把 `answer_visible` 改真。现改为二次读取结果**同时覆盖** `answer_visible` 与 `missing_facts`，并记 `answer_source=refs_readback`。

### 符号 2/9 是真实缺口，不是金标错误

逐题核对：`consume`、`decode_zstd_file`、`ApprovalRegistry`、`enqueue_response`、`main_with` 全部 `indexable=True`，只是未进 topK。这属于 **T-05（builder 符号送达）**，不是真值问题。

同时确认 `TailPolicy` 并未真正命中：返回的是 `JsonlEventStore.TailPolicy`（字段），不是类型 `TailPolicy`。T-05 的夹具须区分二者。

## T-02 · 扩展 auto 文档路由（已回滚）

### 做了什么

新增「规范性问法」谓词（rules / allowed / forbidden / what are the / 规范 / 规则 / 清单 / 哪些 / 什么目录 / 被允许 等），并处理一个实测发现的真实障碍：`QUERY_CODE_INTENT_MARKERS` 含 `".rs"`，而它是**子串匹配**，所以 `what are the rules for lib.rs` 纯因路径字样被判定为代码意图。为此让规范性问法覆盖「仅路径」的代码信号，同时保留 definition-lookup、`where`、bugfix、以及符号定位的优先级。

路由层结果是正确的：

| 问法 | 改后路由 |
| --- | --- |
| what are the rules for lib.rs in a crate | doc_intent ✓ |
| what crates exist in the workspace | doc_intent ✓ |
| which directory is allowed to exist at each stage | doc_intent ✓ |
| which dependency directions are allowed | doc_intent ✓ |
| where is the SessionManager class defined in src/... | general ✓（保护） |
| which function builds the digest in handler.rs | feature ✓（保护） |
| why does the .py test fail with an assertion | bugfix_test ✓（保护） |
| where defined the reap_child function | general ✓（保护） |

`tests/unit/test_index_policy.py` 34 项（含新增 19 项参数化）全绿。

### 为什么回滚

公开入口实测是**净回归**：

| | 基线 | T-02 改动 |
| --- | ---: | ---: |
| file_hits | **14/20** | **13/20** |
| section_hits | 2/10 | 2/10 |
| symbol_hits | 2/9 | 2/9 |
| answer | 2/10 | 2/10 |
| mrr@8 | 0.340476 | 0.332143 |

- `doc-stage-gate`：文件从第 6 名**掉出前八**（唯一新丢失项）。
- `doc-lib-rs-rules`：仍未命中。开 `doc_intent` 后前八变成 8 个 `lib.rs`（`crates/*/src/lib.rs`），文档根本挤不进去。

即：**路由是必要条件，不是充分条件**。任务卡的验收门要求「`doc-lib-rs-rules` 文件进前八且章节命中」，未达成；且引入了新的已命中项丢失，按卡内规则「任一组出现已命中项丢失即整组回归」判回归。

### 与评审文档的一处出入

评审 §3 记载「强制 `doc_intent` 后 `doc-lib-rs-rules` 文件第 2、章节第 1」。本次在同一快照 `5583019`、独立冷语料、公开 `run_plan` 上**无法复现**：强制 `doc_intent` 后前八仍是 8 个 `lib.rs`。差异原因未查明（可能与当时语料副本或题面不同有关），据实记录，不作为下一轮的依据。

## T-05 · 代码符号进入 topK（探针完成，实现回滚）

在 `build_candidate_chunks` 夹具（单文件、单查询、`top_k_chunks=24`、`per_file_limit=3`、预算 1200）上复现：

| case | 符号 | 夹具命中 |
| --- | --- | --- |
| subagent-delegation-digest | `delegation_digest_input` | **是** |
| mcp-child-reaping | `reap_child` | 否 |
| jsonl-tail-policy | `TailPolicy` | 否 |

### 两个不同的根因

**根因 A · `reap_child`：符号名匹配用裸子串**

```text
查询词: mcp, child, process, killed, reaped, shutdown
McpClient.Child  symbol=3.9   （只有 child 命中，却算"精确"）
reap_child       symbol=1.4   （名字由查询词构成，却只算"部分"）
```

`term in qualified_lower` 是子串测试，`child` 因此成为 `McpClient.Child` 的精确匹配；而 `reap_child` 的 `reap`/`child` 反而是部分匹配。名字描述行为的函数输给了只共享一个词的字段。

**根因 B · `TailPolicy`：父名继承**

```text
TailPolicy                     symbol=0.0   （无查询词命中自身）
JsonlEventStore                symbol=4.2
JsonlEventStore.TailPolicy     symbol=4.2
```

同名成员靠父名拿到高分，独立的类型 `TailPolicy` 一分没有。

### 尝试与回滚

按卡内第 3 条「若根因在签名/名称匹配，给符号精确名匹配独立的诊断字段」，实现词元边界匹配（`reap_child` → {reap, child}，`McpClient.Child` → {mcpclient, child}）。

结果：`reap_child` 10.2 → **11.3**，仍低于 `McpClient.Child` 的 12.7；但受 `per_file_limit=3` 与去重影响，**`reap_child` 确实进入了夹具 topK**（2/3 达标）。

`TailPolicy` 未改善，因为它属根因 B，与词元无关。

**按卡内规则回滚**：通过条件是「三符号全绿」，实测 2/3，且 `TailPolicy` 需另一套改动。半成品会带来不可解释的分数漂移，故 `git checkout -- src/ace_lite/chunking/scoring.py`，工作树无残留。

### 给下一轮的结论

1. **根因 A 已有可行方向**（词元边界），但单独实施不足以达标，需与 B 一起评估，或先确认 `per_file_limit=3` 是否合理。
2. **根因 B 需独立设计**：是否让同名成员继承父分、以及类型与其字段是否应算不同符号。这是语义决定，不宜在符号分里顺手改。
3. **`TailPolicy` 必须区分类型与字段**：公开入口返回的是 `JsonlEventStore.TailPolicy`（字段），不是类型。验收若只看末段名会误判为通过——T-01 已把这条写进记录。

## 剩余工作与状态

| 卡 | 状态 |
| --- | --- |
| T-01 | **完成**，已提交 |
| T-02 | **回滚**，未合入。L1 路由改完仍受 L2 召回限制 |
| T-03 | 未开工。T-02 未通过，按派工顺序不进入 |
| T-04 | 未开工。同上 |
| T-05 | **探针完成，实现回滚**。2/3 符号，`TailPolicy` 属另一根因 |
| T-06 | 未开工。无拟合入项可验收 |

## 测试

- `artifacts/doc_retrieval_replay/test_gate.py`：19 项
- `tests/unit/test_index_policy.py`：15 项（回滚后恢复到原状）
- 全量：**2913 passed, 5 skipped, 0 failed**

## 回滚方式

- T-01 只影响评测报告：`git revert` 仅撤销 `cases_frozen.py`、`gate.py`、`run_gate.py`、`test_gate.py`，不触碰检索行为。
- T-02 已执行 `git checkout -- src/ace_lite/index_stage/policy.py tests/unit/test_index_policy.py`，工作树无残留。
