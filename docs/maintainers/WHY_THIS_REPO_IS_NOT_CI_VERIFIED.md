# 为什么本仓库不能被当作「CI 验证过」的仓库

本文记录一条已经付出过代价的结论：**`ci.yml` 里写着触发条件，不等于远端真的在触发。**
任何人打算把「CI 全绿」当作合并依据之前，先读完这一节，避免按「声明缺失」开错方。

## 现象

`.github/workflows/ci.yml` 声明了三种触发：

- `push`：`branches: [main, release/**]`
- `pull_request`
- `workflow_dispatch`

而仓库历史里记录的 28 次 run **全部是 `workflow_dispatch`**，`event=push`、
`pull_request`、`schedule` 合计 0；两个 `nightly-*` 定时工作流也各 0 次。
也就是说：声明一直在，机制是死的，而只读 YAML 的门禁会永远绿。

## 已做过的探针

| 探针 | 做法 | 结果 |
| --- | --- | --- |
| `release/**` 空提交 | 往 `release/ci-probe` 推一个空提交 | 等待 7 分钟，0 次 run |
| 同 workflow、非 fork 私有仓 | 把同一份 workflow 放进一个普通（非 fork）私有仓，push | 约 9 秒生成 run |
| 只改 workflow 内容 | 在本仓库 push 对 `.github/workflows/` 的修改 | 0 次 run |
| 普通功能分支 push | push `69a5f2d` 到 `feat/ci-trigger-health` | 0 次 push run（同一提交的 PR 事件在 10 秒内起 run） |

同一份 YAML 在非 fork 仓库 9 秒触发、在本仓库 7 分钟 0 次，差别不在 workflow
内容，而在仓库本身。结论：**fork 关联（public fork，parent `z2m2020/ace-lite`）
导致自动触发失效**，`workflow_dispatch` 之外的事件不会进来。

补充（2026-12-31）：开 PR #1 时本仓库第一次出现非 dispatch 的 run
（`event=pull_request`，run `52913689605`）。所以准确的现状是：`pull_request`
活着，**`push` 是死的那一个**，`schedule` 仍未观测到。以后遇到「CI 没跑」，
先看 `event`，不要笼统地说「触发全死」。

## 门禁怎么说话

`scripts/check_ci_trigger_health.py` 分两层，每个事件各打一条结论行，
`scripts/check_main_tree_verified.py` 再答一道更严的问题：main 现在的 tip 本身
是不是被绿 PR 验证过的那棵树。

| 结论行 | 含义 | 退出码 |
| --- | --- | --- |
| `CI static: OK — triggers present: push (branches: main), pull_request, workflow_dispatch` | 声明齐全 | 0 |
| `CI static: FAIL — ...` | 少声明，行内点名缺哪一项 | 1 |
| `CI liveness: push=OK — 最近 7 天 N 次 push run on main` | 7 天内有 `event=push&branch=main` 的 run，且其中一次就是 `origin/main` 当前 SHA（bootstrap / 无载体决定时） | 0 |
| `CI liveness: push=DEAD — 最近 7 天 0 次 push run on main` | 7 天内没有 `event=push&branch=main` 的 run（bootstrap / 无载体决定时） | 3 |
| `CI liveness: push=STALE — 最近 push run 为 <sha7>，main 为 <sha7>，main 最新提交未被 CI 验证` | 有 push run，但跑的不是 main 现在这个提交（bootstrap / 无载体决定时） | 3 |
| `CI liveness: push=OK \| DEAD \| STALE (informational, 不进退出码) — fork 仓不支持 push 触发；本仓策略 = 所有变更经 PR + ruleset 强制` | **仅 steady**：push 通道照事实打印，并带上这句固定原因文案；不参与退出码 | 不影响 |
| `CI gate: 条件 1/2 main tree — OK \| MISMATCH \| UNKNOWN：<detail>` | **仅 steady**硬性条件 ①：main tree == 最近一次合入的 PR 的 head tree（squash 合入时两者同树） | 参与 |
| `CI gate: 条件 2/2 pull_request — OK \| FAILED \| UNKNOWN：<detail>` | **仅 steady**硬性条件 ②：那个合入的 PR 在 pull_request 通道上有 OK 记录；OK 时 detail 带 run id | 参与 |
| `CI gate: OK — steady: main tree == 已验证 PR head tree，pull_request 有 OK 记录（push 仅 informational）` | steady 两条硬性条件都成立 | 0 |
| `CI gate: FAIL — steady: <原因>` | steady 至少一条硬性条件不成立 | 3 |
| `CI gate: PENDING — steady: 当前 head 的 PR run 仍在执行，等它结束再判定两条硬性条件` | 最近合入 PR 的 run 还没结束：等待，不算红 | 0 |
| `CI liveness: pull_request=OK \| DEAD \| FAILED \| STALE — ...` | PR 通道独立判定：最近一次 run 绿、无 run、最近一次红、PR head 已前进 | 0 / 3 |
| `CI liveness: pull_request=PENDING — PR head <sha> 的 run <id> 仍在执行...` | 当前 head 的 run 还没结束（在 CI 里就是这道检查自己的 run）：既不算绿也不算红，不计入失败 | 0 |
| `CI liveness: pull_request=OK \| FAILED \| NONE (informational, self run excluded)` | **仅 bootstrap**：PR 通道照查，但剔除 `$GITHUB_RUN_ID` 本次 run 与同 head 仍在执行的 run 后再判定；`NONE` = 剔除后没有可用 run。该行只供人看，不参与退出码（bootstrap 仍是 5） | 5 |
| `CI liveness: push=UNKNOWN — 无法访问 GitHub API` | `gh` 缺失、未登录、API 报错、或读不到 `origin/main` | 3 |
| `CI liveness: UNKNOWN — 无法访问 GitHub API` | 同上，整层汇总（任何通道读不到都算未验证） | 3 |
| `CI liveness: UNVERIFIABLE — <原因>` | 所选载体没有可观测的远端 CI（例如本地门禁 `--provider none`） | 4 |
| `CI gate: BOOTSTRAP — blocking disabled, push=DEAD, main-tree=UNVERIFIED` | `.github/ci-carrier.yml` 写 `phase: bootstrap` 且 bootstrap 合法性由代码自校验通过（main 尚未承载任何 PR 验证过的 tree） | 5 |
| `CI carrier: bootstrap phase no longer legitimate — main already carries a verified tree` | main 已经承载了某个 PR head 的 tree / 就是某个 PR head，`phase: bootstrap` 已经失效却还写着 | 3 |
| `CI gate: OK — main tip <sha7> 与已验证 <sha7> 同树/同提交` | main 的 tip（或同树 squash）就是绿 PR run 的 head | 0 |
| `CI gate: STALE — main tip <sha7> tree <tsha7> 与所有已验证 tree 都不同` | 验证过别的东西，main 的内容已经漂移 | 3 |
| `CI gate: UNVERIFIED-MAIN — main tip <sha7> 从未出现在任何 PR run 的 head 里` | main 的 tip 从来没被 PR 跑过 | 6 |

退出码分得很细，是因为它们的修法不同：1 改 YAML，3 让远端真的跑一次，
4 换个能看见远端的载体，5 说明「按 owner 决定的载体在跑但 push 已死」，
6 说明「main 的前进路径根本没走过 PR」。参数错误是 2。

`release/**` 的 push、`workflow_dispatch` 一律不计入活性计数：查询条件就是
`event=push&branch=main`，并且逐条再校验 `event` / `head_branch` /
`created_at` / `head_sha`。

**为什么必须比对 SHA**：7 天里只要有一次旧 run，按「计数 ≥ 1」就算 OK 的话，
main 之后又前进了 20 个提交也照样绿——那不是验证，是记分牌。STALE 就是为这种
「看起来验证过、其实验证的是旧提交」准备的。

**为什么 DEAD 不是 0，也不是 degraded**：一个通道死了就是死了；活性层不允许被
降级成 report-only，静态层也不允许顶替它。唯一会把「阻断」关掉的机制是
`phase: bootstrap`，而它只在代码自己算出来的事实成立时才有效——不是一张纸，
也不是一个开关。steady 不是这条规则的例外，而是把投票权从 push 挪到别处，见下一节。

## steady 的两条硬性条件（2026-12-31 口径修订）

arch 推翻了上一版「steady 下 push=DEAD 就是硬红」的口径。现在 steady 的硬性条件
收敛为**两条，并且只有这两条能影响退出码**：

1. **main tree == 最近一次合入的 PR 的 head tree**。结论行
   `CI gate: 条件 1/2 main tree — OK | MISMATCH | UNKNOWN：<detail>`。
2. **那个 PR 在 pull_request 通道上有 OK 记录**（`conclusion=success` 的 run）。
   结论行
   `CI gate: 条件 2/2 pull_request — OK | FAILED | UNKNOWN：<detail>`，OK 时
   detail 里带 run id，例如
   `OK：合入 PR #1 head 29167d1 有 OK run 52928827180`。

两条都锚在「最近合入的那个 PR」上，所以这道门**从不评判自己所在的开放 PR**：
开放 PR 自己的 run 还在跑或刚红过，都不进退出码。这不是宽容，是必要——否则
每个新 push 都是红，等于又造一条永久红。两条的分工也清楚：① 只证明**内容**落到
了 main（squash 合入时 main tree == PR head tree），② 才证明 PR 通道**看见过**这
份内容；只有 ① 成立时，一个手工推上去的 main tip 仍会红。

**push 通道在 steady 下是 informational：不进退出码**，只打印一行固定文案

```
CI liveness: push=DEAD (informational, 不进退出码) — fork 仓不支持 push 触发；本仓策略 = 所有变更经 PR + ruleset 强制
```

理由（也是代码注释里的理由）：**fork 仓结构性不会恢复 push run**。这个仓库的
parent 是 `z2m2020/ace-lite`，探针已经证明同一份 YAML 在非 fork 仓 9 秒触发、在
本仓 7 分钟 0 次。于是 steady 下的 `push=DEAD` 硬红 = **永久红**；永久红的唯一
后果是所有人学会绕过它——那等于把「声明存在但没生效」换个更贵的版本重演一遍。
直接 push 到 main 由 **ruleset** 拦，不由一条永远红的检查假装拦。

**这行的语义只有两个**：bootstrap 期间 `push=DEAD` 仍是
`NOT VERIFIED (bootstrap)` 的证据行（结论 `CI gate: BOOTSTRAP — ...`，退出码 5，
语义不变）；steady 期间它是 informational（退出码由上面两条决定）。

> **删除 phase 文件不是退出 bootstrap 的方式，它是无决策，仍 exit 3。**
> 同上，删除也不是「进入 steady」的方式：`phase` 只能显式改写值。

PENDING 例外保持原样：最近合入 PR 的 run 还在跑时，结论行是
`CI gate: PENDING — steady: ...`，退出码 0——等它结束，既不算绿也不算红。

## `phase` 与 bootstrap 生命周期（方案 B 硬版）

`.github/ci-carrier.yml` 只有一个合法键 `phase`，只有两个合法值：

```yaml
phase: bootstrap   # 或 steady
```

- **没有默认值**：文件缺失 = 「没有载体决定」，push 死就是硬红 3，绝不当 bootstrap。
- **没有 `waivers:`，没有 `bootstrap_until`，没有到期日**：文件里出现这两个键
  （或任何其它未知键）= 未知键，参数错误退出 2（方案 A 连入口都不留）。
- `phase` 值非法（拼错、大小写不符、空值）= 参数错误退出 2，不静默当 steady。

**bootstrap 合法性由代码自算，不由人填。** 判定规则：main 当前 tree 是否等于
某个历史 PR head 的 tree，或 main tip 是否曾经就是某个 PR head 的 sha。

- 条件**不成立**（main 还没承载过任何被验证的树）：`phase: bootstrap` 有效，
  结论行固定为 `CI gate: BOOTSTRAP — blocking disabled, push=DEAD, main-tree=UNVERIFIED`，
  quality 日志额外打印一行原文 `本 PR 未被阻断是因为 bootstrap，不是因为它通过了`；
  退出码 5，门禁摘要把它放进 **Not Verified Checks** 桶，**不计入通过数**。
  该行之前还会打印一行 PR 通道现状：
  `CI liveness: pull_request=OK|FAILED|NONE (informational, self run excluded)`。

**这行是 informational（只在 bootstrap 出现）**：它照实报告 PR 通道现在长什么样，
但不参与退出码计算——bootstrap 仍是 5，红也不会变红、绿也不会变绿。三种标签只有
`OK`（剔除后最近一次完成的 run 是绿）、`FAILED`（剔除后最近一次完成的 run 是红）、
`NONE`（剔除后没有可用 run，包括「只有本次 run」和「只有同 head 还在跑的 run」）。

**为什么不能靠「bootstrap 期间整体不查 pull_request」回避自指**：自指是**可精确定位**
的——本次 run 就是 `$GITHUB_RUN_ID`，同一个 head 还没跑完的 run 就是
`head_sha == 当前 head && status == in_progress`。既然能点名，就该点名跳过，剩下的
照常判定并如实报告；「闭眼不看」会把「PR 通道其实已经绿了」这种有用信息一起丢掉，
还会掩盖「PR 通道整体坏了」这件事。同一段剔除代码同时服务 steady 的 `PENDING`
判定和 bootstrap 的 informational 行，不允许两套实现。

- 条件**已成立**（main 已经承载了被验证过的树/提交）：`phase: bootstrap` 已失效，
  无论通道多绿都退出 3，并打印
  `CI carrier: bootstrap phase no longer legitimate — main already carries a verified tree`。
- 无法判定（gh 不可用 / API 报错）：UNKNOWN，退出 3。看不见不等于可以关阻断。

**生命周期写死为一条规则**：bootstrap 在**第一条被验证的 PR 合入 main 的那一次**
结束，并且必须在**同一个 PR** 里把 `phase` 改成 `steady`。忘了改也没关系——代码
的自校验会让它自己失效（exit 3），不需要任何人记得翻开关。

### 何时把 `phase` 改回 `steady`（owner 已批准的合并路径）

1. **现在是 bootstrap 的原因**：main 的 tip 从未被任何 `pull_request` run 验证过，
   `push` 通道 7 天内 0 次 run——声明在、机制死。阻断照常执行的话，任何 PR 都过不了
   自己的质量门，也就永远没有第一条被验证的 PR。bootstrap 只关阻断、不关检查：
   push=DEAD 与 main-tree=UNVERIFIED 仍逐行打印，结论进 Not Verified 桶。
2. **改回的条件**：第一条在 bootstrap 下跑完的 PR 被 owner 批准合并时，该 PR **必须**
   在**同一个提交**里把 `.github/ci-carrier.yml` 的 `phase` 从 `bootstrap` 改成
   `steady`。不允许「先合了再说」——合并提交里仍写着 `bootstrap`，代码的自校验
   （main 已承载被验证过的 tree）会让后续每个 PR 都退出 3。
3. **改回后立刻验**：提交 `phase: steady` 的那个 PR 的 run 必须证明 steady 口径成立：
   `push` 那行是 `informational` 且**整体 exit 0**（两条硬性条件都成立），或者诚实说出
   哪一条没成立——`CI gate: 条件 1/2 main tree — MISMATCH`（exit 3）、
   `CI gate: PENDING — steady`（exit 0，等当前 head 的 run 结束）。不再是
   「push=DEAD 硬红 3」。这一步的 run id 与本文件第一次 bootstrap run 的 id 一起
   留档在下面的表格里。

### 两步结构：报告 step 与判定 step

一次 `run:` 步骤只要非零就是把 job 判红，所以「既要打印 BOOTSTRAP、又要在 steady
里阻断」不能挤在一个 step 里：那样 bootstrap 也会红，整个 bootstrap 就白开了。
现在拆成两步（`.github/workflows/ci.yml` 的 quality job）：

| step | 命令 | bootstrap | steady |
| --- | --- | --- | --- |
| `CI trigger health report` | `--mode report` | **exit 0**（合法 bootstrap），但同屏打印 `CI gate: NOT VERIFIED (bootstrap) — 单独记账，不计入通过数，也不按失败算`；三种情形自己非零：无载体文件 = 3、`phase` 非法/未知键 = 2、main 已承载被验证 tree 仍写 bootstrap = 3 | 打印全部结论行，exit 0（阻断交给下一步） |
| `CI trigger health verdict` | `--mode verdict` | `if: steps.ci_trigger_health_report.outputs.phase != 'bootstrap'` 为假 → 具名跳过，job summary 写入 `skipped: bootstrap phase` | 只按两条硬性条件阻断：条件 ① main tree 不成立 → 3、条件 ② pull_request 无 OK 记录 → 3、`UNKNOWN` → 3；`push` 行 informational，不参与 |

报告 step 绿不等于绿：`NOT VERIFIED` 同时出现在日志、job summary 与
`run_quality_gate.py` 的 not_verified 桶里；判定 step 的跳过在 UI 上是具名
`skipped: bootstrap phase`，不是一个谁也看不见的灰勾。

### bootstrap → steady 与 ruleset 的三句话

1. **bootstrap 期间靠人合并**，这是既定事实，不是临时妥协：ruleset 等 steady 绿灯
   出现之后再建，在 bootstrap 下先建 ruleset 等于把「人合并」伪装成「机器阻断」。
2. **从 bootstrap 转 steady 的动作 = 把 `.github/ci-carrier.yml` 里的 `phase: bootstrap`
   显式改写成 `phase: steady`**（只改值，保持单一键，不加任何其他字段）。**不要删除
   这个文件**：删文件等于「无载体决定」，报告 step 仍以退出码 3 硬红，不是回到 steady。
   **删除 phase 文件不是退出 bootstrap 的方式，它是无决策，仍 exit 3。**
   该 PR 必须**先于 ruleset 建立**合入。
3. **ruleset 只 require `quality` 一个 check 名**，不把报告 step（`CI main tree
   verified` 等同层信号）设成 required，避免双红时无法判定是谁拦的；建完必须做
   **反证**——故意让一个 PR 缺 `quality` 通过，确认 GitHub 真的拦住并留档。



| 阶段 | 分支 | run id | 结论行原文 | 退出码 |
| --- | --- | --- | --- | --- |
| bootstrap（PR #1） | `feat/ci-trigger-health` | 见 PR #1 描述 | `CI liveness: pull_request=... (informational, self run excluded)` + `CI gate: BOOTSTRAP — blocking disabled, push=DEAD, main-tree=UNVERIFIED` | 5 |
| steady 验证（新口径） | `ci-carrier-steady` | 52934620454（commit 5a7e1aa） | 见下方「steady 取证」 | 0 |

### steady 取证（run 52934620454）

`CI trigger health report`：

```
CI static: OK — triggers present: push (branches: main), pull_request, workflow_dispatch
CI liveness: push=OK (informational, 不进退出码) — fork 仓不支持 push 触发；本仓策略 = 所有变更经 PR + ruleset 强制
CI gate: 条件 1/2 main tree — OK：main tree b1ff592 == 最近合入 PR #1 head 29167d1 的 tree
CI gate: 条件 2/2 pull_request — OK：合入 PR #1 head 29167d1 有 OK run 52928827180
CI gate: OK — steady: main tree == 已验证 PR head tree，pull_request 有 OK 记录（push 仅 informational）
```

`CI trigger health verdict`：同一份 JSON 报 `"verdict": "ok"`、`"status": "ok"`，
步骤退出码 0。

`CI main tree verified` 与 `CI main tree verdict` 两行相同：

```
CI gate: OK — main tip cd8b150 与已验证 29167d1 同树/同提交
```

整条 run 结论 `success`（quality / test / docs-validate 全绿）。

`phase: steady` 时退出码只由两条硬性条件决定：main tree 必须 == 最近一次合入 PR 的
head tree（不成立 → 3，`check_main_tree_verified.py` 另外给出 `UNVERIFIED-MAIN` 6 /
`STALE` 3），那个合入的 PR 必须在 pull_request 通道上有 OK 记录（不成立 → 3），
读不到 API 是 `UNKNOWN` 3。`push=DEAD` 在 steady 下只是一行 informational，不进退出码。
两条锚的都是「已合入的 PR」，所以开放 PR 自己的 run 从不参与判定。
任何机制都不得把未验证的 main tip 变成绿。

> 历史遗留：`run-quality` 标签曾用来手工触发 quality job，现在代码里已不再引用，
> 也不再需要；标签本身的删除等 owner 处理。

## 镜像仓：谁才是唯一真相源

把门禁复制到第二个仓库（非 fork 镜像仓、下游 fork、私有副本）时，两处都绿可能
只是各自跑着**不同的** workflow 文件——一边更旧的 `ci.yml`，一边忘了删的探针，
或者只在一边改过 `on:` 块。此时「绿」什么也不证明。

因此：

1. **唯一真相源是本仓库（source），镜像仓（mirror）永远是被比对方。** 任何
   workflow 改动先落在 source，再同步到 mirror；反向同步视为错误。
2. `scripts/check_workflow_consistency.py` 逐文件比较 `.github/workflows/` 的
   SHA256，**并比较文件清单本身**（多一个少一个都算不一致）。不一致时退出码 1，
   逐文件打印 `missing` / `extra` / `different` 与两边的 sha。
3. 没有配置镜像仓时该检查输出 `SKIPPED:` 并以退出码 3 结束，**不是** 0：
   质量门禁把它记成 `skipped` 并列进摘要（`--mirror-repo` 或环境变量
   `ACE_LITE_MIRROR_REPO` 配置镜像仓）。「跳过」必须看得见，不能伪装成通过。
4. 输出第一行永远先声明真相源与本次比较用的 commit
   （`source of truth: <path> @ <sha>（N workflows）`），然后才是结论。
   远程镜像（`owner/repo`）按默认分支（或 `--mirror-ref`）读取，比较的是内容
   SHA256，不比较 blob sha。

## 相关文件

- `scripts/check_ci_trigger_health.py` — 静态 + 活性两层，`--json` 供门禁分层计数
- `scripts/check_workflow_consistency.py` — 镜像仓与源仓的 workflow 一致性
- `scripts/run_quality_gate.py` — `ci_trigger_health` 与 `workflow_consistency` 两个步骤
- `.github/workflows/ci.yml` — `quality` job 里的同名步骤
