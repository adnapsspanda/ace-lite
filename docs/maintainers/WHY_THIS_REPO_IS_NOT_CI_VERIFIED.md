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
内容——但**「差别在 fork 身份」这个推断是错的，已撤回**（过度外推：它把「合并前
7 天的 push 事件沉默」当成了 fork 的结构性属性）。事后逐条查证能确定的是：

- 本仓 push 事件 run 并非不存在：main 的合并 run `52929869240`
  （2026-12-31T08:16:29Z，`head_branch=main`，`success`）就是真实渲染过的 push run；
- 沉默是 **push 事件级、不分分支**的：main 在 01:03Z–05:27Z 的 7 次推送 0 次 run，
  同期 `release/**` 探针 0 次 run，而 `pull_request` / `workflow_dispatch` 全程正常；
- 沉默恰好在 PR #1 合并那次结束，之后 push 触发器按 `push.branches` 正常过滤
  （见下文「实测：哪些分支会触发 push run」）。

确切成因在仓库外部无法判定（候选：仓库级 Actions 开关在 08:16 前后被重新启用，
或 GitHub 在那之后才登记 push 触发器），因此本文只记录可复现的事实。

补充（2026-12-31）：开 PR #1 时本仓库第一次出现非 dispatch 的 run
（`event=pull_request`，run `52913689605`）。以后遇到「CI 没跑」，先看 `event`
与 `branch=` 查询结果，不要笼统地说「触发全死」，也不要推给 fork 身份。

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
| `CI gate: 条件 1/3 main tree — OK \| MISMATCH \| UNKNOWN：<detail>` | **仅 steady**硬性条件 ①：main tree == 最近一次合入的 PR 的 head tree（squash 合入时两者同树） | 参与 |
| `CI gate: 条件 2/3 pull_request — OK \| FAILED \| UNKNOWN：<detail>` | **仅 steady**硬性条件 ②：那个合入的 PR 在 pull_request 通道上有 OK 记录；OK 时 detail 带 run id | 参与 |
| `CI gate: 条件 3/3 push — OK \| FAILED \| PENDING \| UNKNOWN：main tip <sha7> 的合并 push run <id> 成功` | **仅 steady**硬性条件 ③：**main tip 那次合并对应的 push run** 成功。判据是「这个提交的 push run」，不是「最近 24 小时有 run」，也不是任何窗口计数 | 参与 |
| `CI gate: 锚点 (i) main tip — OK：<sha>（短 <sha7>）\| 缺失：读不到 main tip` | **仅 steady**：条件 ② 的锚点三行随结论行一起打印。缺 (i) 即非零 | 参与 |
| `CI gate: 锚点 (ii) 合并 push run — OK：run <id> conclusion=<结论>\| 缺失：main tip <sha7> 没有 push run` | 条件 ② 的锚点：该 tip 对应的合并 push run 及其结论。缺 (ii) 即非零 | 参与 |
| `CI gate: 锚点 (iii) main tree — OK：<tree> \| 缺失：无法从 main tip <sha7> 推出 tree` | 条件 ② 的锚点：由该 tip 推出的 main tree 哈希。缺 (iii) 即非零 | 参与 |
| `CI gate: 锚点陈旧 — main tip <sha> 落后于 origin/main <sha>（合并可能绕过 PR）` | 本次 PR run 手里那份 `origin/main`（fetch 前）落后于 fetch 后的远端 main：可能有一次合并绕过了 PR | 3 |
| `CI gate: 锚点陈旧检查 — fetch 前 origin/main <短>，fetch 后 refs/ace-anchor/main <短>（相同 \| 已前进）` | 陈旧检查的证据行：显式 `git fetch`（fetch 进临时引用 `refs/ace-anchor/main`，不碰开发者 `origin/main`）前后各打一次引用，相同也照打 | 参与 |
| `CI gate: 锚点陈旧检查 — fetch 前 origin/main 不存在 → fetch，fetch 后 refs/ace-anchor/main <短>` | checkout 没有该引用时说明「先 fetch 再比」，并展示 fetch 后的结果 | 参与 |
| `CI gate: 锚点陈旧检查 — 无法确定远端 main（两次 fetch 均失败）` | 两次 fetch 都失败：不拿猜测的 tip 判定，直接失败 | 3 |
| `CI gate: 锚点陈旧检查 — 判定用 main tip <短>（来源：fetch 后 refs/ace-anchor/main \| 远端 HEAD）` | 脚本据以判定的 main tip 与它的来源（判定对象与锚点三件套一致） | 参与 |
| `CI gate: 锚点陈旧检查 — OK：判定用 main tip <短> 与远端 HEAD 一致，不陈旧` | 判定结论：不陈旧 | 0 |
| `CI gate: OK — steady: 三条硬性条件都成立（main tree == 已验证 PR head tree；最近合入的 PR 有 pull_request OK 记录；main tip 的合并 push run 成功）` | steady 三条硬性条件都成立 | 0 |
| `CI gate: FAIL — steady: <原因>` | steady 至少一条硬性条件不成立 | 3 |
| `CI gate: PENDING — steady: 判定硬性条件所依赖的 run 仍在执行，等它结束再判定` | 不成立的判断所依赖的 run 还没结束：等待，不算红 | 0 |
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
也不是一个开关。steady 的三条硬性条件里有两条仍然锚在「通道真的跑过」上，见下一节。

## steady 的三条硬性条件（2026-12-31 口径二次修订）

arch 先推翻「steady 下 push=DEAD 就是硬红」，又推翻了「steady 下 push 降级为
informational」。**最终口径**：steady 的硬性条件回到**三条，只有这三条能影响退出码**：

1. **main tree == 最近一次合入的 PR 的 head tree**。结论行
   `CI gate: 条件 1/3 main tree — OK | MISMATCH | UNKNOWN：<detail>`。
2. **最近一次合入的那个 PR 在 pull_request 通道上有 OK 记录**。这一条被钉成三条
   可验证子条件，**缺一条即非零退出，并在结论行里点名缺的是哪条**：

   - **(a) 反查**：从 main tip 反查出对应的 PR 编号（squash 提交信息里的 `(#N)`，
     或 `gh pr list --state merged --json number,mergeCommit` 里
     `mergeCommit == main tip` 的那一条）。反查不到就是
     `(a) 无法从 main tip <sha7> 反查出对应的已合入 PR`。
   - **(b) 通道证据**：该 PR 的 **head SHA** 上必须有一条 `event=pull_request`
     且 `conclusion=success` 的 run，结论行把 **run id 与 head_sha 一起打印**，
     不许只写「有 OK 记录」。
   - **(c) 确属最近那一次**：该 PR 的 **merge commit 必须等于 main tip**。否则
     main 在它之后又前进过，它是历史而不是「最近一次合入」——不点名 (c) 就会
     让任意一个历史已绿 PR 蒙混过关。

   结论行 `CI gate: 条件 2/3 pull_request — OK | FAILED | UNKNOWN：<detail>`，
   OK 时 detail 形如
   `(a) 合入 PR #1；(b) head 29167d1 有 OK run 52928827180；(c) merge commit cd8b150 == main tip`。
3. **main tip 那次合并对应的 push run 成功**。结论行
   `CI gate: 条件 3/3 push — OK：main tip <sha7> 的合并 push run <id> 成功`。
   判据是**这个提交**的 push run（`event=push` + `head_branch=main` +
   `head_sha == main tip` + `conclusion=success`），**不是**「最近 24 小时有过
   push run」，也不是任何窗口计数：窗口计数会让「验证的是旧提交」重新变成绿。

三条都锚在「最近合入的那个 PR」与「main 的 tip」上，所以这道门**从不评判自己
所在的开放 PR**：开放 PR 自己的 run 还在跑或刚红过，都不进退出码。分工也清楚：
① 证明**内容**落到了 main（squash 合入时 main tree == PR head tree），② 证明
PR 通道**看见过**这份内容，③ 证明 main 的前进路径本身**真的被触发过且成功**。

**为什么 ③ 不写成「最近 24 小时有 run」**：那种判法只证明「这个仓库还有心跳」，
不证明「main 现在这个提交被验证过」。判据必须落在提交上，与
`check_main_tree_verified.py` 的 STALE 逻辑同源。

## steady 的判定发生在哪

这一节回答一个最容易读错的位置问题：**这套判定发生在每个 PR 的
`pull_request` run 里，不发生在 main push 里**。arch 决定的 (A) 口径里，
quality 不参与 main push，所以 main push 上出现 `test` / `docs` success、
`quality` skipped 是正常配置，而不是「门被跳过判定」的证据。

- **判定发生在每个 PR 的 `pull_request` run**。① ② ③ 三条硬性条件、以及下面
  的锚点行与锚点陈旧检查，都在这个 run 里算、并决定这个 run 的退出码。
- **main push 只负责证明「合并真的发生过」**，也就是条件 ② 的锚点：合并后的
  push run 存在且 `conclusion=success`。这次 main push run 是 **52940784319**
  （`test` 与 `docs` success、`quality` skipped 属正常）。它在 main push 上不再
  重跑一遍三点判定，因此**main push 的一身绿不能读成「门验过了」**——它只说明
  「有东西被合进 main 了」。
- **条件 ① 只有在「main tree == 最近合入 PR 的 head tree」之后才有区分力**。
  PR #3 合入之后，main tree 就等于 PR #3 的 head tree；也正是从下一个 PR 起，
  ① 才开始真正有区分力（能区分「main 的内容就是被 PR 验证过的内容」与
  「main 又漂移了」）。对着**第一个** PR run 的 ① 犯迷糊是误解：那时 main 尚未
  承载任何 PR 验证过的树，① 还没有可比对的落点。
- **`workflow_dispatch` 是「维护者怀疑锚点陈旧时的手动复核入口」**。它不承担
  常规判定，只在怀疑「本 PR run 观察到的 main tip 已经不是仓库当前最新合并」时
  手动触发一次复核。

为了让这些锚点**在 PR run 的输出里可见**，steady 下每个结论行之后都会打印三行
锚点（缺一即非零退出，并在行内点名缺哪项）：

- `CI gate: 锚点 (i) main tip — OK：<完整 sha>（短 <sha7>）`
- `CI gate: 锚点 (ii) 合并 push run — OK：run <id> conclusion=<结论>`
- `CI gate: 锚点 (iii) main tree — OK：<tree 哈希>`

三行锚点与下面的陈旧检查**判定同一个对象**：都取自「fetch 后那个临时引用指向的
commit」（`refs/ace-anchor/main` 的 SHA），而不是 checkout 手里可能已经过期的
`origin/main`。这样「锚点说 main tip 是谁」与「陈旧检查判的是谁」不会各说各话。

并印**锚点陈旧检查**：`origin/main` 是远端跟踪引用，checkout 可能把它停在克隆时的
基线，所以先显式 `git fetch --quiet origin +refs/heads/main:refs/ace-anchor/main`（失败
再退 `git fetch --quiet origin refs/heads/main:refs/ace-anchor/main`），再比对「fetch 前
的 `origin/main`」与「fetch 后的临时引用」，并把两侧都打印出来：

- `CI gate: 锚点陈旧检查 — fetch 前 origin/main <短>，fetch 后 refs/ace-anchor/main <短>（相同 | 已前进）`
- `CI gate: 锚点陈旧检查 — fetch 前 origin/main 不存在 → fetch，fetch 后 refs/ace-anchor/main <短>`（checkout 本来就没有该引用时）
- `CI gate: 锚点陈旧检查 — 无法确定远端 main（两次 fetch 均失败）`（两次都失败：不判定，**exit 3**）
- `CI gate: 锚点陈旧检查 — 判定用 main tip <短>（来源：fetch 后 refs/ace-anchor/main | 远端 HEAD（无本地 ref））`

**为什么 fetch 进临时引用而不是 `origin/main`**：这条检查也会被维护者在本地手动
跑（`workflow_dispatch`、或直接执行脚本）。若 refspec 写成
`+refs/heads/main:refs/remotes/origin/main`，一次手动运行就会**静默改写开发者自己的
远端跟踪引用**——一个只读的体检脚本不该有这种副作用。所以 main 被 fetch 进
`refs/ace-anchor/main`，读完 SHA 后立即 `git update-ref -d refs/ace-anchor/main`
删除；脚本只需要那个 SHA，commit 对象留在对象库里即可推 tree。若删除失败（例如
仓库只读），残留位置是 `.git/refs/ace-anchor/main`，清理命令就是
`git update-ref -d refs/ace-anchor/main`。

**两次 fetch 都失败时不猜**：没有可用的远端 main 时，「本次 PR 是否落后」这个问题
根本无法回答。此时脚本打印上面那条「无法确定远端 main」并 **exit 3**，**不**退回到
「手里哪个引用就用哪个」的猜测式判定——用可能已经落后的 tip 去宣布 steady 绿，
正是这条检查要防的事。

判定结论只有两种：不陈旧时打
`CI gate: 锚点陈旧检查 — OK：判定用 main tip <短> 与远端 HEAD 一致，不陈旧`；
若 fetch 前进过该引用（或判定用的 tip 不等于远端 HEAD），打印
`CI gate: 锚点陈旧 — main tip <sha> 落后于 origin/main <sha>（合并可能绕过 PR）`
并以 **exit 3** 结束——三条条件全绿而锚点陈旧时，门判失败：绿的是旧锚点。

取法选 **fetch**（而不是「只调 GitHub API」或「只读 event payload」）：判定要回答的是
「本次 PR 相对**此刻**的远端 main 是否陈旧」，fetch 拿到的是远端此刻的真实 SHA，并且
与脚本后面推 tree 的路径同源、同一份对象库；event payload 里的 `base.sha` 是触发时的
快照，事后合并就过期了，API 则要额外依赖 token 权限，且与本地 tree 读取来源不一致。

### 这条口径的已知盲区（由 ruleset 承担，不由本脚本承担）

② 锚在「最近一次合入的 PR」上，因此它有一个必须写明的盲区：**若 PR 通道将来
静默失效，本脚本不会变红**——最近一次合并发生在失效之前，它手里的证据仍然是
真的。那时挡住变更的是 ruleset（合并根本完成不了），这道风险由 ruleset 承担，
不由本脚本承担。脚本的职责是「报告通道当前可验证的证据」，**不是「独立证明通道
活着」**；把后者也压给脚本，只会得到一条永远红或永远假的检查。

### 踩坑记录：门在评自己同类的 run 时会假红

2026-12-31 实测：run `52933480785` 那一次以 **exit 3** 结束。原因是当时的口径
让 steady 去看「本 PR 自己的 run」，而那条 run 就是门自己——它在跑的时候被自己
判成非绿。这是**实测教训**，也是现在 ①②③ 全部锚在「最近合入的 PR」与「main
tip」上、`_still_executing` 的 run 一律按 PENDING 等而不是按红判的直接原因：
自我指涉的判定必须被结构性排除，不能靠窗口或时间差绕。

**为什么撤销「push 降级为 informational」**：那一版的理由是「fork 仓结构性不产生
push run」——**这个说法是过度外推，已从文档与注释删除**。它依据的是合并前的 7 天
历史，而那段历史里本仓根本还没有一条 push run 可数；反过来，本仓 main 自己的
合并 push run `52929869240`（2026-12-31T08:16:29Z，`head_branch=main`，`success`）
就是 fork 仓里真实渲染过的 push run。用一个被自己仓库反例否掉的前提去关掉一条
硬条件，比留着一条硬条件更贵。

steady 下不再单独打印 `CI liveness: push=...` 通道行，改由 `条件 3/3 push` 承担；
bootstrap 与无载体决定时仍照旧打印通道行。


**这行的语义只有两个**：bootstrap 期间 `push=DEAD` 仍是
`NOT VERIFIED (bootstrap)` 的证据行（结论 `CI gate: BOOTSTRAP — ...`，退出码 5，
语义不变）；steady 期间它变成 `CI gate: 条件 3/3 push — FAILED`，退出码 3。

### 实测：哪些分支会触发 push run

说「fork 仓不产生 push run」没有依据，有依据的是这一组对照实验。`ci.yml` 的 push
触发写的是 `push: branches: [main, release/**]`，于是各推一个只带空提交的分支，
各等 5 分钟：

| 分支 | 命中 `push.branches` | `actions/runs?event=push&branch=<branch>` total_count | run id |
| --- | --- | --- | --- |
| `probe/x` | 否 | 0 | — |
| `release/x` | 是（`release/**`） | 1 | 52935740531 |

结论：**push 事件的分支过滤在本仓正常生效，命中就产生 run，不命中就不产生**。
所以「某分支没有 push run」不能推给 fork 身份，只能推给触发过滤器（或该分支上的
`ci.yml` 本身），必须逐例看 `branch=` 的查询结果。两个实验分支用完即删。

**`head_branch=` 不是合法的 runs 过滤参数**：传了会被忽略，返回的是与分支无关的
run 列表（看起来「有 / 没有 run」都可能是假象）。查一个分支的 run 只能这样：
`gh api 'repos/<owner>/<repo>/actions/runs?event=push&branch=<branch>'`。

**历史矛盾的记录（`release/ci-probe` 命中 `release/**` 却 0 run）**：该分支
（commit `9323676`）确实带着 `push: branches: [main, release/**]` 的 `ci.yml`，
所以过滤器解释不了它。逐条查证后能确定的事实是：本仓全部 push 事件 run 只有两条
（main 的合并 run `52929869240` 与 `release/x` 的 `52935740531`），而 main 在
01:03Z–05:27Z 之间有 7 次推送、一条 push run 都没有；同期 pull_request 与
workflow_dispatch 的 run 全部正常。也就是说，**沉默是 push 事件级别的、不分分支的，
并且恰好在 PR #1 合并那次（08:16Z）结束**。仓库外部无法再判定当时的确切成因
（候选：仓库级 Actions 开关在 08:16 前后被重新启用，或 GitHub 在那之后才登记
push 触发器）。要判定它得再往 main 直推一次，本任务不允许，因此这里**只记录事实、
不给推断**。

同一时刻按 (a)(b)(c) 三条逐项查证的结果（2026-12-31 实测，命令原文见下）：

- (a) 被推的 `release/x` 分支上确实带着 `ci.yml`（从 main 分出，`push.branches`
  含 `release/**`）；
- (b) `gh api repos/adnapsspanda/ace-lite/actions/workflows` 里
  `ci | .github/workflows/ci.yml | active`，workflow 是启用的；
- (c) `actions/permissions` = `{"enabled":true,"allowed_actions":"all",
  "sha_pinning_required":false}`（`actions/permissions/access` 对公开仓返回 422
  「Access policy only applies to internal and private repositories.」，该维度对
  本仓不适用）。

也就是说，决定性的证据是实验本身：`release/**` 命中就产生 run（`release/x` →
`52935740531`），不命中就不产生（`probe/x` → 0 run）。**「fork 不支持 push」已被
本仓自己的 run 否掉，不再作为任何判据的理由。**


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
   三条硬性条件都打印 OK 且**整体 exit 0**；或者诚实说出哪一条没成立——
   `CI gate: 条件 1/3 main tree — MISMATCH`（exit 3）、
   `CI gate: 条件 3/3 push — FAILED：main tip <sha7> 没有成功的 push run`（exit 3）、
   `CI gate: PENDING — steady`（exit 0，等依赖的 run 结束）。这一步的 run id 与本文件
   第一次 bootstrap run 的 id 一起留档在下面的表格里。

### 两步结构：报告 step 与判定 step

一次 `run:` 步骤只要非零就是把 job 判红，所以「既要打印 BOOTSTRAP、又要在 steady
里阻断」不能挤在一个 step 里：那样 bootstrap 也会红，整个 bootstrap 就白开了。
现在拆成两步（`.github/workflows/ci.yml` 的 quality job）：

| step | 命令 | bootstrap | steady |
| --- | --- | --- | --- |
| `CI trigger health report` | `--mode report` | **exit 0**（合法 bootstrap），但同屏打印 `CI gate: NOT VERIFIED (bootstrap) — 单独记账，不计入通过数，也不按失败算`；三种情形自己非零：无载体文件 = 3、`phase` 非法/未知键 = 2、main 已承载被验证 tree 仍写 bootstrap = 3 | 打印全部结论行，exit 0（阻断交给下一步） |
| `CI trigger health verdict` | `--mode verdict` | `if: steps.ci_trigger_health_report.outputs.phase != 'bootstrap'` 为假 → 具名跳过，job summary 写入 `skipped: bootstrap phase` | 只按三条硬性条件阻断：① main tree 不成立 → 3、② 最近合入 PR 的 (a) 反查 / (b) pull_request OK run / (c) merge commit == main tip 缺任一条 → 3、③ main tip 没有成功的合并 push run → 3；`UNKNOWN` → 3 |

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
| bootstrap（PR #1） | `feat/ci-trigger-health` | 52928827180（push=DEAD 的真实证据行） | `CI gate: BOOTSTRAP — blocking disabled, push=DEAD, main-tree=UNVERIFIED` | 5 |
| steady（旧口径：两条硬条件，已被推翻） | `ci-carrier-steady` | 52934620454（commit 5a7e1aa） | 该 run 打印的是 `条件 1/2` + `条件 2/2` 与 `push=... (informational)`：口径已作废，仅留作历史 | 0 |
| steady（当前口径：三条硬条件，② 已钉成 (a)(b)(c)） | `ci-carrier-steady` | 52937529884（commit 9f6eb17） | ② 那一行还是旧写法（`OK：合入 PR #1 head 29167d1 有 OK run ...`），(a)(b)(c) 之前的口径 | 0 |
| steady（当前口径 + ② 的 (a)(b)(c)） | `ci-carrier-steady` | 52939652537（commit 8484cf9） | 见下方「steady 取证」 | 0 |

### steady 取证（run 52939652537，commit `8484cf9`）

本次 `phase: steady` 的几何关系：main tip `cd8b150` 的 tree 就是 PR #1 head
`29167d1` 的 tree（①），PR #1 在该 head 上有 OK run `52928827180`（②），main tip
那次合并的 push run 是 `52929869240`（③，`event=push`、`head_branch=main`、
`conclusion=success`）。同一路径上有三份各自的证据，互不代替。

`CI trigger health report`（原文）：

```
CI static: OK — triggers present: push (branches: main), pull_request, workflow_dispatch
CI gate: 条件 1/3 main tree — OK：main tree b1ff592 == 最近合入 PR #1 head 29167d1 的 tree
CI gate: 条件 2/3 pull_request — OK：(a) 合入 PR #1；(b) head 29167d1 有 OK run 52928827180；(c) merge commit cd8b150 == main tip
CI gate: 条件 3/3 push — OK：main tip cd8b150 的合并 push run 52929869240 成功
CI gate: OK — steady: 三条硬性条件都成立（main tree == 已验证 PR head tree；最近合入的 PR 有 pull_request OK 记录；main tip 的合并 push run 成功）
```

`CI trigger health verdict`：同一份 JSON 报 `"verdict": "ok"`、`"status": "ok"`，
`"steady": true`、`"push_condition_status": "ok"`，
`"pull_request_condition_detail": "(a) 合入 PR #1；(b) head 29167d1 有 OK run 52928827180；(c) merge commit cd8b150 == main tip"`，
步骤退出码 0。注意同一份 JSON 的 `pull_request` 通道条目是
`"status": "pending"`（本 run `52939652537` 自己还在跑，被自我排除），steady 的
② 仍然是 `ok`——这正是「门不评自己」在真实 run 里的样子。

`CI main tree verified` 与 `CI main tree verdict` 两行相同（原文）：

```
CI gate: OK — main tip cd8b150 与已验证 29167d1 同树/同提交
```

整条 run 结论 `success`（quality / test / docs-validate 全绿）。

`phase: steady` 时退出码只由三条硬性条件决定：main tree 必须 == 最近一次合入 PR 的
head tree（不成立 → 3，`check_main_tree_verified.py` 另外给出 `UNVERIFIED-MAIN` 6 /
`STALE` 3）；那个合入的 PR 必须在 pull_request 通道上有 OK 记录（不成立 → 3）；
main tip 那次合并对应的 push run 必须成功（不成立 → 3，判据是这个提交，不是窗口）。
读不到 API 是 `UNKNOWN` 3。三条锚的都是「已合入的 PR」与「main 的 tip」，所以开放 PR
自己的 run 从不参与判定。任何机制都不得把未验证的 main tip 变成绿。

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
