# ACE-Lite 章节检索第三轮评审与下一步任务单

2026-12-11 · 评审对象：`82ee545`（摘录/重叠）、`673e272`（缓存键测试）、`4e4cc92`（验收门、冻结题集、配对回放，HEAD）

**结论：本轮四项工作全部成立，可以停在「保留 λ=2.2、不扩仓」。** 实现记录与归档轨迹逐条对得上，两个小坑均已写进测试钉住。下一步只开两张卡，而且先处理评测口径，再处理代码符号。文档召回的缺口不是单点故障，不建议在下一轮继续给 λ 加剂量。

## 1. 哪些结论可以签收

核对了 [gate 判定](../../artifacts/doc_retrieval_replay/gate.py#L170) 与 [配对回放](./DOC_RETRIEVAL_ROUND2_GATE_RESULT_2026-12-11.md#L60) 的逐题归档，并以 `c114fd5` 之后的 HEAD 新进程复跑定向测试 40 项全绿。

| 事项 | 核对结果 |
| --- | --- |
| 验收门四列分离 | `file_hit`、`section_hit`（标题锚点＋区间覆盖）、`symbol_hit`、`answer_visible` 各自独立定义；只校验题目声明过的列，纯代码题不再因未声明章节恒定失败。未命中记 0。 |
| snippet 摘录 | 根因是 24 行章节被头部 18 行截断、正文恰缺第 44 行事实锚点。改取查询覆盖最多的窗口，用户面字符 547→583，两个事实齐全。 |
| 重叠加分 | 一行交叠与整篇父区间此前同满额，讲清了原理。现按覆盖率折算并区分 `covered / partial_overlap` 三态。 |
| 配对回放 | refs 与 snippet 两模式的四组（code/docs/mixed/negative）均为零回归，docs 组唯一变化是训练题方向正确。判定「保留 2.2，不扩仓」成立。 |

两个噪声项已收尾：两次全量口径差 2908 / 2913 来自后续补跑测试并集，与结论无关；`test_refs_lazy_materialization…` 单独复跑 8 次在 0.50–0.51 s、抖动小于 3%，仅出现在一次高负载全量里，阈值 1.0 的判定按负载抖动处理，不再占用检索工作量。

## 2. 与报告口径不一致的两处

### 2.1 符号命中分母虚高

报告称「代码题符号命中 3/9、2/9」。逐题复核 `cases_frozen.py` L37–102：9 道代码题里只声明了 8 道符号真值；`layout-stage-gate` 没有符号、无章节。gate 里 `bool(symbol_rank) if truth.symbols else True` 的默认在这种位置恰好把未申明符号记成命中。真实口径在 refs 模式下为 **3/8**、snippet 下为 **2/8**。这不改变结论对错，但下一轮的扩大评测必须把「问题数目」和「适用列的数目」分开写。

### 2.2「代码题」符号金标有两道待校正

在固定 DSH `5583019` 快照、默认 refs 模式下，9 题逐题追踪结果与报告一致，只是在符号粒度上发现两道金标不准确：

| case | 症状 | 金标问题 |
| --- | --- | --- |
| `writer-backpressure` | writer.rs 排文件第 1，chunk 都是消息队列相关符号 | 真值写的是 `send_parse_error`。问题问的是「出站回应排队并阻塞回复的通道」，与解析错误发送无关，位置在 writer.rs 第 99 与 695 行。应改为实际队列/入队符号或章节锚点。 |
| `cli-entry-assembly` | 真值要求在 `crates/cli/src/entry.rs` 命中 `main` | entry.rs 实际公开函数为 `main_with`，进程入口 `main` 在同 crate 的 `main.rs:21`。模块名本身就不对应。 |

其余 3 道符号命中题（`subagent-delegation-digest`、`mcp-child-reaping`）与报告保持一致：有符号数据，不必修改金标。这两道题先校正，不入下轮配对主指标，否则会给下一轮一个不可调的噪声分母。

## 3. 文档组 4 题未命中的真实分层

原报告把「3 题文件也不在前八」当做一类。复跑追踪后，根因实际落在三层，必须分开处理，否则后续任何一次改动都会把负载压在错误的层上。

| 题 | 默认 `run_plan`（auto） | 强制 `doc_intent` | 根因层 |
| --- | --- | --- | --- |
| `doc-crate-inventory` | 文件不在前八 | 文档文件仍缺席 | **文档通道召回** |
| `doc-dependency-direction` | 文件不在前八 | 文档文件仍缺席 | **文档通道召回** |
| `doc-lib-rs-rules` | 文件不在前八 | 文件第 2，章节第 1 | **路由** |
| `doc-stage-gate` | 文件入围，章节缺席 | 文件第 8，章节缺席 | **文档通道章节排序** |
| `mixed-core-naming-and-impl` | 两文件都不在前八 | — | **文档通道召回** |
| `mixed-layout-gate-and-script` | 两文件都不在前八 | — | 入口层/文档通道召回 |

### L1 · 路由：auto 把文档题误判成 general

自动策略只对含 `how ` / `why ` 的强文档标记才选 `doc_intent`。没有这些标记的问题、以及含 `where/defined/implemented` 字符串词的问项，直接落入 `general`，其 `docs_enabled=False、docs_weight=0`（[policy.py](../../src/ace_lite/index_stage/policy.py#L449) L449–460 分支与 L586–647 分支）。`doc-lib-rs-rules` 的问法「what are the rules…」正好是反例：强制 `doc_intent` 后文件进到第 2、正确章节进到 chunk 第 1，用户面直接答全。`how/why` 在这类问题里从来不是唯一可用的信号。

### L2 · 文档通道召回：问题文本与章节正文对不齐

在强制开启文档通道后，`doc-crate-inventory` 和 `doc-dependency-direction` 仍然文件不在前八；根目录 docs 通道在 pool=1825 的章节池里拿到的排序任务与中文目标章节之间没有直接锚点。`doc-dependency-direction` 的中文问「哪些依赖方向被允许？」与英文标题 `3. 依赖方向 (MUST)` 的正文用词没有直接对齐——跨语言／近义词召回缺口。`doc-crate-inventory` 的问题「what crates exist in the workspace」预期章节为 2.1 清单，正文却是表格清单而非说明，词对齐亦弱。

### L3 · 章节排序：文件在前，但章节未被送达

`doc-stage-gate` 与 `doc-lib-rs-rules` 形成对照：开 `doc_intent` 后两道题文件都进前八，但目标章节 `7. 阶段门` 仍不在前八 chunk 里。原因正是由 §2.2 同文件错章可得的：文件级先验和文档自身证据都受同一 `file_prior` 支配，章节级打分未被接入——第一层问题已修，文件层已解决，章节层还没被任何题真正打穿。这正是原 λ 配对实验得不到正收益的原因：文档组 6 题里有 4 题连文件都没有问出来。

## 4. 下一步任务单（两件，按序）

### 卡 G1 · 先把评测金标校正并钉住分母

在 `cases_frozen.py` 中用真实页面锚点校正 §2.2 两道金标：

1. `writer-backpressure` 改为验证「出站回应入队路径」，或从题面降级为只校验文件级，避免误挂。
2. `cli-entry-assembly` 把符号真值改为 `main_with`，并增加一条注释说明 `main` 在 `main.rs:21`。

同时在汇总报告的 [gate 汇总](../../artifacts/doc_retrieval_replay/gate.py#L311) 中把适用列分母显式输出（`symbol_n / section_n`），让下轮报告在每个组别下都能看到「分子/分母」，而不是单个问题计数。

**验收**：改写后的 20 题逐题表与四列判定全部跑绿 1 次（原训练题仍为红到绿）；两道金标的符号名可通过固定快照 `git grep` 验证存在。

### 卡 G2 · 路由（L1）

对 auto 策略的文档意图判定做一项加法式扩展：问题含「规范/规则/清单/允许/阶段/依赖/which directory/which file/what crates/what are the rules」等规范性问法，或问题中存在指向约束/清单的词汇时，选 `doc_intent`，并保留现有 `where/defined/implemented` 的 definition-lookup 分支在 `code_intent` 或 bugfix 已命中时优先。

**验收**，每个分支都要被红绿测试固定：

- 强制默认 `auto`，`doc-lib-rs-rules` 文件进前八且正确章节命中（当前失败点）。
- 保留三组纯代码题的类型学测试点：问 `which function builds…` 的问题仍选择代码通道。
- 保留 `how/why` 既有路径。

这一层不改排序权重，只改通道开闭；λ=2.2 的回放口径全部复用。

### 卡 G3（代码符合，本轮之后再做）：符号命中 2/8 的根因

这层不是章节打分，是 builder 里代码符号在 topK chunk 选择里未被送达。属于独立层，单列工单进行。访问方式建议复用已经写好的 builder 入口：用 `build_candidate_chunks` 直接调用而非 `run_plan`，在单文件、多符号夹具上把正确符号从候选池送进 topK 时需要的额外项测一次。

**验收**：固定两道符号金标（`subagent-delegation-digest`、`mcp-child-reaping`）在同一夹具里命中正确符号，同时 `TailPolicy` 仍命中。样本仍是小样本，不作跨仓库声明。

### 不做的事项

- 不扩仓：20 道冻结题分母太小，扩仓在 G1/G2 完成前没有依据。
- 不调 λ：当前阶段 λ 在文档通道未命中的题面前没有杠杆，先修 L1/L2。
- 不动 T4 指纹归因：全量已 2913 passed，失败日志仍不存在。

## 5. 交付物

- 本文档：评测口径结论、四组复核表、下一轮任务单
- 上游：[implementation.md 与 frozen 题集](./DOC_RETRIEVAL_IMPLEMENTATION_2026-12-11.md)、[回放记录](./DOC_RETRIEVAL_ROUND2_GATE_RESULT_2026-12-11.md)
- 下一施工点：`policy.py` 的路由分支与 `cases_frozen.py` 的两道校正，然后 G1→G2→G3 顺序进行
