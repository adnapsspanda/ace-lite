# 文档检索：T0–T3 实施记录

2026-12-11 · 承接 [DOC_RETRIEVAL_HANDOFF_2026-12-11.md](./DOC_RETRIEVAL_HANDOFF_2026-12-11.md)

本文记录交接文档中 T0–T3 的落地结果。**T4（指纹失败独立归因）未做**：本次全量测试 0 失败，交接文档记载的 1 个失败已不复现，无法归因于一个不存在的失败。

## 结论

| 任务 | 状态 | 关键证据 |
| --- | --- | --- |
| T0 · full plan 基线 | 完成 | 10 题逐题表，verdict 9/10、MRR@8 0.3976，冷/热差分明确 |
| T1 · `run_plan` 的 RRF 开关 | 完成 | 显式 `True` 现在 `enabled=true/applied=true`；六种组合符合兼容决策 |
| T2 · 首次淘汰点 | 完成 | §1.1 在预选前为 **743 / 2383**；预选 192，末位 11.038125，目标 9.684286，差 **1.353839** |
| T3 · 章节证据修复 | 完成 | §1.1 升至 **11 / 2383**，分数 11.884286（> 末位 11.038125），三种模式均进最终结果 |

交接文档记载的三个数字（743/2383、9.684286、1.353839）在本次独立复跑中逐位复现。

## T1：RRF 开关的根因

**缺陷**：`build_retrieval_payload` 只为 23 个扁平 CLI 关键字声明了投影，而 `RetrievalConfig` 有 **52** 个字段。凡是只能经 `retrieval_config={...}` 传入的字段，在到达类型化配置之前就被静默丢弃。整个 `multi_channel_rrf_*` 家族和 `bm25_*` / `heur_*` 家族都在其中。

复现（修复前）：

```python
create_orchestrator(retrieval_config={"multi_channel_rrf_enabled": True}).config.retrieval.multi_channel_rrf_enabled
# -> False
```

**修复**：[`orchestrator_factory_retrieval_payloads.py`](../../src/ace_lite/cli_app/orchestrator_factory_retrieval_payloads.py) 增加 `_GROUP_ONLY_RETRIEVAL_FIELDS` 表，把 29 个只能走分组传入的字段全部投影，默认值直接取自 `scoring_config` 常量（与 `RetrievalConfig` 同源，不会漂移）。

**兼容决策**沿用交接文档的语义（`显式开启 OR 策略版本以 v2 开头`），实测六种组合：

| 策略 | 显式值 | configured | effective |
| --- | --- | ---: | ---: |
| v1 | 缺省 | False | False |
| v1 | False | False | False |
| v1 | True | True | **True** |
| v2 | 缺省 | False | True |
| v2 | False | False | True |
| v2 | True | True | True |

**回归防护**：`test_retrieval_payload_projects_every_config_field` 断言投影字段集合与 `RetrievalConfig.model_fields` 完全相等。今后任何新字段漏投影会直接测试失败，而不是静默回到默认值。

## T2：§1.1 的阶段表

语料：DSH `5583019fc913689cfbbca9717e358d2745ca1b2c` 的独立归档副本，默认 v1 策略，完整 `run_plan`。

| 观察点 | §1.1 |
| --- | --- |
| docs evidence | 命中，26–49 行，score 28.6964733（同文件 §2.2 为 28.29756843） |
| 原始 chunk 打分 | `file_prior=6.423130`，`symbol=2.8`，总分 **9.684286** |
| 全池规模 | 2383 |
| 图调整后 → 预选 | 排名 **743**，分数不变 |
| 预选截点 | 前 **192**，末位 **11.038125** |
| 差额 | **1.353839** |
| 最终结果 | 未入选（0 个目标 chunk） |

同文件的 §2.2 与 §1.1 共享完全相同的 `file_prior`（6.423130）——这正是问题所在：文件级先验无法区分同一文件内的正确与错误章节。

## T3：章节证据加分

**新增** [`chunking/section_evidence.py`](../../src/ace_lite/chunking/section_evidence.py)：

- `build_section_evidence_index` 按路径分组，按 `(分数降序, 区间宽度升序, 起始行, 标题)` 稳定排序并记 `rank_in_path`。
- `resolve_section_evidence_bonus` 只在证据区间**覆盖**该 chunk 时给分；嵌套章节取最具体者；同一 chunk 只计一次。
- 归一化 `normalized = 1 - rank_in_path / denominator`，范围 `[0, 1]`；**分母是该文档的证据行数**，随分数一并写入 `score_breakdown`。

加分在 **builder 打分阶段**注入，即在图调整和全局预选截断**之前**——1.353839 的差距必须在淘汰发生的那一步之前补上，事后加分无法复活已被裁掉的行。

**效果**（同一语料、同一配置）：

| | 修复前 | 修复后 |
| --- | ---: | ---: |
| §1.1 排名 | 743 / 2383 | **11 / 2383** |
| §1.1 分数 | 9.684286 | **11.884286** |
| 预选末位 | 11.038125 | 11.038125 |
| 进入最终结果 | 否 | **是**（26–49 行） |

§2.2 只从 1322 升到 748，仍被挡在预选之外——**加分是章节级，不是文件级**，这正是停用条件所要求的区分能力。

### 合并门核对

| 门 | 结果 |
| --- | --- |
| 原问句得到可用答案 | `candidate_files@8` 含目标（第 3）；`candidate_chunks` 含 §1.1，区间 26–49 覆盖第 28 行（遮蔽原因）与第 44 行（`dsh-core`） |
| 泛化与代码保护 | 10 题 verdict 命中 **9/10 → 9/10**，MRR@8 **0.3976 → 0.3976**（未下降）；`core-crate-naming` 的 chunk 命中由 False 转 True，其余 8 题名次逐位不变 |
| 成本与确定性 | token 预算 1200 未超（272）；同分按稳定路径与行号打破；冷跑 `hit=false`、热跑 `hit=true`，冷热文件与章节标识一致 |
| 入口兼容 | v1 默认 / v1 显式 RRF / v2 三种状态均携带 §1.1；quick gate 未改动 |

### 缓存失效

加分改变了 chunk 分数，因此旧缓存必须失效。`runtime_bootstrap` 的 `_build_index_candidate_cache_settings_payload` 的 `chunking` 段新增 `section_evidence_enabled` 与 `section_evidence_weight`——两者任一变化都会产生新缓存键。**这是缺少它时实验看似无效的直接原因**：缓存命中让固定的候选载荷完全绕过了 builder。

### 开关与回滚

`chunk_section_evidence_enabled` 默认 `False`、`chunk_section_evidence_weight` 默认 `0.0`，由 `resolve_section_evidence_weight` 统一解析（两个门都必须满足）。未配置时排名与修复前完全一致。回滚只需把 `policy.py` 的 `doc_intent` 两条改成默认值，无需改代码路径。

λ 只用**训练题**（原问句 `core-crate-naming`）确定，取值 2.2；其余 9 题作为留出集验收。

## 复跑方式

```powershell
cd D:\Dev\ace-lite\repo
$snap = Join-Path $env:TEMP ('docprobe-' + [guid]::NewGuid().ToString()); New-Item -ItemType Directory $snap | Out-Null
git -C D:\Dev\dsh-rust archive -o (Join-Path $snap 'c.zip') 5583019fc913689cfbbca9717e358d2745ca1b2c
Expand-Archive -LiteralPath (Join-Path $snap 'c.zip') -DestinationPath (Join-Path $snap 'corpus')
$root = Join-Path $snap 'corpus'

# 阶段表（三模式 + 冷热差分）
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\doc_stage_probe.py $root artifacts\doc_retrieval_replay\out
# 淘汰点与预选截点
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\preselect_cutoff.py $root artifacts\doc_retrieval_replay\out\cutoff.json
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\locate_drop_stage.py $root artifacts\doc_retrieval_replay\out\locate.json
# 10 题逐题表
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\case_baseline.py $root D:\Dev\dsh-rust\.scratch\ace-lite\eval\cases.yaml artifacts\doc_retrieval_replay\out\cases.json
```

脚本在 `reapply_edits.py` 之外都只读生产函数，不重写选择逻辑。**每个模式必须使用独立的语料副本或独立缓存目录**，否则第一次运行的缓存会让后续模式读到旧载荷。

## 测试

- 定向：`tests/unit/test_chunking_section_evidence.py`（7 项）、`tests/unit/test_orchestrator_factory_retrieval_payloads_support.py`（含六种组合参数化）
- 全量：**2895 passed, 5 skipped, 0 failed**

## 未做与已知限制

1. **T4 未执行**：全量 0 失败，交接文档所述 1 个失败未复现，缺少可归因对象。若后续复现，按原计划交替跑父提交与修复提交。
2. **`layout-stage-gate` 仍未命中**（文件级 miss）：它是纯代码题，与本次文档章节修复无关，属于独立问题。
3. λ=2.2 只用一道训练题确定，样本量不足以声称最优。代码题的"不下降"是留出集实测，不是先验保证。
4. 章节加分只对 docs 通道已有证据的文档生效；若 T2 表首行（证据缺失）出现，需要先修证据召回。
