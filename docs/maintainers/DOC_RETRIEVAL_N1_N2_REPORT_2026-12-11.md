# 本轮进展：回归门建成、PowerShell 解析修复、窄口径路由回滚

2026-12-11 · 起点 `981a463` · 依据 [下一阶段计划](DOC_RETRIEVAL_NEXT_PLAN_2026-12-11.md)

**N1 完成（回归门 + 分层定位），N2 部分完成（解析器修复合入，窄口径路由回滚）。** 全量 **2945 passed / 0 failed**，回归门零退化。

## 1. 回归门（N1，已合入）

一条命令：[regression_gate.py](../../artifacts/doc_retrieval_replay/regression_gate.py)

```powershell
.\.venv\Scripts\python.exe artifacts\doc_retrieval_replay\regression_gate.py
```

每次从 `git archive 5583019` 重建冷语料，跑 refs/snippet 双模式，与 [regression_baseline.json](../../artifacts/doc_retrieval_replay/regression_baseline.json) 逐列逐题比对，退出码非零即失败。

### 建门过程修掉的三个缺陷

这三个缺陷合起来会让一个「永远通过」的门看起来像有门：

| 缺陷 | 后果 | 修复 |
| --- | --- | --- |
| `Expand-Archive` 静默失败 | 产出 **file 0/20** 的基线，以零为基准永远通过 | 改用 `zipfile`；解压后校验关键文件；**拒绝写入 file_hits=0 的基线** |
| `COLUMNS` 用汇总字段名 | 逐题字段是单数 `file_hit`，`old.get("file_hits")` 恒 None，**逐题比对从未生效** | 拆成 `SUMMARY_COLUMNS` / `CASE_COLUMNS` |
| 自检脚本共享对象引用 | 改 current 等于改 baseline，「单题丢失」检测不出来 | deep-copy |

**第二个缺陷是第三个发现的。** 如果自检脚本自己就是空测，前两个都不会暴露。现在自检证明四件事：相同数据通过、列下降被抓、单题丢失被抓、模式缺失被抓。

## 2. `layout-stage-gate` 根因（N1 定位）

| 层 | 结果 |
| --- | --- |
| 索引 | ✅ 在，`scripts/` 13 个脚本全入索引 |
| 符号数 | 61 |
| top-8 | ❌ 不在（首次丢失） |
| priors rows | 不在 |

**不是索引器排除 `scripts/`，是符号提取坏了。**

## 3. PowerShell 函数提取（N2，已合入）

### 根因

不是 grammar 缺失——`tree_sitter_language_pack` 对 `powershell` 返回正常 Parser。缺陷在通用提取器只看 `child_by_field_name("name")`，而 PowerShell 把函数名放在 **`function_name` 子节点**：

```text
function_statement
  function
  function_name        <- 名字在这
  function_parameter_declaration
```

拿不到名字就回退到扫标识符，于是 `param(...)` 里的类型标注成了符号。

### 修复与效果

| | 修复前 | 修复后 |
| --- | --- | --- |
| 符号数 | 61 | 64 |
| 含函数 | **否** | **是**（`Fail`、`Check`、`Visit`） |

新增 6 项测试，**无修复时 4 项失败**：

```text
AssertionError: hyphenated name lost; got ['CmdletBinding', 'ValidateSet',
'int', 'scriptblock', 'string']
```

### 但脚本召回仍未打通

`layout-stage-gate` 修复后仍不在前八。原因：查询词是 `script/enforces/stage`，函数名是 `Fail`/`Check`——**同一个语义鸿沟**（M5 已测）。修好提取必要但不充分。

冻结集四列零变化。收益在于：任何以 PowerShell 函数名为线索的查询此前都是失效的，这个 bug 影响所有 `.ps1`/`.psm1`。

## 4. 窄口径路由（回滚）

### 实验阶段看起来成功

设计一个极窄的谓词：同时满足「规范性措辞」+「点名具体文件」才转文档通道。

- 影响面：42 条冻结问句里**只有 1 条翻转**，正是 `doc-lib-rs-rules`
- 显式 `retrieval_policy="doc_intent"` 时：file **15→16**、section **2→3**、零回归

### 但真实入口不成立

合入后验证 auto 路径：

```text
auto（窄口径路由已生效）: ['crates/app-server-protocol/src/lib.rs', ...]   target absent
general 基线            : ['crates/app-server-protocol/src/lib.rs', ...]   target absent
```

**两者逐字相同。** 路由确实返回了 `doc_intent`，但执行结果与 `general` 一致。

进一步对比发现：同一句问法，`auto` 与显式 `doc_intent` 的前八完全不同（前者全是 `lib.rs`，后者有三份文档），而两次的 policy 名都是 `doc_intent`。差异来自 `source` 字段（`auto` vs `configured`），它影响 `priors.py` 里三处 `source == "auto"` 的分支。

我尝试用 spy 和强制改 `source` 定位，都因为模块引用绑定而没抓到。**这条链路没有查透，但结论不受影响**：在真实 auto 路径下，窄口径路由没有产生任何收益。

### 按停损规则回滚

规划 N2 要求「任一冻结题掉出前八即回滚」。这里更严重：**没有收益**。已 `git checkout` 撤销，工作树无残留。

## 5. 一个需要后续查清的问题

`auto` 与显式 `doc_intent` 结果不同，是**独立于本轮改动**的既有行为。它意味着：

- 所有「强制 doc_intent 后命中」的实验结论（M1 的 E3、M2 的选型、本轮的窄口径评估）**都不能直接外推到 auto 路径**；
- 之前记录「M3 E3 复现评审的强制 doc_intent 后文件第 2」是对的，但那不是 auto 的行为。

建议列为下一项：查清 `source` 字段在 priors 中的三个分支是否应当在 `doc_intent` 策略下生效。这是**一个可解释性缺陷**，不是性能问题。

## 6. 状态

| 项 | 结果 |
| --- | --- |
| 回归门 | ✅ 合入，自证会红 |
| `layout-stage-gate` 分层 | ✅ 首次丢失 = top-8，根因 = PowerShell 符号提取 |
| PowerShell 解析修复 | ✅ 合入，6 测试（无修复时 4 红），零回归 |
| 窄口径路由 | ❌ 回滚，真实 auto 下无收益 |
| 全量测试 | ✅ 2945 passed / 5 skipped / 0 failed |
| 回归门 | ✅ GATE PASSED，双模式零退化 |
