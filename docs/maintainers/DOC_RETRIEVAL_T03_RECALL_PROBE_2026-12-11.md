# T-03 文档通道召回探针与单变量实验

2026-12-11 · 起点 `459c772` · 依据 [开发任务列表](DOC_RETRIEVAL_DEVELOPMENT_TASKS_2026-12-11.md) 的 T-03 与 [第三轮评审](DOC_RETRIEVAL_ROUND3_REVIEW_2026-12-11.md) 的 L2

**结论：未达到「至少一题由文件缺席变成文件进前八」的门槛，按卡内规则关闭本卡并记录当前召回机制上限。未改任何生产代码。**

## 1. 先纠正评审与我上一版探针的两个错误

### 1.1 章节池不是 81，是 1825

我第一版探针只统计了 FTS5 后端**被要求返回**的行（81/82），据此得出「目标章节不在池里」。这是错的：

- `_load_sections(max_files=160)` 实际加载 **1825** 个章节，`docs/directory-conventions.md` 贡献 34 个，目标章节都在其中。
- 真正的两道截断在 [docs_channel.py](../../src/ace_lite/index_stage/docs_channel.py#L285)：

```text
limit = min(len(sections), max(32, max_sections * 12))    # 8 -> 96 行进入证据循环
for row in scored[: max(1, max_sections)]                 # -> 8 行成为证据
```

因此必须对**全池**排序才能看到目标名次。修正后的探针用生产 ranker 排序整个池。

### 1.2 评审 §3 的「强制 doc_intent 后文件第 2、章节第 1」

**部分复现**：`doc-lib-rs-rules` 在 E3（强制 `doc_intent`）下确实**文件第 2、章节已送达**。上一轮我在默认 auto 下测的是 `general`，所以看到"前八全是 lib.rs"——那是路由未开的结果，不是通道结论。此处评审是对的，我上一轮的记录需要修正。

## 2. 三种不同的失败模式（全池排序）

| 题 | 池 | 目标名次 | 在 96 内 | 在 top8 内 | lost_at |
| --- | ---: | ---: | :--: | :--: | --- |
| `doc-crate-inventory` | 521 | **24** | 是 | 否 | evidence_window |
| `doc-dependency-direction` | 331 | **322** | 否 | 否 | fts_limit |
| `doc-lib-rs-rules` | 585 | **4** | 是 | **是** | **delivered** |
| `doc-stage-gate` | 184 | **未入榜** | 否 | 否 | never_ranked |
| `core-crate-naming`（对照） | 347 | 3 | 是 | 是 | delivered |

关键点：`doc-lib-rs-rules` 的章节**已经在 top8 第 4 名**，它失败在文件提升层（默认 auto 走 `general`，文档通道关闭），不是召回。这也解释了为何 T-02 的路由改动方向正确却收益为负——它把题从 `general` 推向 `doc_intent`，但同池内 `lib.rs` 路径噪声压过了文档文件。

## 3. 三个单变量实验

### E1 · 证据窗口 8 → 24：无效

| 题 | 名次 | in8 | in24 | 有效？ |
| --- | ---: | :--: | :--: | :--: |
| doc-crate-inventory | 24 | 否 | 否 | **否** |
| doc-dependency-direction | 322 | 否 | 否 | 否 |
| doc-lib-rs-rules | 4 | 是 | 是 | 否（本已命中） |

窗口不是 `doc-crate-inventory` 的瓶颈：它排第 24，扩到 24 刚好擦边但仍不解决。

### E2 · FTS 候选上限 96 → 400：只对一题有效，且不足以送达

| 题 | 名次 | 96 | 192 | 400 | 1000 |
| --- | ---: | :--: | :--: | :--: | :--: |
| doc-crate-inventory | 24 | 可见 | 可见 | 可见 | 可见 |
| doc-dependency-direction | **322** | 切 | 切 | **可见** | 可见 |
| doc-lib-rs-rules | 4 | 可见 | 可见 | 可见 | 可见 |
| doc-stage-gate | — | 切 | 切 | 切 | 切 |

`doc-dependency-direction` 在 400 时"可见"，但它全池名次仍是 **322**，进不了 top8。**上限不是瓶颈，排序质量才是。**

### E3 · 文件提升（强制 doc_intent）

| 题 | 文件进前八 | 文件名次 | 章节在证据 | 结论 |
| --- | :--: | ---: | :--: | --- |
| doc-crate-inventory | 否 | 0 | 否 | section_recall |
| doc-dependency-direction | 否 | 0 | 否 | section_recall |
| doc-lib-rs-rules | **是** | **2** | **是** | **delivered** |

## 4. 为什么不动生产代码

### 4.1 排序质量差距过大

`doc-crate-inventory` 目标章节分数 **3.92**，而 top8 末位 **7.73**，差距 **3.81**；`doc-dependency-direction` 目标 **1.09**，top8 末位 **4.19**。这已不是窗口或上限的量级问题。

### 4.2 `doc-stage-gate` 是跨语言缺口，需要产品决策

```text
查询词: directory, allowed, allow, exist, each, stage, migration   （全英文）
目标章节: "7. 阶段门：目录何时允许存在"                              （中文）
```

全池 184 条有正分的行里**没有任何"阶段门"章节**——目标得分 0，压根没进榜。这需要一份可审计的中英同义词映射表，属于产品决策，不应由我在无授权时硬塞进词表。

### 4.3 卡内规则

任务卡 T-03 第 4 条：三题均无改善时，**关闭本卡并记录「当前召回机制上限」，不要为凑数扩大证据条数或文档额度**。E1 和 E2 已分别证明这两条路无效，故均未实施。

## 5. 给下一轮的结论

1. **L1 路由与 L2 召回必须成对修**：`doc-lib-rs-rules` 证明章节排序本身没问题（第 4 名），卡在通道开闭 + 文件提升；单独改任一侧都会重现 T-02 的净回归。
2. **瓶颈是排序质量，不是截断**。扩窗口（E1）与扩 FTS 上限（E2）都不够，不要继续在这两个旋钮上试。
3. **跨语言召回是独立立项**：`doc-stage-gate` 的空榜需要一个可审计的中英术语映射，并配套「不得硬编码题面」的守卫测试。
4. **`docs_expand_limit` 与 `chunk_section_evidence_weight=2.2` 均未改动**，符合非目标约束。

## 6. 交付物

- 修正后的探针 [t03_docs_recall_probe.py](../../artifacts/doc_retrieval_replay/t03_docs_recall_probe.py)（全池排序，四题 + 一对照）
- 单变量实验 [t03_experiments.py](../../artifacts/doc_retrieval_replay/t03_experiments.py)（E1/E2/E3）
- 上限 A/B [t03_limit_ab.py](../../artifacts/doc_retrieval_replay/t03_limit_ab.py)
- 本文档

**未修改任何 `src/` 文件。** 工作树在 `src/` 下无 diff。
