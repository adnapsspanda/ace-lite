# S 轮：证据门控 prior 被数据否决

2026-12-11 · 起点 `f8228f6` · 承接 [R 轮发现](DOC_RETRIEVAL_R_SOURCE_FINDINGS_2026-12-11.md) 提出的「唯一未证伪方向」

**R 轮建议的方向——「按文档证据动态放宽代码 prior」——经实测不能work。** 原因不是实现细节，是信号本身没有区分力。`src/` 零 diff。

## 1. 为什么这个方向值得一试

R 轮发现的三方死结：路由把代码题误判成文档题 → 代码偏向 prior 兜住误判 → 放宽 prior 就暴露误判 → 守卫路由需要无法穷举的词表。

「按证据门控」看似绕开死结：代码题不产生文档证据，所以即使被误判也能保住兜底。

关键是找到**在 priors.py 内部可得的、能区分两类的信号**。

## 2. 先确认信号可得

`apply_candidate_priors` 签名里有 `docs_payload`，其中含 `evidence`。实测确认可获得：

```text
core-crate-naming (文档题)  -> evidence 8 条, top score 53.35
legacy-zstd-decode (代码题) -> evidence 8 条, top score 19.63
```

两题都有证据，`19.63` 也不算低——**绝对分数阈值难以区分**。于是测量完整分布。

## 3. 全冻结集的证据分布（决定性数据）

| 题 | 组 | 证据数 | top | spread | 不同路径数 |
| --- | --- | ---: | ---: | ---: | ---: |
| mixed-layout-gate-and-script | mixed | 8 | 53.65 | **33.49** | 6 |
| core-crate-naming | **docs** | 8 | 53.35 | **34.43** | 6 |
| mcp-child-reaping | **code** | 8 | 36.15 | 11.44 | 6 |
| mixed-approval-doc-and-code | mixed | 8 | 30.19 | 11.66 | 8 |
| doc-session-store-naming | **docs** | 8 | 27.19 | **5.88** | 5 |
| cli-entry-assembly | code | 8 | 26.92 | 9.17 | 7 |
| jsonl-tail-policy | code | 8 | 26.67 | 6.10 | 6 |
| mixed-core-naming-and-impl | mixed | 8 | 25.60 | 10.66 | 8 |
| approval-registry-ttl | code | 8 | 23.48 | 10.14 | 7 |
| legacy-zstd-decode | **code** | 8 | 19.63 | **6.70** | 7 |
| subagent-delegation-digest | code | 8 | 8.42 | 1.98 | 5 |
| writer-backpressure | code | **0** | 0 | — | 0 |
| approval-digest-enforced | code | **0** | 0 | — | 0 |
| layout-stage-gate | code | **0** | 0 | — | 0 |
| **doc-crate-inventory** | **docs** | **0** | 0 | — | 0 |
| **doc-dependency-direction** | **docs** | **0** | 0 | — | 0 |
| **doc-lib-rs-rules** | **docs** | **0** | 0 | — | 0 |
| **doc-stage-gate** | **docs** | **0** | 0 | — | 0 |
| negative-weak-doc-single-evidence | negative | 0 | 0 | — | 0 |

## 4. 为什么没有可用阈值

**（a）同类内跨度极大，跨类重叠严重。**

- 文档题 spread：`core-crate-naming` **34.43** vs `doc-session-store-naming` **5.88**，差 6 倍；
- 代码题 `legacy-zstd-decode` 的 **6.70**，正好落在文档题区间内。

任何阈值落在 5.88～34.43 之间，都会同时误判至少一题。

**（b）更致命：一半文档题证据数为 0。**

`doc-crate-inventory`、`doc-dependency-direction`、`doc-lib-rs-rules`、`doc-stage-gate` 四道**真正的文档题，证据数全是 0**。

对一个证据数为 0 的文档题，任何基于证据的门控都不会放宽 prior——**而这四道题恰恰是最需要帮助的题**。

同时纯代码题 `writer-backpressure`、`approval-digest-enforced` 的证据数也是 0。**「证据为 0」无法区分「文档题但召回失败」与「代码题」。**

## 5. 补充实验：「路由 + 策略门控」两半必须同时，但代价仍不可接受

S 轮数据里还有一个可用的线索：四道零证据的文档题，**证据为 0 是因为路由走了 `general`（通道关闭），不是召回失败**。

逐题强制 `doc_intent` 后：

| 题 | general | doc_intent |
| --- | --- | --- |
| `doc-crate-inventory` | 缺席 | 缺席（召回缺口） |
| `doc-dependency-direction` | 缺席 | 缺席（召回缺口） |
| `doc-lib-rs-rules` | 缺席 | **第 1 名** |
| `doc-stage-gate` | **第 5 名** | 第 8 名（更差） |

**只有 `doc-lib-rs-rules` 能靠路由救回。** 于是设计最窄规则：「规范性措辞 + 点名具体文件」。全 42 条问句实测**只翻转 1 条**，构造上不可能伤到其他题。

### 但路由单独无效

回归门结果：**零变化**（15/20、2/10、2/9、2/10）。

查因：

```text
auto 路径：路由返回 doc_intent ✓  但目标文档仍缺席
文件第 1 名是 crates/app-server-protocol/src/lib.rs
```

这正是 R 轮发现的 `source` 问题：auto 下 `source="auto"`，三个代码偏向 prior 生效，把 `lib.rs` 顶上去。验证「加 `source="configured"`」后**目标升到第 1**。

### 两半同时应用：收益与回归并存

| | file | section | symbol | answer | mrr |
| --- | ---: | ---: | ---: | ---: | ---: |
| 基线 | 15/20 | 2/10 | 2/9 | 2/10 | 0.352976 |
| 路由 + 策略门控 | 15/20 | **4/10** | 2/9 | **3/10** | **0.387143** |

但回归门（snippet 模式）抓到：

```text
legacy-zstd-decode  lost file_hit
mcp-child-reaping   lost symbol_hit
```

**与 R 轮完全相同的回归。** 原因也一样：这两道代码题被判成 `doc_intent`，代码偏向 prior 是它们唯一的兜底。路由规则只翻转 1 条，无法把这两题拉回代码通道。

### 停损

| 改动 | 处置 |
| --- | --- |
| 按证据门控 prior | 否决（信号无区分力，见第 4 节） |
| 「规则+文件名」窄口径路由 | **回滚**（单独零收益；配合门控则引入回归） |
| 按策略名门控 prior | **回滚**（引入两处回归） |

工作树回到基线，回归门 `GATE PASSED`，全量 2945 passed。

## 6. 结论

**证据门控不可行，不是实现问题，是信号没有区分力。**

根因在于因果方向错了：

```text
证据是文档通道的输出
文档通道要先有召回才能产出证据
而需要帮助的文档题，正是因为召回失败才没有证据
```

**用「召回是否成功」来决定「是否帮召回」，是循环依赖。**

而绕开循环依赖的唯一路径（按策略名门控 prior）会把误判的代码题一起放松，产生固定两处回退。

## 7. 这轮否掉了什么

| 出路 | 结论 |
| --- | --- |
| 行为特征（点名文件/符号）的窄口径路由 | **零噪声但零收益**；与 prior 门控合用则回归 |
| 按证据动态切换 prior | **否决**：信号无区分力 + 循环依赖 |
| 按策略名门控 prior | **否决**：固定两处回归 |

到此为止，**六次尝试（T-02、M3、N2、R、S 两个子实验）全部证伪**，覆盖路由、召回、排序、prior 门控四个层面。

## 8. 现在能说什么

1. **当前 15/20、section 2/10 是这套机制的真实能力边界**，不是某个 bug。
2. **提升它需要改变机制本身**，而非调整参数。已排除：λ、证据窗口、FTS 上限、标题/路径权重、词形归一、测试符号惩罚、prior 门控（两种）、路由谓词（三种）。
3. 唯一未被排除的是**词法匹配之外的方法**（嵌入/学习排序），但需外部模型托管，与离线确定性前提冲突。

一个仍未被检验的观察：`doc-stage-gate` 在 `general` 下排第 5、`doc_intent` 下排第 8——**有些题放宽文档通道反而更差**。这说明通道开闭不是单调的，但这也意味着必须逐题判定，不具备可泛化性。

## 9. 状态

- `src/` 零 diff
- 全量 2945 passed / 5 skipped / 0 failed
- 回归门 `GATE PASSED`（15/20、2/10、2/9、2/10、mrr 0.352976）
- 新增探针：[s_evidence_signal.py](../../artifacts/doc_retrieval_replay/s_evidence_signal.py)、[s_route_blast_radius.py](../../artifacts/doc_retrieval_replay/s_route_blast_radius.py)、[s_trade_report.py](../../artifacts/doc_retrieval_replay/s_trade_report.py)
