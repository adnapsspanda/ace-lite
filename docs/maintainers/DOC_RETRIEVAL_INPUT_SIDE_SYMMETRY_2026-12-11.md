# 第三轮复核：输入侧词表的对称缺口

2026-12-11 · 起点 `0a554c6` · 承接 [QUESTION_WORD_FIX](DOC_RETRIEVAL_QUESTION_WORD_FIX_2026-12-11.md)

**一句话：中文侧存在与英文完全对称的 `what`/`which` 缺词，已修。但所有指标都看不见它——因为冻结集 20 道题里中文题数是 0。**

## 1. 复核方法（这次不重写路由）

上一轮我提交的探针自己实现了路由逻辑，基线算出 15/20 而真实是 16/20，因为我没设 `source` 字段，绕开了代码偏向 prior。**本轮所有探针一律调用真实 `resolve_retrieval_policy`，只读它的 `name` 字段。**

探针：[probe_chinese_question_words.py](../../artifacts/doc_retrieval_replay/probe_chinese_question_words.py)

## 2. 找到的缺陷：中文 what/which 缺失

按「how/why 是同一族」的对称性对比双语：

| 族 | 英文 | 中文 | 一致 |
| --- | --- | --- | --- |
| how | doc_intent | doc_intent（如何/怎么） | ✅ |
| why | doc_intent | doc_intent（为什么） | ✅ |
| **what** | doc_intent | **general**（有什么/是什么） | ❌ |
| **which** | doc_intent | **general**（哪些/哪个） | ❌ |

`strong_doc_markers` 的中文段有 `如何`/`怎么`/`怎样`（how）和 `为什么`/`为何`/`为啥`（why），**没有 what/which 对应的词**。这与英文侧刚修掉的缺陷是同一个形状。

## 3. 为什么六轮都没发现

```text
冻结集 20 道题，中文题数 = 0
```

中文只出现在**章节锚点**里（`"3. 依赖方向"`、`"7. 阶段门"`），从没作为问句出现。所以：

- 任何指标都不可能反映它；
- 任何以冻结集为准的回归门都放它过去；
- 它是**真实的用户缺陷**（中文提问 100% 命中，文档通道对这些题从不开启）。

## 4. 修复与验证

`strong_doc_markers` 加入 `什么` / `哪些` / `哪个` / `哪一个`。

| 门 | 结果 |
| --- | --- |
| 全量测试 | **2979 passed / 5 skipped / 0 failed** |
| 回归门 | `GATE PASSED`（18/4/2/4 · 0.475476，**不变**） |
| 上限复核 | 7/7 |

指标不变是预期内：冻结集没有中文题。按 CHARTER 3.1，这属于「指标不变但修掉真实缺陷」——允许合入，但报告必须写明零指标收益。

新增 `tests/unit/test_policy_chinese_question_words.py` 18 项。**已双向验证**：撤掉 policy.py 的改动后有 6 项报红，加回后 18 项全绿。

## 5. 一个必须讲清的边界：`目录`/`文件` 不是缺词

加入标记后仍有中文 which 题走 `general`。追根因**不是缺词**：

```text
哪些目录在每个阶段被允许存在   code_intent=True  -> general
哪些限制在每个阶段被允许存在   code_intent=False -> doc_intent   <- 同义替换即翻转
```

`目录`、`文件` 在 `QUERY_CODE_INTENT_MARKERS` 里，`code_intent` 按设计优先于疑问词。这与 `lib.rs` 把英文题拉回 `general` 是同一设计（已有测试固定）。

**所以没有放宽它。** 放宽会撞上 CHARTER 禁止的回归，且属于改设计了三次都没成的那条路（R/S 两轮）。

探针：[probe_chinese_code_guard.py](../../artifacts/doc_retrieval_replay/probe_chinese_code_guard.py)

## 6. 截断变体 `crat`/`rul`：有真实误匹配，但零收益

`extract_terms.stem()` 把 `crates`→`crat`、`allowed`→`allow`。实测这些截断**确实产生误匹配**：

| 变体 | 路径级多命中 | 例 |
| --- | ---: | --- |
| `crat` | **+15** | `.scratch/`（`scratch` 含 `crat`） |
| `allow` | +2 | `command_allowlist` 两个文件 |
| `rul` | 0 | — |

但**丢弃截断后在做题上的净效果为零**：

```text
file hits: baseline=18   no_truncation=18
losses=none  gains=none
ordering moved on 8 cases (same verdicts)
```

按 CHARTER 3.1「指标不变但修掉真实 bug」才允许改；这里指标不变、**也没修掉任何症状**（顺序动了但结论没动）。**因此不改生产代码**，只留探针记录。

探针：[probe_stem_truncation.py](../../artifacts/doc_retrieval_replay/probe_stem_truncation.py)、[probe_no_truncation_arm.py](../../artifacts/doc_retrieval_replay/probe_no_truncation_arm.py)

## 7. 其他词表复核结论

| 位置 | 结论 |
| --- | --- |
| `has_bugfix_markers` | 中英对称（报错/错误/失败/崩溃/修复 ↔ error/failure/bug/fix），**无缺口** |
| `is_definition_lookup` | 中英对称，且用原始子串匹配——实测 `elsewhere`/`nowhere`/`undefined` 未造成误判（`what ` 先命中） |
| `QUERY_CODE_INTENT_MARKERS` | 中英都有代码词，**无缺口** |
| `_QUERY_CODE_INTENT_WORDS` | 仅英文（config/handler/service…），中文靠上面那张表，**无实际缺口** |

## 8. 对「输入/输出侧」这条经验的补充

| 突破 | 缺陷位置 | 为什么六轮没找到 |
| --- | --- | --- |
| 停用词污染 | 查询**输出**侧 | 都在中间层调参，没人看查询词本身 |
| `what`/`which` 缺失 | 查询**输入**侧（英文） | 同上 |
| 中文 `what`/`which` 缺失 | 查询**输入**侧（中文） | **更隐蔽：评测集本身没有这类样本** |

第三条给出一条新判据：**词表缺陷的盲区 = 评测集的语种/句式覆盖。** 只要冻结集全英文，中文侧的任何词表缺陷都永远绿。建议后续把中文问句纳入冻结集（需人类决定，因为会改基线）。

## 9. 状态

- `src/ace_lite/index_stage/policy.py`：+4 个中文标记（唯一生产改动）
- `tests/unit/test_policy_chinese_question_words.py`：新增 18 项
- `src/` 其余零改动；`git status` 干净
- 探针 5 个，全部调用真实谓词

## 10. 还没解决的

- `doc-lib-rs-rules`：被 `code_intent`（`lib.rs`）+ `source` 门控双重锁着，需另一条「点名文件的文档题」路径；
- `layout-stage-gate`：RANK_GAP，无截断名次 150；
- 符号层 5/6 零词元交集：真语义鸿沟，需外部模型 = 需人类批准。
