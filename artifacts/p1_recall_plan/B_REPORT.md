# 方案 B 落地报告（B1 → B2）

- 分支：`b-p1-lexical`，基点 `bf43a86`
- 代码提交：`4e80ac2`（B 实现 `3d16d29` + 证据回退修正 `ba44cee` + 补充测试；报告与冻结包随后提交）
- 数据：`tilapia/benchmark/p0_evidence_anchor_dev/cases.yaml` 的 9 道开发题（与 `dev_expectations.json` 一致）
- 未读取任何 `holdout*`、`reviews/prompts` 等留出材料；未按用例 id/标签调参，规则只依赖查询串本身。

## 1. 结论

1. **B1（词项信号在 96→24 截断前参与，最终排序只加一次）**：开关打开后 9 题命中集合仍为 8/9，**召回变化 0/9**，`scoring-11` 仍缺席，符合设计预期；但排序有收益：命中@1 由 6 升到 7，MRR 0.7593→0.8333。
2. **B2（索引补字符串字面量，接同一词项通道，候选窗扩到 384、池仍为 24）**：`scoring-11` 进入 **Top8（第 8 名）**，全量 9/9 命中；命中@1 8/9，MRR **0.9028**，2 KiB 与 4 KiB 证据覆盖均为 **9/9**。Top3 未达成（第 8 名）。
3. **仅扩池（96）不可行**：命中@1 掉到 3/9，MRR 0.5，证据覆盖 7/9，说明 B 的收益来自词项/字面量信号，而不是窗口变大。
4. 开关默认关闭；关闭时同一索引、去掉全部新增 `literals` 字段后，9/9 题 plan-quick 结果（候选、行、分数、诊断）完全一致，见 7.1 与冻结包，证明默认路径不读新字段。
5. `scoring-11` 的第 8 名很脆：`summaries.py` 融合分 9.9941，仅比 `tuning_report.py` 的 10.0372 低 0.043，且第 9 名紧邻；属于“刚进 Top8”，不应视为稳定 Top3 能力。

## 2. 代码改动

### B1：词项通道进入候选选择
- 新增 `src/ace_lite/plan_quick_content_boost.py`：纯函数词项抽取、仓库词表/文档频率、按文件打分。
- `build_plan_quick` 在 `select_initial_candidates` **之前**计算 `content_settings`，对 shortlist 应用一次 `content_boost`，写回候选的 `score`；最终 `score_plan_quick_rows`/融合排序只读该分数，**不二次加项**。
- 候选池仍是 `runtime_profile.top_k_files`（默认 24）。
- `PlanQuickScoredRow` 增加可选 `content_boost` / `content_terms`，仅开关打开时出现在 JSON，便于解释。
- 新 CLI 开关 `--content-boost/--no-content-boost`（默认跟随 `ACE_LITE_PLAN_QUICK_CONTENT_BOOST`，默认 false）。

### B2：索引字面量 + 同一通道
- `ParseResult.literals` + `TreeSitterEngine._extract_string_literals`：语言无关收集短字符串字面量，单文件上限 64 条、单条 64 字符，去重后写入索引（仅非空时写，旧索引兼容）。
- 词项通道同时匹配 symbol、字符串字面量；两个字面量命中额外 `+0.5`（成对锚点），单文件 `cap=6.0`。
- `reach_factor=4`（env `ACE_LITE_PLAN_QUICK_CONTENT_BOOST_REACH_FACTOR`）：仅开关打开时把选择窗扩到 `top_k*4=384`，池仍 24，保证 BM25 看不到的字面量文件有机会进入最终窗口。
- 权重：`per_term=2.0`、`per_subterm=0.5`、`per_literal=2.0`、`literal_pair_bonus=0.5`、`cap=6.0`、`df_cap=0.10`、`min_term_len=4`。

## 3. 三组对照（同一索引）

- 基线：`bf43a86` 代码 + 自身全量索引（1098 文件）。
- 仅扩池：`bf43a86` + `repomap_top_k=96`（shortlist 384，池 96），基线索引。
- B1 / B：当前代码 + 当前全量索引（1101 文件），B1 用 `reach_factor=1`（shortlist 96，池 24），B 用默认 4（shortlist 384，池 24）。

| 组 | shortlist | 池/截断 | 命中@1 | 命中@3 | 命中@5 | 命中@8 | MRR | 平均噪声率 | 2 KiB 证据覆盖 | 4 KiB 证据覆盖 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 基线 bf43a86 | 96 | 24 | 6/9 | 8/9 | 8/9 | 8/9 | 0.7593 | 0.8611 | 8/9 | 8/9 |
| 仅扩池 96 | 384 | 96 | 3/9 | 5/9 | 7/9 | 8/9 | 0.5000 | 0.8611 | 7/9 | 7/9 |
| B1（开关开，reach=1） | 96 | 24 | 7/9 | 8/9 | 8/9 | 8/9 | 0.8333 | 0.8611 | 8/9 | 8/9 |
| **B（开关开，reach=4）** | 384 | 24 | **8/9** | 8/9 | 8/9 | **9/9** | **0.9028** | **0.8472** | **9/9** | **9/9** |

噪声率 = Top8 中非该题必要文件的占比（重复路径按一个计）；平均噪声率下降来自 `scoring-11` 由 1.0 降到 0.875，其余题不变。

### 逐题必要文件名次

| 开发题 | 基线 | 仅扩池 | B1 | B | B 是否进 Top3/5/8 |
|---|---:|---:|---:|---:|---|
| academic-query-expansion-exception-name-11 | 1 | 3 | 1 | 1 | ✓/✓/✓ |
| academic-query-expansion-error-pattern-12 | 1 | 2 | 1 | 1 | ✓/✓/✓ |
| ace-index-cache-05 | 1 | 1 | 1 | 1 | ✓/✓/✓ |
| ace-indexer-core-06 | 1 | 1 | 1 | 1 | ✓/✓/✓ |
| ace-lsp-broker-07 | 1 | 1 | 1 | 1 | ✓/✓/✓ |
| academic-plan-quick-control-10 | 1 | 4 | 2 | 1 | ✓/✓/✓ |
| ace-repomap-builder-04 | 2 | 6 | 1 | 1 | ✓/✓/✓ |
| ace-benchmark-scoring-11 | 缺席 | 缺席 | 缺席 | **8** | ✗/✗/✓ |
| ace-schema-validation-13 | 3 | 4 | 1 | 1 | ✓/✓/✓ |

“缺席”指该题必要文件不在最终 24 池内，无法进入 Top8。B 保留了基线所有既有必要组（9 题中 8 题原有必要文件仍在 Top8，`scoring-11` 为新增），未挤出任何既有必要文件。

### 候选窗与截断（B）

9 题均为：shortlist 384、`truncation_index=24`、`pooled_size=24`、最终 Top8。`boosted_candidate_count` 5–91；词表构建 `vocabulary_ms` 441–452 ms。

### `ace-benchmark-scoring-11` 细节

查询词项：`precision_at_k`、`noise_rate`、`scoring`；`boosted_candidate_count=88`。

B 的 Top8：

1. `src/ace_lite/benchmark/runner.py` — 12.9653（boost 6.0，封顶）
2. `scripts/ralph_wiggum_iterate.py` — 11.6676（boost 6.0）
3. `src/ace_lite/cli_app/commands/benchmark.py` — 11.1308（boost 3.0）
4. `src/ace_lite/scoring_config.py` — 10.9321（boost 2.0）
5. `src/ace_lite/benchmark/scoring.py` — 10.5737（boost 2.0）
6. `src/ace_lite/benchmark_ops/support.py` — 10.1975（boost 4.5）
7. `src/ace_lite/benchmark/tuning_report.py` — 10.0372（boost 4.0）
8. **`src/ace_lite/benchmark/summaries.py` — 9.9941（boost 4.5 = 2 字面量 ×2.0 + 成对 0.5）**

`summaries.py` 的字面量包含 `precision_at_k`、`noise_rate`（全文件 64 条）；其基线融合分约 5.494，加 4.5 后刚好超过第 9 名。

## 4. 2/4 KiB 有效证据

以 B 的 Top8 作为证据构建输入，`evidence_window.build_evidence_block(max_files=8)`：

| 预算 | 基线覆盖 | B 覆盖 | B 平均字节 | B 平均窗口 |
|---|---:|---:|---:|---:|
| 2 KiB | 8/9（`scoring-11` 缺） | **9/9** | 2048 | 4.1 |
| 4 KiB | 8/9（`scoring-11` 缺） | **9/9** | 4096 | 4.3 |

B 逐题 2 KiB 必要文件命中数 / 字节 / 窗口：exception-name 2/2048/6、error-pattern 2/2048/3、index-cache 1/2048/4、indexer-core 1/2048/3、lsp-broker 1/2048/5、plan-quick-control 1/2048/3、repomap-builder 1/2048/3、benchmark-scoring 1/2048/5、schema-validation 1/2048/5。4 KiB 覆盖相同，窗口数 3–6。

### 4.1 两个「1–10 行」统计必须分开（同口径跨版本重算）

本节按评审口径补算，两个指标不要混用：

- **a：真实锚点位于第 1–10 行**的窗口数，要求 `anchor != ""` 且 `1 <= anchor_line <= 10`。
- **b：窗口实际起始行落在第 1–10 行**的窗口数，只看 `start_line`，与 `anchor_line` 无关。

清空回退窗口的 `anchor_line` 只会让 a（以及 `anchor_line_histogram["1-10"]`）归零，不能推出 b 归零；下表把两者分列。`bf43a86` 的回退窗口会把最佳词项行泄漏进 `anchor_line`，导致「回退行非零」和直方图桶虚高；`23d476f` 修掉了这一点。本分支已把 `23d476f` cherry-pick 为 `ba44cee`，因此当前 B 与 `23d476f` 的锚点统计一致。

同根、同题、同候选文件，仅切换 `evidence_window.py` 版本；`max_files=8`：

**B 的 Top8 作为证据输入**

| 版本 | 预算 | 窗口 | 回退窗口 | a（锚点 1–10） | b（起始行 1–10） | 回退行 anchor_line 非零 | 锚点越界 | 直方图和 = 窗口数 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| bf43a86 | 2 KiB | 37 | 15 | 0 | 0 | **13** | 0 | 9/9 |
| bf43a86 | 4 KiB | 39 | 16 | 0 | 1 | **15** | 0 | 9/9 |
| 23d476f | 2 KiB | 37 | 15 | 0 | 0 | 0 | 0 | 9/9 |
| 23d476f | 4 KiB | 39 | 16 | 0 | 1 | 0 | 0 | 9/9 |
| 当前 B（`ba44cee`） | 2 KiB | 37 | 15 | 0 | 0 | 0 | 0 | 9/9 |
| 当前 B（`ba44cee`） | 4 KiB | 39 | 16 | 0 | 1 | 0 | 0 | 9/9 |

**基线 bf43a86 的 Top8 作为证据输入（补强对照）**

| 版本 | 预算 | 窗口 | 回退窗口 | a | b | 回退行 anchor_line 非零 | 锚点越界 | 直方图和 = 窗口数 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| bf43a86 | 2 KiB | 37 | 18 | 0 | 2 | **16** | 0 | **7/9** |
| bf43a86 | 4 KiB | 42 | 22 | 0 | 3 | **21** | 0 | **7/9** |
| 23d476f | 2 KiB | 37 | 18 | 0 | 2 | 0 | 0 | 9/9 |
| 23d476f | 4 KiB | 42 | 22 | 0 | 3 | 0 | 0 | 9/9 |
| 当前 B（`ba44cee`） | 2 KiB | 37 | 18 | 0 | 2 | 0 | 0 | 9/9 |
| 当前 B（`ba44cee`） | 4 KiB | 42 | 22 | 0 | 3 | 0 | 0 | 9/9 |

`bf43a86` 直方图 7/9 的两题是 `ace-repomap-builder-04` 与 `ace-benchmark-scoring-11`：两题 `anchor_line_histogram["1-10"]` 记为 1，但真实锚点 a=0，多出的桶来自回退词项窗泄漏的 `anchor_line`。修正版把这两题改为 `no-anchor` 桶。两个版本下 a 均为 0（2/4 KiB、两套候选输入），b 分别为 B 候选 0/0（2 KiB）与 0/1（4 KiB）、基线候选 2/2（2 KiB）与 3/3（4 KiB）；因此不能用 a=0 推断 b=0，也不能把 b 的非零解释为真实锚点命中。此修正只影响锚点账目，不改变第 3 节的名次与第 4 节开头 8/9→9/9 的覆盖结论。

## 5. 延迟、体积与内存

同一机器、同一工作区、同版本索引；每组件 10 个新进程冷启动，随后每进程 200 次热查询。p50/p95 为毫秒，RSS 为进程峰值。

| 组 | 冷启动进程 p50 / p95 | 首次查询 p50 / p95 | 热查询 p50 / p95 | RSS p50 |
|---|---:|---:|---:|---:|
| 基线 bf43a86 | 585.8 / 634.4 | 363.2 / 409.5 | 154.1 / 179.8 | 117.8 MB |
| B1（开关开，reach=1） | 1071.4 / 1274.5 | 861.1 / 1021.2 | 617.1 / 644.6 | 123.0 MB |
| **B（开关开，reach=4）** | 1024.5 / 1199.4 | 858.2 / 968.6 | **647.9 / 675.7** | 123.1 MB |

B/基线：冷启动 **1.75x**，首次查询 **2.36x**，热查询 p50 **4.20x**（p95 3.76x）。**热延迟未达标，仍是开放的验收项**，不能按通过处理。此前表里的 375/865 ms 是另一次运行，本次以同机重复测量为主口径，两者都保留了原始记录。

构建成本单列（每版本 5 次全量索引，输出路径每次唯一；中位数）：

| 指标 | 基线 bf43a86 | B | 变化 |
|---|---:|---:|---:|
| 全量构建 wall | 2.648 s | 3.173 s | +0.525 s（+19.8%） |
| 构建进程 RSS | 184.2 MB | 186.1 MB | +1.9 MB |
| 索引文件数 | 1098 | 1101 | +3 |
| JSON 体积 | 18,635,192 B | 19,711,037 B | +1,075,845 B（+5.77%） |
| 含字面量的文件 | 0 | 903 | — |

索引 sha256：基线 `bed83b5e...b4e05`，B `1995106b...19f646`（完整值见冻结包 `params.json`）。B 的额外延迟主要来自每次检索重建仓库词表（`vocabulary_ms` 约 440 ms），尚未按索引哈希缓存。

## 6. 测试与静态检查

- 新增 `tests/unit/test_plan_quick_content_boost.py`（8 项）：字符串字面量、通用词不抽取、重复堆词只计一次、无匹配、测试路径不 boost、成对奖励且不超 cap、开关关闭原样返回、显式 False 不被 env 覆盖。
- 新增 `tests/unit/test_parser_literals.py`（3 项）：Python 字面量入库、过短/纯数字/空串跳过、去重。
- 新增 `tests/unit/test_plan_quick.py::test_plan_quick_switch_off_does_not_read_literals_field`：构造真实小索引，删掉所有 `literals` 后跑默认关闭路径，断言 `candidate_files` 与 `rows` 完全一致、`content_channel is None`。
- 证据锚点账目：`test_fallback_rows_never_fill_anchor_buckets` 断言回退/不可见锚点行的 `anchor==""`、`anchor_line==0`、直方图 `1-10` 桶等于真实锚点 a；`test_window_start_bucket_is_separate_from_anchor_bucket` 构造「窗口起始行 ≤10 但无真实锚点」的夹具，断言 a=0、b≥1、回退行 `anchor_line` 非零数为 0、锚点越界为 0、直方图总和等于窗口数。
- 开关关闭等价性：基线代码 vs 当前代码（同索引、同根、14 题）候选列表与行路径 JSON 完全一致；冻结包另用 9 题做「删 literals 字段」对照，9/9 一致。
- 全量（干净环境 `/tmp/opencode/ace-b-venv`，`pip install -e .` 后）：`pytest -q` → **3125 passed, 9 skipped**。
- `ruff check src tests` → **All checks passed**；新增/改动文件已 `ruff format`。

### 6.1 `test_mcp_service_health_reports_defaults` 是环境问题（已定位）

此前该测试在工作区失败，不是服务、端口或凭据缺失。`tests/conftest.py` 把当前工作区 `src` 插入 `sys.path`，于是 `ace_lite` 从本工作区加载，而 venv 的 editable install 声明的 `source_root` 仍指向 `tilapia`；`service_health.py:137-143` 因此加入 `runtime_source_root_mismatch` 事实，健康状态降为 `warning`（`reason_codes=["runtime_sync_mismatch"]`）。证据：同一测试在 `tilapia` 工作区 **1 passed**；在新建 `/tmp/opencode/ace-b-venv` 并 `pip install -e .` 后也 **1 passed**，全量 3125 通过。复验方法就是在本工作区重建可编辑安装，或统一用 `PYTHONPATH=src` 启动；不需要改服务配置。

## 7. 风险与后续

1. `scoring-11` 第 8 名与第 9 名分差仅约 0.04，换索引/小改代码就可能跌出；若要求稳定 Top3，需要更强的字段级信号（如字面量共现加权或 benchmark 领域先验），但不能用留出集调。
2. 开关打开时每次检索重建词表约 440 ms，应改为按索引 mtime/哈希缓存。
3. 索引体积 +5.7%，若在意体积可把单文件字面量上限从 64 降到 32；本次未改，以保留召回。
4. 默认关闭保持不变；是否默认开启应由留出集决定，本次未读取留出材料。
5. 热查询 4.20x 的回退是当前最大验收缺口；词表缓存是首要优化点，优化后必须用同一套指标复测，不能只报冷启动。

## 8. 补充：V08/V09/V11 与冻结包

`V08/V09/V11` 在仓库与现有 artifact 中没有字面标签，本文按引擎用例映射为 `ace-memory-dual-08` → `src/ace_lite/memory/dual_channel.py`、`ace-mcp-client-09` → `src/ace_lite/memory_clients/mcp_client.py`、`ace-benchmark-scoring-11` → `src/ace_lite/benchmark/summaries.py`。前两题不在 9 题开发触发集内，仅作旁证，未据此调参。

| 用例 | 基线名次 | 仅扩池 | B1 | B | B 噪声 |
|---|---:|---:|---:|---:|---:|
| V08 `dual_channel.py` | 1 | 2 | 1 | 1 | 0.875 |
| V09 `mcp_client.py` | 1 | 1 | 1 | 1 | 0.875 |
| V11 `summaries.py` | 缺席 | 缺席 | 缺席 | 8 | 0.875 |

冻结包：`artifacts/p1_recall_plan/freeze_4e80ac2/`，含 `params.json`（索引 sha256/体积、24 池/96 选择窗/384 短名单、通道权重、字面量抽取上限）、`dev_metrics.json`（四组逐题 Top8）、`score_dev.py`（只从 Top8 复算名次/hit@k/MRR/噪声）、`baseline_literals_probe.py` 及结果、`FREEZE.md`、`MANIFEST.sha256`。冻结源码快照不再以 tar.gz 入库：`src/ tests/ pyproject.toml` 由 `scripts/rebuild_freeze_4e80ac2.sh --check` 从 commit `4e80ac2` 逐字节重建并与 sha256 `957ab32d…4073d` 比对（详见 `FREEZE.md` 的 Rebuilding 一节）。包内文件校验从仓库根执行 `sha256sum -c artifacts/p1_recall_plan/freeze_4e80ac2/MANIFEST.sha256`。

`baseline_literals_probe_result.json`：删除 897 个文件的 `literals` 字段后，9/9 题结果与保留字段时完全相同（0 mismatch），说明默认/基线路径不读该字段。

### 8.1 逐题完整指标与挤出检查

| 开发题 | 基线 RR | 仅扩池 RR | B1 RR | B RR | B 噪声 | B Top3/5/8 |
|---|---:|---:|---:|---:|---:|---|
| exception-name-11 | 1.0 | 0.3333 | 1.0 | 1.0 | 0.75 | ✓/✓/✓ |
| error-pattern-12 | 1.0 | 0.5 | 1.0 | 1.0 | 0.75 | ✓/✓/✓ |
| index-cache-05 | 1.0 | 1.0 | 1.0 | 1.0 | 0.875 | ✓/✓/✓ |
| indexer-core-06 | 1.0 | 1.0 | 1.0 | 1.0 | 0.875 | ✓/✓/✓ |
| lsp-broker-07 | 1.0 | 1.0 | 1.0 | 1.0 | 0.875 | ✓/✓/✓ |
| plan-quick-control-10 | 1.0 | 0.25 | 0.5 | 1.0 | 0.875 | ✓/✓/✓ |
| repomap-builder-04 | 0.5 | 0.1667 | 1.0 | 1.0 | 0.875 | ✓/✓/✓ |
| benchmark-scoring-11 | 0.0 | 0.0 | 0.0 | 0.125 | 0.875 | ✗/✗/✓ |
| schema-validation-13 | 0.3333 | 0.25 | 1.0 | 1.0 | 0.75 | ✓/✓/✓ |

B 与基线逐题比较：8 题原有必要文件仍在 Top8，`scoring-11` 为唯一新增；**没有挤出任何既有必要组**。9 题平均噪声 0.8611→0.8472，仅 `scoring-11` 由 1.0 降到 0.875，其余不变。
