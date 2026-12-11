# ACE-Lite 文档检索开发任务列表

2026-12-11 · 起点 `4e4cc92` · 依据 [第三轮评审](DOC_RETRIEVAL_ROUND3_REVIEW_2026-12-11.md)。本文是下一轮唯一施工清单，评审文档只作问题分层，不再另行派工。

**先纠正评测，再修路由，最后判符号层。** λ=2.2 已由第二轮配对回放证明在已验策略下零回归，本轮不调 λ、不扩仓、不动缓存内容。任务按 P0 → P1 → P2 串行收口；每张卡必须有红绿证据和独立回滚，达不到验收门时停在该卡，不把问题带进下一卡。

## 任务总览

| ID | 任务 | 层 | 负责人类型 | 前置 | 预计工时 | 验收门（一行） | 独立回滚 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| T-01 | 校正两道符号金标并输出适用列分母 | 评测口径 | 评测维护者 | 无 | 0.5 天 | 20 题四列复跑、两符号在快照中存在 | 只回滚题集与汇总 |
| T-02 | 扩展 auto 文档路由至规范性问法 | L1 路由 | 检索维护者 | T-01 | 0.5–1 天 | `doc-lib-rs-rules` 默认命中且代码题仍走代码通道 | 只回滚谓词 |
| T-03 | 文档通道召回探针与候选改进实验 | L2 召回 | 检索维护者 | T-02 | 1–2 天 | 冻结题中开启通道后目标文档进入前八的题数增加且无已命中丢失 | 实验不合入则零回滚 |
| T-04 | `doc-stage-gate` 章节送达探针 | L3 章节排序 | 检索维护者 | T-02 | 0.5–1 天 | 文件在窗内时，目标章节进入最终 chunk 的条件可复现 | 只回滚章节路径改动 |
| T-05 | 代码符号进入 topK 的根因修复 | 符号层 | 检索维护者 | T-01 | 1–2 天 | 两道固定金标在 builder 夹具中命中且 `TailPolicy` 不回归 | 只回滚 builder 改动 |
| T-06 | 冻结题集全量配对验收与发布记录 | 验收 | 评测维护者 | T-02～T-05 中拟合入项 | 0.5 天 | refs/snippet 双模式四组零回归、全量测试通过 | 不合入则整批不发布 |

非目标：不修改 `doc_intent` 的 `chunk_section_evidence_weight=2.2`（[policy.py](../../src/ace_lite/index_stage/policy.py#L301)），不扩大 `docs_expand_limit`，不按真实问题定制词表硬编码答案，不重跑指纹归因（全量已 `2913 passed / 5 skipped / 0 failed`）。

## T-01 · 校正两道符号金标并钉住分母

**范围**：[冻结题集](../../artifacts/doc_retrieval_replay/cases_frozen.py#L37) 与 [gate 汇总](../../artifacts/doc_retrieval_replay/gate.py#L311)。只改真值和汇总计数，不改 `run_plan`、策略或排序。

1. `writer-backpressure`：把 `send_parse_error` 改为入队路径的真实符号。固定快照中候选为 `enqueue_response` / `enqueue_response_with_deadline`（`writer.rs:248,260`），选公开且与「队列满不阻塞回复」直接对应的入队符号；保留一条注释说明问题问的是回应队列而非解析错误发送。
2. `cli-entry-assembly`：把要求 `crates/cli/src/entry.rs::main` 改为 `main_with`；注释写清进程入口 `main` 位于 `main.rs:21`，`entry.rs` 公开的是 `main_with`，避免下轮再把模块名当函数名。
3. 在 `summarise()` 中增加每个适用列的分母：至少输出 `symbol_n`、`section_n`、`answer_n`（声明了对应真值的题数），并保留问题总数。未声明符号的题不得再以 `True` 计入分子；若内部表示需要区分，给结果增加 `requires_symbol`，不要用 `symbol_hit=True` 冒充。
4. 修正后在独立语料副本重新生成 20 题逐题表。用 `git grep` 在固定快照验证：两个新符号均存在、原两道符号命中题的符号未被误删。

**验收命令**

```powershell
.\.venv\Scripts\python -m pytest -q artifacts/doc_retrieval_replay/test_gate.py
git -C D:\Dev\dsh-rust grep -n "enqueue_response" 5583019 -- crates/app-server/src/writer.rs
git -C D:\Dev\dsh-rust grep -n "pub fn main_with" 5583019 -- crates/cli/src/entry.rs
```

通过条件：测试全绿；报告写明每组「分子/适用分母」；四列仍独立，纯代码题不会因未声明章节失败。回滚只撤销题集与 gate 汇总补丁，不影响已合入检索行为。

## T-02 · 扩展 auto 文档路由至规范性问法（L1）

**范围**：[策略解析](../../src/ace_lite/index_stage/policy.py#L216) 的 auto 分支与 [QueryFlags](../../src/ace_lite/plan_quick_strategies_shared.py#L256)。只改谓词，不改各策略的权重表。

现状：`doc_intent` 只在 `strong_doc_markers`（含 `how / why / architecture / design / docs` 等）、`doc_sync` 或需求号命中，且非代码意图、非定义查找、非 bugfix 时选中。`what are the rules for lib.rs in a crate` 不命中，结果落入关闭文档通道的 `general`。

施工要求：

1. 在 `strong_doc_markers` 的判断之外，增加一类**规范性问法谓词**。只允许可泛化的问法类别：规则/清单/允许/阶段/依赖、约束用语（规范、规则、清单、阶段门、允许的、禁止的、MUST/SHOULD/MAY），以及英文的 `what are the rules / which directory is allowed / which crates exist / what crates` 一类。不要把某一道题的整句话或真实章节标题写进生产谓词。
2. 谓词优先级必须在 `code_intent` 和 definition-lookup 之后：含 `where/defined/implemented + function/class/module/...` 的代码定位题仍走 `general`；含代码文件路径或明确符号定位的题仍走代码通道；bugfix 标记仍优先 `bugfix_test`。
3. 已有测试 [test_index_policy.py](../../tests/unit/test_index_policy.py#L12) 必须继续通过。新增参数化用例：规范性问法 → `doc_intent` 且 `docs_enabled=True`；上述三类保护问法 → 原策略不变。

**验收**

```powershell
.\.venv\Scripts\python -m pytest -q tests/unit/test_index_policy.py
.\.venv\Scripts\python -m pytest -q tests/unit/test_plan_quick.py tests/integration/test_orchestrator_chunk_policy.py
```

公开入口复跑（独立副本、默认 auto、refs）：`doc-lib-rs-rules` 文件进前八且章节 §4.1 命中；`subagent-delegation-digest` 的问法仍保持当前代码路由结果。达不到时停在 T-02，不进入 T-03/T-04。回滚仅撤销谓词新增分支。

## T-03 · 文档通道召回实验（L2）

**范围**：[docs 通道](../../src/ace_lite/index_stage/docs_channel.py#L161) 的章节排序与证据截断。目标题：`doc-crate-inventory`、`doc-dependency-direction`，两个 mixed 题在文档腿上同样失败。先做探针定位，再决定是否改代码；本卡不预设算法结论。

1. 用同一快照、强制 `doc_intent`，逐题记录：章节池大小、目标章节在原始打分中的名次、是否进入当前 8 条证据、文件是否在 `doc_path_scores`、priors 后名次。区分三种失败：目标章节未进打分结果、进了结果但被 8 条截断、进了证据但文件层未被 priors 提升。
2. 对中文问句与英文/中文混合标题，只允许做可泛化的词表或同义词归一（例如依赖方向、允许的边、清单、完整清单），并把扩展词写入可审计配置或常量；不得把某题的完整问句做成正则特例。
3. 候选方案按收益排序：标题/标题路径加权是否不足、表格型章节的正文抽取是否丢失、证据条数 8 是否在本题上成为截断点。每项只改一个变量，与 T-02 后的基线配对。
4. 实验结论写入回放 JSON。若三题仍无一题改善，关闭本卡并记录「当前召回机制上限」，不要为凑数扩大证据条数或文档额度。

**验收**：至少一题在冻结集上由「文件缺席」变成「文件进前八」，且其余已命中题（文件/章节/符号/正文）无丢失；冷热排序一致，token 预算不超。未达到门槛则不合入，不回滚已合入的 T-02。

## T-04 · `doc-stage-gate` 章节送达探针（L3）

**范围**：文件已在窗内但章节未送达。先定位，不直接改排序。

1. 固定 `doc-stage-gate`：记录文档通道证据中是否有 §7、builder 原始 chunk 中 §7 的分数与名次、预选截点、最终选择中被哪一条同文件或他文件 chunk 替换。
2. 若 §7 已在证据中但未进最终结果，实验顺序为：先核对章节证据加分是否命中该区间，再核对同文件 §1.1 等高分章节是否占满每文件上限，最后才讨论是否需要章节级而非文件级加分。
3. 不得通过抬高整份文档的文件分来修本卡；同文件错误章节不得因此进入最终结果。

**验收**：能用一张逐阶段表指出 §7 第一次消失的位置。修复后 §7 进入最终 chunk，`core-crate-naming` 的 §1.1 仍命中，§2.2 不得被误报为正文答案。达不到门槛时只保留探针结论，不合入排序改动。

## T-05 · 代码符号进入 topK 的根因修复

**范围**：[chunk builder](../../src/ace_lite/chunking/builder.py#L791) 的代码符号打分、图调整、预选与最终选择。只处理代码腿，不与章节加分耦合。

1. 先用 `build_candidate_chunks` 的直接夹具复现：单文件多符号，正确符号在候选池中但未进 topK。记录原始分、图调整后名次、预选截点和最终被替换项。
2. 保护集：`subagent-delegation-digest` 的 `delegation_digest_input`、`mcp-child-reaping` 的 `reap_child`、`jsonl-tail-policy` 的 `TailPolicy`。当前公开入口中前两道已命中、第三道为文件命中但符号未进结果；夹具的通过条件是三者均可送达，且不靠放宽全体 `top_k_chunks`。
3. 若根因在签名/名称匹配，给符号精确名匹配独立的诊断字段；若根因在预选或多样性惩罚，只调整实际淘汰它的规则。禁止用文档通道证据给代码符号加分来绕过本卡。

**验收**

```powershell
.\.venv\Scripts\python -m pytest -q tests/unit/test_chunking_section_evidence.py tests/unit/test_index_chunk_selection.py tests/unit/test_index_chunk_runtime.py
```

通过条件：夹具三符号全绿、公开入口原两道命中题不回归、token 预算与每文件上限不变。回滚只撤销 builder 的本卡改动，缓存键若有新增字段须同步回滚并验证冷跑 miss。

## T-06 · 全量配对验收与发布记录

**范围**：只在拟合入项明确后执行。评测脚本为 [paired_replay.py](../../artifacts/doc_retrieval_replay/paired_replay.py) 与 [gate.py](../../artifacts/doc_retrieval_replay/gate.py)。

1. 同一快照、同一引擎、每臂独立副本和缓存，比较基线与候选：refs 与 snippet 双模式，四组逐题列出 `file / section / symbol / answer_visible` 的分子与适用分母，并列出每个回退题的 case_id 和被替换项。
2. 确认 T-02 的路由变化在公开入口生效，T-03/T-04/T-05 只计已批准合入的实验。任何一组出现已命中项丢失，整组视为回归，不以总命中增加抵消。
3. 独立复跑定向测试与全量测试；单列耗时、token 用量和冷/热一致性。全量结果与文档数字不一致时，以当次实跑为准并同步更新实现记录。

**发布门**：无回归后才更新发布记录；仍不扩仓。回滚按卡独立执行：T-02、T-03、T-04、T-05 各自还原，T-01 只影响评测报告。

## 排期与派工

| 顺序 | 负责人 | 交付物 | 阻塞关系 |
| --- | --- | --- | --- |
| 第 1 步 | 评测维护者 | T-01 补丁、20 题逐题表 | 无 |
| 第 2 步 | 检索维护者 | T-02 路由补丁与参数化测试 | 等 T-01 分母口径 |
| 第 3 步（并行探针） | 检索维护者 | T-03/T-04 阶段表 | 等 T-02 的通道开闭位置 |
| 第 4 步 | 检索维护者 | T-05 builder 修复 | 可与第 3 步并行，但文件冲突时串行 |
| 第 5 步 | 评测维护者 | T-06 配对报告与发布记录 | 等拟合入项冻结 |

派工前由集成负责人确认一个约束：同一文件单轮最多改 3 次。若某文件需要更多同类修改，用一次性整文件重写或在任务卡内写明分段提交，避免执行方在小补丁里耗尽编辑次数。
