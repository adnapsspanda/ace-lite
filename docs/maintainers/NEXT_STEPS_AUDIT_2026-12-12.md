# NEXT-STEPS 方案审校（对当前 HEAD 7e4e10c）

2026-12-12 · 审校对象 `NEXT-STEPS.md`（428 行，写于 2026-12-10，声明基线 `f223d2a`）
当前基线 `7e4e10c` · `f223d2a` 是本 HEAD 的**祖先**，中间 **92 个提交**

> 方法：全部数字用 `run_plan()` / `build_mcp_server()` 实跑 + 仓库自带 `ace_lite.token_estimator.estimate_tokens`（后端实测为 `tiktoken`）计算，未从任何文档抄数。探针脚本在 `artifacts/next_steps_audit/`。

---

## 0. 一句话结论

**方案 §2.5 的 5 项「未修」里有 3 项（T1/T2/T3）其实是修好的——而且在方案自己声明的基线 `f223d2a` 上就已经修好，不是后来才修的**（三个修复提交均为 `f223d2a` 的祖先，lead 已用 `git merge-base` 与基线快照双重确认）。**T2 的事实描述更是与代码相反**（代码早已有完整失败隔离）。真正仍成立的只有 D2（指标饱和）与 D4 的一部分（`extract_terms` 不见检索结果、`agent_loop` 默认关）。**D4 的「`need_more_read` 是死枚举」这条在方案自己的基线上就是错的**（emit 自 `2026-04-15` 就存在）。数字方面：payload 从 77,179 → **58,192 tok（−24.6%）**，`score_breakdown` 占比基本没动（55.3% → 55.8%）；MCP schema 22 个仍是 22 个但涨到 **5,701 tok**；skill 文件是 **11 个不是 10 个**。**T10（DPP）与 T8（词项回灌）都高估了收益**：我们的 chunk 闸门实验已定量证明闸门是「token 预算 × 全局分数名次」，不是多样性权重。

**可信度分级**：A 类中标注「已修复」的三项经过了提交拓扑复核；标注「仍存在」的四项（D2×2、D4-a/c/d）都是本次在 `7e4e10c` 上实跑确认的。B 类数字除明确标注「未实测」者，均为实跑值。

---

## 1. 缺陷盘点（A 类）

| # | 断言 | 方案说法 | 当前 HEAD 实测 | 判定 |
|---|---|---|---|---|
| T1 | `--memory-primary` 默认 `mcp`、`--memory-secondary` 默认 `rest` | 未修 | `params_option_core_groups.py:20` `"default": "none"`、`:32` `"default": "none"`；help 文本明写 *"Defaults to 'none' so plan/benchmark stay fully local and fast"* | **已修复**（`af8adca` 2026-12-10，是 HEAD 祖先） |
| T1 实测 | `plan` 25s 超时 + 静默降级 | 25,000ms | 实跑 `run_plan()` 一次 **532.2 ms**（含 7 步 source_plan、22 个 candidate_chunks） | **已消失**（超时源于默认走 `rest`，现已不触发） |
| T2 | `HookBus.dispatch_after` 是裸调用 `result = hook(event)`，无 try/except、无熔断、无失败记录 | 未修，且「`PluginsConfig.enabled` 默认 `True`、示例插件 `trusted: true`」→ 本地插件比远程更不安全 | `hooks.py:10` `DEFAULT_PLUGIN_FAILURE_THRESHOLD = 3`；`dispatch_before`/`dispatch_after` 均走 `_invoke_safely(..., when=...)`；`_record_failure`、`self._disabled`、`is_disabled()`、`drain_failures()` 齐全；**连方案特别点名的 truthiness 陷阱也已处理**（`hooks.py:67-71` 把 `bool(outcome)` 包在 `try` 里）。`tests/unit/test_pipeline_hooks_isolation.py` 存在且有 **7 个测试**（正是方案建议的 7 用例题数） | **已修复**（`6b02d43` 2026-12-10，HEAD 祖先） |
| T2 残留 | `PluginsConfig.enabled` 默认 `True`、示例插件 `trusted: true` | 问题 | `orchestrator_config.py:752` `enabled: bool = True`（**仍是 True**）；`plugins/plan_post_processor/plugin.yaml` 仍 `runtime: in_process` + `trusted: true` | **仍存在，但已不再是缺陷**：隔离已生效，默认开插件 + trusted 也不再击穿 `plan()` |
| T3 | `cache.py` 写入用 `Path.write_text`（Windows 翻 CRLF），digest 对 `read_text()` 结果 re-encode → 永远不等 → memo 永久失效 | 未修 | `_write_cache_payload`（`:434-441`）已改为 `raw_bytes = raw.encode("utf-8")` + `cache_path.write_bytes(raw_bytes)`，注释直接写明 *"Write bytes, not text: Path.write_text applies newline translation on Windows"*；新增 `_cache_content_digest`（`:386-394`）做 `raw.replace(b"\r\n", b"\n")` 再 sha256；`_write_cache_payload` 与 `_load_cache_payload` 两侧**都用** `_cache_content_digest`，口径一致 | **已修复**（`baffdf4` 2026-12-10 `fix(windows): make cache digests and path assertions separator-agnostic`，HEAD 祖先） |
| T3 测试 | — | — | `tests/unit/test_index_stage_cache.py` 存在，**7 个测试**（与方案「7 passed」一致） | 一致 |
| D2 | `recall_at_k` 任意一个 `expected_key` 命中即 1.0，17/17 饱和 | 核心缺陷 | `case_evaluation_matching.py:35` **`recall_hit = 1.0 if expected and expected_hits else 0.0`** —— `expected_hits` 是「任一 key 命中」的非空列表判定，逐字符合方案描述 | **仍存在** |
| D2 附带 | `validation.enabled` 默认 `False` → negative-control 永不可能通过 | 见 `case_evaluation_expectations.py:29-46` | `orchestrator_config.py:705` `ValidationConfig.enabled: bool = False`（**仍是 False**）；`evaluate_task_success`（`:29-46`）逻辑未变 | **仍存在** |
| D4-a | `extract_terms(query, memory_stage)` 不看检索结果 | 缺口 | `terms.py:140-145` 签名仍为 `(*, query, memory_stage, query_expansion_enabled=None)`，**无 `prior_candidates`，无任何候选入参** | **仍存在** |
| D4-b | `need_more_read` 是死枚举，全代码无 emit | 死枚举 | `pipeline/stages/context_refine.py:83` 与 `:85` **直接 `return "need_more_read"`**；且该 emit 来自 **`8cfb1b7` 2026-04-15**，**早于方案基线 `f223d2a` 近 8 个月** | **已变化——且方案在自身基线上即判断错误** |
| D4-c | `agent_loop` `enabled=False` / `max_iterations=1` | 默认关 | `orchestrator_config.py:728-730` `AgentLoopConfig.enabled: bool = False`、`max_iterations: int = 1` | **仍存在** |
| D4-d | `refine_pass` 只换 ranker，词项不变 | 形式对、实质空 | `candidate_postprocess.py:265` `retry_candidates = rank_candidates(min_score=0, candidate_ranker=retry_ranker)` —— **只有 `candidate_ranker` 一个变因，无词项入参** | **仍存在** |

**A 类小结**：5 项「未修」中 **T1/T2/T3 已修**（3/5 过期），D2 的两条与 D4 的 a/c/d 三条仍成立，D4-b 方案从根上就判错。

> **为什么 3 项会「当天修完」——lead 复核后修正了原判断**
>
> 原报告推断「方案写完后立即开工修了 P0，只是文件头没更新」。**这个推断是错的，lead 已复核推翻。**
>
> 实测提交拓扑：
>
> ```text
> af8adca  2026-12-10 17:54:00  change(cli): default memory channels to none
> 6b02d43  2026-12-10 17:53:52  feat(plugins): isolate hook failures instead of aborting the run
> baffdf4  2026-12-10 17:54:07  fix(windows): make cache digests and path assertions separator-agnostic
> f223d2a  2026-12-10 17:54:14  test(memory): stop fixed-date fixtures from expiring against wall clock  ← 方案自称基线
> ```
>
> - 三个修复提交**都是 `f223d2a` 的祖先**（`git merge-base --is-ancestor af8adca f223d2a` → true）
> - 它们**不在** `f223d2a..HEAD` 区间内（该区间 92 个提交，逐条不含这三项）
> - 直接读基线快照确认：`git show f223d2a:src/ace_lite/pipeline/hooks.py` 第 10 行已是 `DEFAULT_PLUGIN_FAILURE_THRESHOLD = 3`；`git show f223d2a:...params_option_core_groups.py` 的 `--memory-primary` 默认已是 `"none"`；`git show f223d2a:...index_stage/cache.py` 第 379 行已有 `_cache_content_digest`
>
> **结论修正：不是「写完后修好了」，而是「写的时候就已经是修好的状态」。** T1/T2/T3 三项在方案作者自己声明的基线上就不成立——方案作者写这三条时，核对的是**更早的代码**（或沿用了旧结论），而没有对应到它自己写下的 HEAD `f223d2a`。
>
> 这比原判断严重一档：不是「文档尾部没更新」，而是「缺陷盘点这一步本身就没对基线做实测」。方案第 17 行自己承诺「所有数字都是在 HEAD `f223d2a` 上实测的，不是引用历史报告」——**这一承诺对 T1/T2/T3 三项没有兑现**。
>
> 对执行者的直接影响：方案里凡是「未修 / 缺陷」的描述，**都必须重新实测后才能采信**，不能按可信度折扣阅读。本报告 A 类的其余判定（D2、D4-a/c/d）都是本次在 `7e4e10c` 上实跑确认的，可以直接采信。

---

## 2. 数字复核（B 类）

查询统一为 `where is the plugin loader`，`root=<repo>`，默认配置，实跑 `run_plan()`。

| 断言 | 方案值 | 实测值 | 偏差 |
|---|---|---|---|
| 单次 `ace_plan` payload | 77,179 tok | **58,192 tok** | **−24.6%（−18,987）** |
| payload 字节数 | 253 KB | **209.3 KB**（214,317 B，compact JSON） | −17.3% |
| `source_plan` | 34,722 tok | **29,209 tok** | −15.9% |
| ├ `steps[5]` 单条 | 37,512 字符 | 现在是 **`steps[5]` = 37,723 字符**（共 7 步，索引 5），最大步仍是它 | ≈ 持平 |
| ├ `candidate_chunks` | 11,539 tok | **9,671 tok**（22 条） | −16.2% |
| │ └ `score_breakdown` 占比 | 55.3%（6,380 tok） | **55.8%（5,400 tok）**，仍是 **25 个键** | **+0.5pp，实质未变** |
| ├ `index` | 20,905 tok | **14,645 tok** | −29.9% |
| ├ `repomap` | 9,578 tok | **6,878 tok** | −28.2% |
| └ `observability` | 4,691 tok | **3,813 tok** | −18.7% |
| `index.metadata` 键数 | 137 键 / 47 个 `router_*` | **156 键 / 20 个 `router_*`** | 键数 +19，`router_*` **−27** |
| **22 个 MCP tool schema（compact）** | 5,353 tok | **5,701 tok**（`server.list_tools()`，22 个 tool 全在） | **+6.5%** |
| 22 个 MCP tool schema（pretty） | 10,842 tok | **10,768 tok** | −0.7% |
| 单 tool 最贵 Top1 | `ace_issue_report_record` 494（20 参数） | **`ace_issue_report_record` 534（20 参数）** | +8.1%，**排名不变** |
| **10 个 skill frontmatter 全字段** | 2,706 tok | **2,663 tok**（但文件数是 **11 个**） | −1.6%；**分母已变** |
| 10 个 skill 仅 name+desc | **402 tok** | **425 tok**（11 个文件） | +5.7%；方案保守值仍成立 |
| 10 个 skill body | 11,433 tok | **11,469 tok**（11 个文件） | ≈ 持平 |

**B 类小结**：
- 「payload 77K tok」这条**已明显过期**，实测 58K。方案 §2.5 把「`source_plan` payload 77K tok」列为未修项，实际已降 24.6%——**降幅主要来自 `index`（−29.9%）与 `repomap`（−28.2%），不是 `score_breakdown`**。
- **`score_breakdown` 占比 55.3% → 55.8% 几乎没动**，仍是 `candidate_chunks` 的最贵部分。方案对「这里最肥」的判断**依然成立**，而且它现在占整个 payload 的 9.3%。
- **MCP schema 与 skill 数字都还在量级上**，但方向相反：MCP 涨了 6.5%（`ace_issue_report_record` 从 494 涨到 534），skill 分母从 10 变 11。T6 的「5,353 → ≤1,800」验收阈值应改为 **从 5,701 起算**。
- `index.metadata` 的 `router_*` 键从 47 掉到 20，方案「47 个 router_*」这条已过期。

> 未实测项：`ace-lite index` 冷/热耗时（19.8s / 430ms）、`benchmark run` 511s、`pytest` 全量 216s、仓库规模（434 files / 134,498 LOC）、配置字段 297 个、测试数 2,814。**原因：本次任务明确不跑全量 pytest 与 benchmark，且这些数字对四项决策无影响。**

---

## 3. 代码引用有效性（C 类）

| 引用 | 是否仍存在 | 结构是否仍如所述 |
|---|---|---|
| `benchmark/case_evaluation_matching.py:8-35` | ✅ 存在（107 行） | ✅ **是**。`:8` `tokenize`、`:16` `collect_candidate_match_details`、`:35` `recall_hit = 1.0 if expected and expected_hits else 0.0` 逐字在范围内 |
| `benchmark/case_evaluation_expectations.py:29-46` | ✅ 存在（144 行） | ✅ **是**。`evaluate_task_success` 正好占 `:29-46`，`min_validation_tests` 比较在 `:40` |
| `pipeline/hooks.py:32`（`result = hook(event)`） | ⚠️ 文件存在（265 行） | ❌ **否**。`:32` 现在是 `self._failure_threshold = max(1, int(failure_threshold))`；裸调用已被 `_invoke_safely` 取代。**该行号引用已失效** |
| `orchestrator_runtime_support_types.py:167-193` | ✅ 存在（228 行） | ✅ **是**。`:167` `PRE_SOURCE_PLAN_LIFECYCLE`、`:179` `SOURCE_PLAN_LIFECYCLE`、`:184` `POST_SOURCE_PLAN_LIFECYCLE`、`:189-193` `ORCHESTRATOR_LIFECYCLE = (...)` 硬编码元组，与描述一致 |
| `orchestrator_runtime_support_shared.py:21` | ✅ 存在（88 行） | ⚠️ **未逐行核对**（不在必查清单，仅确认文件存在） |
| `cli_app/params_option_core_groups.py` | ✅ 存在（337 行） | ✅ 存在，但**默认值已改为 `none`**（`:20` / `:32`），与方案描述相反 |
| `mcp_server/server_tool_registration.py` | ✅ 存在（709 行） | ✅ `MCP_TOOL_DESCRIPTIONS` 在 `:11-34`，**仍是 22 个 tool** |
| `index_stage/terms.py` | ✅ 存在（873 行） | ✅ `extract_terms` 在 `:140`，签名仍无候选入参 |
| `tests/unit/test_pipeline_hooks.py` | ✅ 存在 | ⚠️ 只有 **3 个测试**（方案 T2 验收要求「全绿」这条仍满足，但覆盖度主要靠新增的 `test_pipeline_hooks_isolation.py` 的 7 个） |
| `tests/unit/test_orchestrator_contracts.py` | ✅ 存在 | ⚠️ **0 个 `def test_` 顶层函数**（可能用参数化/类组织），方案把它列入验收命令需复核 |

**「理论上不碰 benchmark/hooks/CLI params」的验证结果：不成立。** 近期改动**确实**碰了这三处——`hooks.py`、`params_option_core_groups.py`、`cache.py` 全部在 `f223d2a` 之后被改过（三个 commit 日期均为 2026-12-10）。只有 `benchmark/case_evaluation_*.py` 与 `orchestrator_runtime_support_types.py` 未被触碰。

---

## 4. 与既有归档结论的冲突（D 类）

### 4.1 T10（DPP 替换启发式多样性）——**收益被明显高估**

方案 §D4 把「用 DPP 替换 `diversity_penalty`」列为「该移植的 4 件」之一，理由是「纯本地，零模型调用」，T10 验收写「现有 benchmark 不掉」。**这与 `DOC_RETRIEVAL_CHUNK_GATE_2026-12-12.md` 直接冲突**：

- 该文档 §3 做了四臂判别实验（A 基线 / B 只放宽 cap / C **关多样性** / D 放宽池）。**C 臂关掉多样性后，七道符号题只救回 1 题（`writer-backpressure` #20），其余六题不动**。
- §2 更关键：**七题的目标 chunk 在基线、top8、top400 三种文件池下全部缺席**（`symbol_chunk_rank=0`）。
- §3.2 结论原文：「token 预算 1200 是硬闸门……**真正的排序闸门是全局分数**」；§5：「处置：归档，不再以『放宽每文件上限』或『调预算』立项」。

**结论：多样性权重不是这一层的主导变量。** DPP 是「把启发式换成最优的多样性选择器」，但既然多样性开关本身的边际效应接近零（7 题只动 1 题），**换一个更好的多样性实现，期望收益上限就是那 1 题，且大概率被 token 预算重新截断**。方案 T10 写「风险：低」是对的，但**没有写「收益：低」**，容易被读成一条便宜的增益。

### 4.2 T8（词项回灌）——**方向对，但收益预期需下调，且验收标准用错了尺子**

- **方向成立**：`extract_terms` 确实不看检索结果（A 类 D4-a 已实测确认），这是真缺口。
- **但方案 T8 的验收写「现有 benchmark 17 case 上 `recall` 不掉、`precision` 有提升」**——这条**与 D2 自相矛盾**：方案自己在 D2 里论证了 `recall_at_k` 已饱和到 17/17、`expected_keys` 是会被词法匹配奖励的人工关键词。**用一个方案自己刚判定为「坏的尺子」去验收一条检索改动，测不出任何东西。** 方案 §4 其实写了「T8/T9 的收益只能用 T4 的真值来量」，但 T8 卡片的验收栏没跟上，仍是旧尺子。
- **收益上限也被 `KNOWN_CEILINGS` 压低**：`DOC_RETRIEVAL_KNOWN_CEILINGS_2026-12-11.md` §2 记录 `symbol_cases_with_zero_token_overlap = 5/6`——**6 道符号题里 5 道的符号名与查询词零词元交集**。词项回灌从「候选的 symbols/module/imports」抽新词，前提是候选**已经被正确检索到**；而这 5 题的目标符号连初始词元交集都没有，回灌拿不到种子。`DOC_RETRIEVAL_CHUNK_GATE` §5 把这两题（`consume` ×2）定性为「语义鸿沟，与 `KNOWN_CEILINGS` 既有判定同源」。
- `DOC_RETRIEVAL_DOC_SELF_QUOTA_2026-12-12.md` 进一步佐证「加通道/加配额的边际是负的」：doc-self 配额 4→7 救 1 题、**丢 2 题文件命中**，已回滚。词项回灌是在**同一窗口预算**里加证据，同型风险存在，方案只写了「风险：中……precision 被稀释」，没有引用这次已实测的回滚。

**明确需要下调预期**：T8 在纯词法层能捞回的是「候选已在池内、只是排名靠后」那一类；对 `symbol_cases_with_zero_token_overlap` 的 5 题**无效**。方案 §D4 说的「不需要正文——符号名和 import 已在索引里」在**索引层**是对的，但它默认了「候选能被找到」，这个前提对多数符号题不成立。

### 4.3 T9（AE@k）——**与既有结论不冲突，且是唯一无争议的一条**

`DOC_RETRIEVAL_*` 系列全部依赖「若干题的具体命中/丢失」做判据，而 `recall_at_k` 饱和意味着**这套判据无法进入正式 benchmark 门禁**。T9 属纯加法、补测量能力，与 `DOC_RETRIEVAL_CODE_TOKENS_AUDIT_2026-12-12.md` 的方法论（先造可报红的探针再改代码）一致。**无冲突。**

### 4.4 `code_tokens` 与 `stem()` 不是同类缺陷 —— **方案未涉及，无冲突**

`DOC_RETRIEVAL_CODE_TOKENS_AUDIT_2026-12-12.md` §0 明确 `code_tokens` 0 条违例、只切分不改写，与 `stem()` 的截断缺陷不同类。方案全文未提 `code_tokens`/`stem`，**不构成冲突**。但方案 §D4 说「用 SQLite FTS5 替换 tree-sitter」属于「不该移植」，与我们 `2c0a80f`（为 CJK 加 FTS5 bigram）的实践**方向不矛盾**（我们加的是 FTS5 做补充通道，不是替换 tree-sitter）。

### 4.5 另外两处与近期工作的时序冲突

- 方案 §2.2 说 `ace-lite plan` 默认 25s 超时、「内核真实速度 538ms」。实测 **532.2ms**，与「memory 关」的数值一致，**说明默认已经等价于 memory 关**。方案这条已被 T1 的修复消解。
- 方案 T4（`context-diff` 用 PR changed-files 作真值）依赖「10 个真实 PR」。我们的归档工作全部基于 `tests/` 下的固定集与 `artifacts/doc_retrieval_replay/` 探针，**没有 PR 语料**。T4 的验收（「在 10 个真实 PR 上产出三联数」）**在本仓库当前无法验证**——`DOC_RETRIEVAL_KNOWN_CEILINGS` §1 的基线是 `file 16/20 · section 4/10 · symbol 2/9 · answer 3/10 · mrr@8 0.400476`，这是固定集口径，与 T4 的 PR 口径**不可换算**。

---

## 5. 建议的处置

### 5.1 可以直接执行的（方案本身仍准确）

| 任务 | 状态 | 说明 |
|---|---|---|
| **T9 — 加 `AE@k`** | ✅ 直接执行 | `recall_at_k` 饱和已实测复现（`case_evaluation_matching.py:35` 逐字未变）。纯加法，是后续所有检索实验的**前置**——没有它，T8/T10 的效果无法进门禁 |
| **T4 — `context-diff`** | ✅ 执行，但**降级** | 设计仍有价值（PR 真值优于人工 `expected_keys`）。但「10 个真实 PR」的验收需改为「先在本仓库自建 N 个合成 diff 打通链路，再接真实 PR」；且必须接受它与 `docs/maintainers/` 固定集基线**不可换算** |
| **T7 — CLI `--json`** | ✅ 直接执行 | 纯加法，与所有归档结论无交互 |
| **T5 / T6 — frontmatter / 撤 MCP tool** | ✅ 执行，**改基线数字** | T6 的验收阈值从「5,353 → ≤1,800」改为「**5,701 → ≤1,900**（同比例）」；T5 的「10 个 skill」改为「**11 个**」，「≤450 tok」实测现状 425，**目标已达成**（实测 name+desc = 425 tok < 450），T5 可直接关掉 |
| **T2 的残留收尾** | ⚠️ 部分执行 | `PluginsConfig.enabled` 默认 `True` + 示例插件 `trusted: true` 仍在。**但隔离已生效，风险等级从「中」降为「低」**——只需决定是否把默认改为 `False`，不再是 P0 |

### 5.2 需要改写验收标准的

| 任务 | 问题 | 改写建议 |
|---|---|---|
| **T8 — 词项回灌** | 验收用「recall 不掉、precision 提升」，**用的是 D2 自己判定为坏的尺子** | 改为：①`ae_at_k` 提升（依赖 T9 先落地）；②**明确排除** `symbol_cases_with_zero_token_overlap` 的 5 题，只承诺「候选已在池内、名次靠后」这一类；③加一条回滚判据（仿 `DOC_RETRIEVAL_DOC_SELF_QUOTA`：**任一已命中项丢失即回滚**，因为窗口预算固定） |
| **T10 — DPP** | 未写收益上限；且未引用 C 臂「多样性关=7 题只动 1 题」 | 改为：**前置条件是 T8 先扩大证据池**——多样性选择器只在「候选多于窗口容量」时才有发挥空间，而当前 `DOC_RETRIEVAL_CHUNK_GATE` 测出窗口是被**全局分数**填满而非被多样性挤占。验收加「若 C 臂（多样性关）与 DPP 臂差异 < 1 题，则回滚」 |
| **T2 — HookBus** | 整张卡已过期 | **删除实现要点全部四条**（已全部实现），只保留「`PluginsConfig.enabled` 默认值是否改 `False`」这一个开放决策 |

### 5.3 应当删除 / 归档的

| 任务 | 理由 |
|---|---|
| **T1 — 默认 memory 改 `none/none`** | **已实现**（`af8adca`），`--memory-primary`/`--memory-secondary` 默认均为 `none`，`plan` 实测 532ms。删除。附带一句：方案 §T1 的「`docs/guides/GETTING_STARTED.md:35` 可去掉 `--memory-primary none`」也一并过期 |
| **T3 — 修 CRLF 缓存失效** | **已实现**（`baffdf4`），写入改 `write_bytes`、digest 双向换行不敏感。删除 |
| **D4-b「`need_more_read` 死枚举」** | **方案在自身基线即错**（emit 自 `8cfb1b7` 2026-04-15 存在）。从 §D4 的「缺口表」删除该行，并修正「ACE 早就把架子搭好但没一条形成回路」的表述——`context_refine` 确实在 emit，缺的只是**下游消费者** |
| **§2.5「`source_plan` payload 77K tok」作为未修项** | 实测 **58,192 tok**，已降 24.6%。改为「58K，其中 `score_breakdown` 占 55.8%（9.3% of total）仍是首要去肥对象」 |

### 5.4 一句话给执行者的顺序建议

```
T9 (AE@k，修尺子)  ──→  T5 (实测已达标，直接关)  ──→  T6 (基线改 5,701)
        │
        └──→ T8 (只测"池内靠后"一类) ──→ 才有意义地评估 T10
T7 / T4 独立并行
T1 / T3 删除；T2 只留默认值决策
```

---

## 附：复跑命令

> **探针位置**：脚本在仓库**外**的 `D:\Dev\ace-lite\artifacts\next_steps_audit\`（与 `NEXT-STEPS.md` 同级目录），不在本 repo 内，因此不随仓库提交。若该目录被清理，需按本报告 §2 的表格重写探针——口径已在表内写明（`run_plan()` + `estimate_tokens`，后端 `tiktoken`）。

```powershell
cd D:\Dev\ace-lite\repo
$env:PYTHONPATH="src"

# B 类 payload 数字
.\.venv\Scripts\python.exe -X utf8 ..\artifacts\next_steps_audit\probe_b_numbers.py

# B 类暴露面（MCP schema + skill frontmatter）
.\.venv\Scripts\python.exe -X utf8 ..\artifacts\next_steps_audit\probe_b_surface.py

# A 类针对性测试
.\.venv\Scripts\python.exe -m pytest -q tests/unit/test_pipeline_hooks.py tests/unit/test_pipeline_hooks_isolation.py tests/unit/test_index_stage_cache.py

# 三个修复提交的祖先关系（lead 复核用）
foreach($c in @("af8adca","6b02d43","baffdf4")){ git merge-base --is-ancestor $c f223d2a; "$c 早于方案基线? $($LASTEXITCODE -eq 0)" }
```

**未验证项（明确声明）**：
1. `T4` 真实 PR 三联数 —— 本仓库无 PR 语料，且与 `docs/maintainers/` 固定集基线不可换算。**未验证，原因：需外部 PR 来源。**
2. `pytest` 全量 / `benchmark run` / `index` 冷热耗时 —— 任务硬约束禁止跑全量。**未实测，原因：明确排除。**
3. `PluginsConfig.enabled=True` 下的端到端 exit code —— 隔离已在单测层（7 个用例）验证，未做 CLI 级端到端复跑。**未验证，原因：需构造抛异常插件 + 全量 plan，超出本次步数预算。**
