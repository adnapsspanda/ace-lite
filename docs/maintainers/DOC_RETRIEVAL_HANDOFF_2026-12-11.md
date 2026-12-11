# ACE-Lite 文档检索评审与实施计划

2026-12-11 · 接手人：检索维护者、配置维护者和评测维护者。评审对象为 ACE-Lite 提交 `d2744dd`，父提交为 `c552255`。本文中的 T0–T4 是待实施任务，P1、P2 沿用原实验名称。

**决定：保留文件层修复，把下一次合并的验收单位改为「能回答原问题的章节」。** 默认策略下，目标文件已从前八之外升至第 3。当前提交的隔离复跑已找到本题的第一个淘汰点：答案章节 §1.1 在 2383 个 chunk 中排第 743，预选只留前 192。下一步先固化这个回放，再并行修复 RRF 配置传递、验证预选前的章节证据加分。维持当前文件窗口、文档额度与 token 预算。扩大额度会改变代码候选，现有数据没有给出扩大它的收益。

## 1. 哪些结论可以签收

| 事项 | 核对结果 | 对接手人的意义 |
| --- | --- | --- |
| 文件层根因 | 在旧轨迹里，目标自身归一分为 0.445778，入池第 292/311，4.15 分，priors 后第 152，仍为 4.15。P2 同位置入池，出 priors 与最终均第 3，18.3518 分。 | 旧逻辑漏用池内文档自身证据的诊断成立。名次变化包含其他行的排序变化，分数及来源才是诊断依据。 |
| 文档和代码的交换 | 旧版与 P2 的前八均为 3 篇文档、5 个代码文件。逐路径对比，目标取代了 triage-labels 文档，五个代码文件全部保留。中间版 P1 为 2 篇文档、6 个代码文件。 | “没有挤掉代码”适用于这道题的默认 P2。文件数相等只描述窗口构成，不能衡量检索质量。 |
| 新公式的适用范围 | 同一候选池基准下，目标分 `T = max(原池最高分, 1) + docs_weight × self_score`。入围自身额度的池外行得 T，池内行取 `max(当前分, T)`。外层仍检查 `docs_expand_candidates` 和 `docs_expand_limit > 0`。 | 签收的是相同目标下界。保留已有高分；单独的自身额度仍受总开关和外层条件约束。应覆盖高分池内行、零额度和同分路径。见 [priors 实现](../../src/ace_lite/index_stage/priors.py#L256)。 |
| RRF 与缓存 | docs 通道将自身证据乘 2、路径提及乘 1，合并排序后去重并截断。弱自身证据仍可能低于强路径提及。四份历史轨迹均为候选缓存冷读，均写着 `index-candidates-v1`，融合均为关闭。 | 函数级测试支撑 docs 通道取数。标为 RRF 的运行实际返回 `enabled=false, applied=false`，前八有 6 篇文档、2 个代码文件，提升/追加数也与 P2 不同。日志缺少有效自身额度，无法把这次差异归因给 RRF。缓存内容 v2 和策略 v2 要分开记录。见 [融合实现](../../src/ace_lite/index_stage/candidate_fusion.py#L294)。 |
| 章节漏选 | 原报告记载单独传文档时最高 6.42313、单独传代码时最高 13.978125，混合小实验返回 3 个代码块。历史 P2 完整调用返回 **10** 个 chunk，三个被追踪文档均未命中。探针只导出这三个布尔值，没有逐条导出全部 chunk。 | 混合小实验与完整调用的分母不同。父文件分已进入 `file_prior`；正文没有作为单独特征传入这个打分函数。后续还有图加分、预选、预算、单文件限制和多样性选择。应定位目标章节在哪一步消失。见 [打分](../../src/ace_lite/chunking/scoring.py#L51) 和 [选择器](../../src/ace_lite/chunking/builder.py#L979)。 |
| 测试与指标 | 本次在 `d2744dd` 新进程复跑四个相关测试模块，28 项通过。原报告记载全量 2878 通过、5 跳过、1 失败。归档 quick gate 原问句为 0.900 / 0.622，10 题，只检查文件。脚本把未命中记为第 99，历史 MRR 含 `1/99`。 | quick 数据用于守护原入口。full plan 的标准 MRR@K 应将未命中记 0，并单列新指标。撤改后单跑三次通过与负载假说相容，仍缺两个提交在相同负载下的对照。见 [指纹集成测试](../../tests/integration/test_runtime_fingerprint_large_repo.py#L87)。 |

## 2. 可复现的基线

**原问句** `why can the core crate not be named core and what package name is used instead`。金标准是 DSH 仓库中 [目录约定 §1.1](../../../../dsh-rust/docs/directory-conventions.md#L26)，标题在第 26 行，第 28 行解释本地 crate 遮蔽 sysroot 的 `core`，第 44 行给出包名 `dsh-core`。同文件 §2 的 crate 清单也含包名，只命中清单会漏掉因果解释。

从 ACE-Lite 仓库根目录复跑本次定向测试。接手人可在不同机器上替换解释器路径。

```powershell
git show -s --format='%h %s' d2744dd
.\.venv\Scripts\python.exe -m pytest -q tests/unit/test_index_priors.py tests/unit/test_index_candidate_fusion.py tests/unit/test_markdown_chunking.py tests/unit/test_index_chunk_selection.py
```

历史数据位于同级 DSH 仓库。跨仓库链接按本机两个仓库的相对位置给出；转交单个文档时可按链接中的仓库内路径定位。先读 [原报告](../../../../dsh-rust/.scratch/ace-lite/DOC-SELF-SCORE-FIX.md)、[旧轨迹](../../../../dsh-rust/.scratch/ace-lite/eval/doc_trace_v1.json)、[P1](../../../../dsh-rust/.scratch/ace-lite/eval/doc_trace_p1.json)、[P2](../../../../dsh-rust/.scratch/ace-lite/eval/doc_trace_p2.json) 和 [尝试开启 RRF 的轨迹](../../../../dsh-rust/.scratch/ace-lite/eval/doc_trace_p2_rrf.json)。原始 [探针](../../../../dsh-rust/.scratch/ace-lite/eval/probe_doc_trace.py#L53) 写死语料目录并清除其中的候选缓存。复跑应在独立语料副本上进行，输出到新目录。探针的 `rrf_forced` 表示请求值，`injected_paths` 同时包含追加、提升和工作树种子。

### 本次独立复跑结果

使用 `d2744dd` 的仓库虚拟环境，在三个空目录分别解包同一 DSH 提交 `5583019fc913689cfbbca9717e358d2745ca1b2c` 的 Git 归档，只包含已提交语料。各组使用独立候选缓存，三次均为 `hit=false`、内容版本 `index-candidates-v2`。三组的 docs evidence 均已命中 §1.1（26–49 行）和 §2.2（75–81 行）。

| 公开入口的调用条件 | 实际 enabled / applied | 文件名次 | 目标文档 chunk 数 / 最终 chunk 总数 |
| --- | --- | ---: | ---: |
| 默认 v1 | false / false | 3 | 0 / 10 |
| v1 + `retrieval_config={"multi_channel_rrf_enabled": True}` | false / false | 3 | 0 / 10 |
| `policy_version="v2"` | true / true | 2 | 0 / 6 |

默认运行的前八个路径及顺序与历史 P2 相同。策略 v2 的前八有 3 篇文档，代码路径中 `entry.rs`、`actor.rs` 替代了 `manager.rs`、`assembly.rs`。这是整个策略版本切换的观察值。配置修复之后，T1 才能以同一 v1 策略单独测量 RRF 的影响。

下列 PowerShell 可在 ACE-Lite 仓库根目录复跑这个对照。它将三个语料副本放入新的临时目录，输出完整文件次序和章节证据。

```powershell
$corpus = 'D:/Dev/dsh-rust'
$snapshot = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
New-Item -ItemType Directory $snapshot | Out-Null
$zip = Join-Path $snapshot 'corpus.zip'
git -C $corpus archive -o $zip 5583019fc913689cfbbca9717e358d2745ca1b2c
if ($LASTEXITCODE) { throw 'git archive failed' }
foreach ($mode in 'v1','v1-request','v2') {
    $root = Join-Path $snapshot $mode
    Expand-Archive -LiteralPath $zip -DestinationPath $root
    @'
import json, sys
from pathlib import Path
from ace_lite.cli_app.orchestrator_factory import run_plan
root, mode = sys.argv[1:]
opts = {'v1': {}, 'v1-request': {'retrieval_config': {'multi_channel_rrf_enabled': True}},
        'v2': {'policy_version': 'v2'}}[mode]
i = run_plan(root=root, repo='dsh-rust', skills_dir=str(Path(root)/'skills'), top_k_files=8,
             query='why can the core crate not be named core and what package name is used instead', **opts)['index']
p = 'docs/directory-conventions.md'
f, c = i['multi_channel_fusion'], i['candidate_cache']
print(json.dumps(dict(mode=mode, cache=[c['hit'], c['content_version']], fusion=[f['enabled'],f['applied']],
    files=[r['path'] for r in i['candidate_files']], n_chunks=len(i['candidate_chunks']),
    evidence=[r for r in i['docs']['evidence'] if r['path']==p],
    target_chunks=[r for r in i['candidate_chunks'] if r['path']==p]), ensure_ascii=True))
'@ | .\.venv\Scripts\python.exe - $root $mode
    if ($LASTEXITCODE) { throw "run_plan failed for $mode" }
}
```

## 3. 实施顺序与完成条件

### T0 · 评测维护者固定 full plan 基线，半天至一天

1. 将探针参数化为语料根、输出目录、策略版本和显式 RRF 值。固定引擎 SHA、语料 SHA、未提交语料清单或快照摘要、索引输入、原问句、文件 K、chunk K、披露模式、token 预算及有效额度。每个变体独占缓存目录。将 `promoted`、`appended`、`worktree_seed` 分开记录，保留所有最终路径、章节标题与行区间。
2. 用父提交和修复提交跑同一语料、同一默认策略。再以修复提交跑同配置的冷、热各一次。把配置请求、索引实际配置、融合 `enabled/applied/reason`、缓存内容版本和命中状态写进一行。冷跑须 `hit=false`，同条件热跑须 `hit=true` 且文件与章节有序标识一致。给新版读取旧版候选缓存的场景加失效断言。见 [现有缓存测试](../../tests/unit/test_index_candidate_generation_stage.py#L1167)。
3. 以 [10 道既有问题](../../../../dsh-rust/.scratch/ace-lite/eval/cases.yaml) 的原问法建逐题表，保留改写问题为诊断列。补充章节金标、代码符号金标、混合题的两类金标和同文件错误章节。建议先各取至少 3 道文档、纯代码、混合题作为小规模合并门；先冻结题目、标注和调参/留出分组，再做排序实验。

**交付**：可复跑命令、逐题输入及真值、按提交和变体命名的 JSON、冷/热差分表。目标文件在原历史条件下进入前八、默认 P2 五个代码路径保留，轨迹中能判明新旧缓存版本。若新语料产生不同名次，保留两份证据并解释输入差别，再建立这份语料自己的比较基线。

### T1 · 配置维护者接通 `run_plan` 的 RRF 开关，约半天至一天

沿 [run_plan 入口](../../src/ace_lite/cli_app/orchestrator_factory.py#L758)、[分组参数](../../src/ace_lite/cli_app/orchestrator_factory_run_plan_sections.py#L303)、[检索配置构造](../../src/ace_lite/cli_app/orchestrator_factory_retrieval_payloads.py)、[索引配置适配](../../src/ace_lite/index_stage/config_adapter.py#L201) 逐层检查一个显式 `True`。在首个丢键处补映射并验证能到达类型化配置。运行与缓存初始化都计算有效开关，应共享同一语义。见 [运行条件](../../src/ace_lite/index_stage/stage_runtime.py#L179) 和 [缓存初始化](../../src/ace_lite/index_stage/runtime_bootstrap.py#L384)。

**兼容决策**：沿用当前 `显式开启 OR 策略版本以 v2 开头` 的语义。v1 的缺省/false/true 分别应为关/关/开；v2 的缺省/false/true 均为开。若未来产品需要显式关闭 v2，再单列三态协议。选一个有可融合候选的夹具，从公开 `run_plan` 入口验证六种组合；开启时同时检查 `applied=true`、docs 通道有目标、目标有正融合分。固定 v1 从关切到开时首次应缓存未命中，重复开启应命中同序。只开 v1 的开关才能测到该字段的独立效果。

**交付**：独立配置补丁、入口集成测试、同一语料前八路径与融合秩对照。若启动了融合但原问句掉出前八，配置修复可以单独评审，排序推广暂缓并检查各通道的秩和截断。恢复默认路径可使用 v1 且省略该开关。

### T2 · 检索维护者固化首次淘汰点，约一天，可与 T1 并行

**本题已测得的阶段表**（同一提交归档、v1、完整 `run_plan`）。在 builder 原始候选构造结束、图调整和排序结束、最终选择开始三个位置读取同一章节，结果如下。接手工作从把这组观察变成可重复断言开始。

| 观察点 | §1.1 的状态 |
| --- | --- |
| docs evidence → builder 输入 | 两边都定位到第 26–49 行，父文件为第 3。 |
| 原始 chunk | `file_prior=6.423130`，该章节的 chunk 总分为 **9.684286**。原报告小实验中的 6.42 在这次完整调用中恰是父文件贡献。 |
| 图调整后全池排序 → 预选 | 排名 **743 / 2383**，分数仍为 9.684286。预选前 **192**，末位分数 **11.038125**，差 **1.353839**。同分还有路径及行号排序。 |
| 预算选择 → 输出 | 进入选择循环前目标已消失，配置 `top_k_chunks=24`、token 预算 1200，最终返回 10 条。提高每文件上限或只改最后一步重排，均触及不到这一轮被裁掉的章节。 |

因此本题的首个实验应在图调整后的全局截断**之前**接入精确章节证据，先测目标能否通过预选，再测能否在现有预算下送达。1.353839 仅表示此轮跨入预选的大致距离，最终入选需要另测，更不能把这个常数写进生产代码。其他问句按下表排查。

冻结同一组 `candidate_files`、文件分及预算，分别回放 doc-only、code-only、混合输入，再运行一次公开 `run_plan`。按 `路径 + 标题 + 行区间` 跟踪 §1.1，同时追踪一段高排名代码和同文档的错误章节。记录 docs evidence 秩、传入 builder 的文件秩、原始 `section` 符号、`file_prior` 与词项/引用分、图调整后秩、预选截点、每文件计数、剩余 token、最终 `candidate_chunks` 和对调用方实际暴露的内容。见 [已有章节证据](../../src/ace_lite/index_stage/docs_channel.py#L337) 和 [builder 输入](../../src/ace_lite/chunking/builder.py#L823)。

| 第一个可观测失败点 | 执行动作 |
| --- | --- |
| docs evidence 中无正确章节，或 Markdown 索引无对应符号 | 分别检查章节检索用词、标题层级及起止行，修复证据召回或区间映射，补同名标题反例。 |
| 正确章节有证据也有符号，混合后在排序/预选落后 | 进入 T3 的有界章节加分实验。保存该章和入选边界代码的分项，测出为跨过边界实际需要的增量。 |
| 预选后才被预算、每文件上限或后级筛选移除 | 只调整实际淘汰它的规则或片段长度。同预算回放，并记录替换了哪一条。每文件章节上限只在达到上限时起作用。 |
| 章节已进入结果，但展示片段只有标题或漏了包名 | 检查公开披露模式和答案所在行，修正定位或摘录。保持原模式允许的内容范围。 |

**交付**：一张逐阶段位置表和一组只改一个变量就能使漏选出现/消失的回放；提交实现前给出第一个淘汰点。单纯出现另一个 Markdown 章节不算通过。

### T3 · 检索维护者按 T2 的结果修复并做留出验收，约一至两天

若首次掉队在打分，首选复用 docs 通道已经计算的 `path / heading_path / line_start / line_end / score`。以同路径、准确标题和对应区间把**该章**的证据传入 builder；同名或嵌套章节取最具体的匹配，匹配不唯一时回退现有分。一个章节只计一次。可先实验 `旧分 + λ × 章节证据归一分`，将新增量记入 `score_breakdown`；λ=0 是对照，仅用训练题确定最小有效 λ。归一分的范围和分母写入结果，避免把文件自身证据再次加给整份文档。若证据没覆盖目标章节，返回 T2 的第一行。修改排序须同步检查候选缓存和 chunk 缓存的依赖及失效条件。见 [章节检索](../../src/ace_lite/index_stage/docs_channel_ranking.py) 和 [chunk 缓存契约](../../src/ace_lite/chunk_cache_contract.py)。

| 拟议合并门 | 判断方式 |
| --- | --- |
| 原问句得到可用答案 | `candidate_files@8` 含目标，`candidate_chunks@K` 含 §1.1。定位模式下返回的章节区间覆盖第 28 和 44 行；提供正文的模式另验实际可见内容含遮蔽原因、`dsh-core`。题库保存标题和文本锚点以适应行号移动。 |
| 泛化与代码保护 | 比较同配置、同 K 的 baseline 和实验组。留出文档题的章节 Hit@K 严格提高；代码题的文件 Hit@8、符号 Hit@K 和标准 MRR@K 均不下降。混合题分别报两类金标的命中，列出每个被替换的正确结果。样本数和分子随比率一同提交。 |
| 成本与确定性 | 每次都满足已有 token 预算、文件/章节上限；同分按稳定路径和行号打破。报告冷热耗时、估算 token 和输入规模。建议用同机交替运行 5 轮，完整 plan 中位耗时超过同期基线 10% 时先定位新增开销。 |
| 入口兼容 | quick gate 继续使用其原问法与原阈值，单列历史值 0.900 / 0.622；完整 plan 使用自己的文件、章节、代码指标。检查 v1 默认、v1 显式 RRF、v2 各自的实际状态，冷/热排序一致。见 [quick 门及阈值](../../../../dsh-rust/.scratch/ace-lite/eval/gate.py#L31)。 |

**停用条件**：原题仅靠整文件抬分才命中、留出题无收益、正确代码符号被挤掉或成本超门，就保留 T0 的回放和 T1 的配置修复，撤回 T3 的排序增量并失效相关缓存。小样本通过后才扩大到其他仓库。固定文档席位、统一提高文档文件分和直接把 6.42 放大到 13.98 都不能区分同文件的正确与错误章节。

### T4 · CI 维护者独立归因指纹失败，约半天

在同一机器、相同解释器上交替跑父提交与修复提交，各测单跑及原全量并发条件；记录实际并发命令、次数、耗时、`trust_class`、`timed_out`、`budget_exhausted` 和降级原因。测试同时设有 1 秒 git 子操作超时与 2000 ms 总预算。先每格三轮，偶发未复现时记录分母并保留待定。两版本同负载同类退化才支持环境归因；若只在修复提交稳定复现，按回归追踪。分别保留宽预算精确路径和极小预算降级测试。

```powershell
.\.venv\Scripts\python.exe -m pytest -q tests/integration/test_runtime_fingerprint_large_repo.py
```

**发布记录**：分开写定向测试、全量测试、已复现的时序条件。全量的 1 个失败保持可见，附独立跟踪结果。

## 4. 接手后的第一份交付

先提交 T0 的逐题基线和 T2 的 §1.1 阶段表，两者共用一份语料快照。配置补丁与排序补丁各自验收、各自回滚。上述人日、小样本数和 10% 耗时线是本评审建议的启动参数；接手团队应在看到实验结果前冻结最终门槛。历史数字来自原始 JSON 和原报告，28 项定向测试为本次实跑。完整测试套件及历史 596 文件工作树的精确重放未在本次评审执行。
