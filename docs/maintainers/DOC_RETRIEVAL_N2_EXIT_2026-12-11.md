# N2 出口：PowerShell 函数提取已修复，但脚本召回仍未打通

2026-12-11 · 起点 `e090993` · 依据 [下一阶段计划](DOC_RETRIEVAL_NEXT_PLAN_2026-12-11.md) N1 升级项

**修复了一个真实的解析器缺陷（有红绿测试），但它不是脚本召回的充分条件。** 全量 2945 passed / 0 failed，回归门零退化。

## 1. 根因（N1 定位，本轮修复）

`scripts/check-layout.ps1` 被索引、有 61 个符号，但**一个函数都没有**——只有 `CmdletBinding`、`ValidateSet`、`string`、`scriptblock` 这些类型名。

排查过程纠正了一个初始猜测：**不是 grammar 缺失**。`tree_sitter_language_pack` 对 `powershell` 返回正常 `Parser`，`parse_file` 也返回 `language=powershell, error=None`。

真正的缺陷在符号提取器：

```python
# 通用提取器只看 field name
name_node = node.child_by_field_name("name")
```

而 PowerShell grammar 的结构是：

```text
function_statement
  function
  function_name        <- 名字在这里
  function_parameter_declaration
```

`function_name` 是一个**子节点类型**，不是 field。于是：

1. `function_statement` 被 `kind_for` 正确识别为 function，但拿不到 name；
2. 回退到 `_find_identifier_like`，找到的是 `param(...)` 里的类型标注；
3. 结果：类型名成了符号，函数全丢。

## 2. 修复

[`treesitter_engine.py`](../../src/ace_lite/parsers/treesitter_engine.py) 的通用提取器补两处：

1. 名字回退链加入 `_child_text_by_type(node, "function_name")`；
2. `function_name` 节点本身直接 return，避免被重复记为符号。

新增 `_child_text_by_type` 辅助方法。

### 效果

| | 修复前 | 修复后 |
| --- | --- | --- |
| 符号数 | 61 | 64 |
| 是否含函数 | **否** | **是**（`Fail`、`Check`、`Visit`） |

### 红绿验证

新增 `tests/unit/test_parsers_powershell_functions.py` 6 项：

```text
无修复：4 failed, 2 passed
有修复：6 passed
```

失败信息直接指出缺陷：

```text
AssertionError: hyphenated name lost; got ['CmdletBinding', 'ValidateSet',
'int', 'scriptblock', 'string']
```

## 3. 但脚本召回仍未打通（诚实结论）

修复后重跑 `layout-stage-gate` 分层：

| 层 | 结果 |
| --- | --- |
| 索引 | ✅ 在（13 个脚本） |
| 符号数 | 64（含函数） |
| top-8 | ❌ **仍不在** |
| priors rows | 仍不在 |

原因很直接：**查询词与函数名依然不匹配**。

```text
查询词: script, enforces, only, allowed, crates, exist, each, stage
函数名: Fail, Check, Visit
```

`Fail`/`Check` 是内部辅助函数，不会命中「script enforces stage」这类问句。修好提取**必要但不充分**。

这与 M5 的符号结论同源：**自然语言问句与标识符之间没有共享词汇**。脚本文件只是又一个例证，不是独立的第三个问题。

## 4. 净收益是什么

必须说清楚：**冻结集四列零变化**（回归门确认 15/20、2/10、2/9、2/10 不变）。

收益不在指标上，在于：

1. **修掉一个会影响所有 `.ps1`/`.psm1` 文件的符号提取 bug**。任何以函数名为线索定位 PowerShell 脚本的查询，此前都是失效的。
2. **把「脚本召回失败」从「未知原因」变成「已定性：与 M5 同源的语义鸿沟」**，避免后续再单独为它开工作流。
3. **给 `layout-stage-gate` 一个终态解释**：不再需要反复追踪，它的失败原因已完全确定。

## 5. 对 N4 的影响

原计划建议新增 N4（脚本符号提取修复）。**N4 已完成并关闭**，因为它没有带来预期的检索收益——收益的瓶颈不在提取，在语义匹配。

## 6. 全量验证

| 门 | 结果 |
| --- | --- |
| 新增解析器测试 | ✅ 6 passed（无修复时 4 failed） |
| 全量测试 | ✅ **2945 passed / 5 skipped / 0 failed** |
| 冻结集回归门 | ✅ refs/snippet 双模式零退化，`GATE PASSED` |

`src/` 改动：`treesitter_engine.py` +32 行，`tests/` 新增 1 文件 131 行。
