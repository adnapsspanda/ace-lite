# N1 出口：常驻回归门已建，`layout-stage-gate` 的根因是 PowerShell 解析器

2026-12-11 · 起点 `981a463` · 依据 [下一阶段计划](DOC_RETRIEVAL_NEXT_PLAN_2026-12-11.md) N1

**回归门已建成并自证会失败；`layout-stage-gate` 的根因从「未知」变成「PowerShell 函数未被解析」——这是可修的真实 bug，不是上限。** 全量 2939 passed / 0 failed，`src/` 零改动。

## 1. 回归门

一条命令：[regression_gate.py](../../artifacts/doc_retrieval_replay/regression_gate.py)

```powershell
.\.venv\Scripts\python.exe artifacts\doc_retrieval_replay\regression_gate.py
```

每次从 `git archive 5583019` 重建冷语料，跑 refs/snippet 双模式，与 [regression_baseline.json](../../artifacts/doc_retrieval_replay/regression_baseline.json) 比对。退出码非零即失败。

当前基线：

| 模式 | file | section | symbol | answer | mrr@8 |
| --- | ---: | ---: | ---: | ---: | ---: |
| refs | 15/20 | 2/10 | 2/9 | 2/10 | 0.352976 |
| snippet | 15/20 | 2/10 | 2/9 | 2/10 | 0.352976 |

### 建门过程中修掉的三个缺陷

**缺陷 1 · 全零基线**

第一版用 `powershell Expand-Archive` 解压，失败静默，产出了 **file 0/20** 的基线。一个以零为基准的门永远不会失败——比没有门更糟。

- 改用 `zipfile` 解压；
- 解压后校验 `docs/directory-conventions.md` 存在，缺失直接报错退出；
- **拒绝写入 file_hits=0 的基线**（返回码 3）。

**缺陷 2 · 逐题比对整列失效**

`COLUMNS` 用的是汇总字段名（`file_hits`），而逐题字段是单数（`file_hit`）。`old.get("file_hits")` 恒为 None，**逐题比对从未生效**。

拆成 `SUMMARY_COLUMNS` / `CASE_COLUMNS` 两组常量。

**缺陷 3 · 自检本身是空测**

`verify_gate_fails.py` 第一次跑就抓到：构造的 current 与 baseline **共享同一对象引用**，改 current 等于改 baseline，于是「单题丢失」检测不出来。

deep-copy 后四项自检全绿：

```text
ok  identical data passes
ok  lowered column detected: refs: file_hits regressed 15 -> 14
ok  per-case loss detected (writer-backpressure)
ok  missing mode detected: snippet: missing baseline or current result
```

**这条值得记住：缺陷 2 是缺陷 3 发现的。如果自检脚本自己就是空测，前两个缺陷都不会暴露。**

## 2. `layout-stage-gate` 分层结论

| 层 | 结果 |
| --- | --- |
| 索引 | ✅ **在**，`scripts/` 共 13 个脚本全部入索引 |
| 索引符号数 | 61 |
| top-8 | ❌ 不在（首次丢失） |
| priors rows | 不在（从未进入候选池） |
| chunks | 不在 |

**不是索引器排除了 `scripts/`，也不是排序把它挤出去——它拿不到候选分。**

### 真正的根因

脚本里有 2 个真实函数：

```powershell
39: function Fail([string]$rule, [string]$message) {
43: function Check([string]$name, [string]$scriptblock) {
```

但索引器产出的 61 个符号里，**一个函数都没有**：

```text
distinct names: [
  'CmdletBinding', 'Collections', 'Generic', 'IO', 'List',
  'Path', 'System', 'ValidateSet', 'regex', 'scriptblock',
  'string', 'switch'
]
```

全是**类型名和属性名**。PowerShell 解析器把 `param(...)` 里的类型标注、`[CmdletBinding()]` 之类的属性当成了符号，而 `function` 关键字完全没被识别。

后果：该文件没有任何可被查询词匹配的符号名（`Fail`、`Check` 也不会命中「script/enforces/stage」），文件分接近 0，进不了候选池。

**这解释了为什么 `layout-stage-gate` 反复出现在各轮失败名单里却查不出原因：前面的分层追踪都止步于「文件层缺席」，没有下钻到符号提取。**

## 3. 为什么本轮不改它

修 PowerShell 解析器是**索引器层**的改动，会改变所有 `.ps1`/`.sh` 文件的符号集，进而改变候选分和缓存内容。按规划「每项改动必须与冻结集配对」，这需要：

1. 独立的解析器修复与单测；
2. 缓存 schema 版本提升（符号集变了）；
3. 全量配对验证，确认代码题零回归。

这超出 N1「纯加固」的范围，属于 N2 之后的新工作项。本轮只交付分层结论。

## 4. N1 出口门核对

| 门 | 结果 |
| --- | --- |
| 一条命令跑出四列基线并与冻结值比对 | ✅ `regression_gate.py`，退出码语义明确 |
| 三条上限各有可执行探针 | ✅ 符号零交集（`m5_symbol_classify.py`）、inventory 41 名（`m4_ws_d_experiment.py`）、路由无余量（`m3` 记录） |
| `layout-stage-gate` 有首次丢失层结论 | ✅ 首次丢失在 top-8，**根因定位到 PowerShell 符号提取** |

## 5. 对计划的修正

原计划把 `layout-stage-gate` 归为「独立入口问题，先探针」。探针结果是**具体的解析器 bug**，应升级为可施工的工作项：

| 原归类 | 实际 | 建议 |
| --- | --- | --- |
| 独立入口问题 | PowerShell 函数未被解析 | 新增 N4：`scripts/*.ps1` / `*.sh` 符号提取修复，含缓存 schema 提升与全量配对 |

同时这也说明：**14/20 的 file 命中里，脚本类问题是被一个解析器 bug 卡住的，不是机制上限。**

`src/` 本轮零 diff。
