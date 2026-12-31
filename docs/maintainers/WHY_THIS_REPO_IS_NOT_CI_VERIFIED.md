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
| `CI liveness: push=OK — 最近 7 天 N 次 push run on main` | 7 天内有 `event=push&branch=main` 的 run，且其中一次就是 `origin/main` 当前 SHA | 0 |
| `CI liveness: push=DEAD — 最近 7 天 0 次 push run on main` | 7 天内没有 `event=push&branch=main` 的 run | 3 |
| `CI liveness: push=STALE — 最近 push run 为 <sha7>，main 为 <sha7>，main 最新提交未被 CI 验证` | 有 push run，但跑的不是 main 现在这个提交 | 3 |
| `CI liveness: pull_request=OK \| DEAD \| FAILED \| STALE — ...` | PR 通道独立判定：最近一次 run 绿、无 run、最近一次红、PR head 已前进 | 0 / 3 |
| `CI liveness: pull_request=PENDING — PR head <sha> 的 run <id> 仍在执行...` | 当前 head 的 run 还没结束（在 CI 里就是这道检查自己的 run）：既不算绿也不算红，不计入失败 | 0 |
| `CI liveness: push=UNKNOWN — 无法访问 GitHub API` | `gh` 缺失、未登录、API 报错、或读不到 `origin/main` | 3 |
| `CI liveness: UNKNOWN — 无法访问 GitHub API` | 同上，整层汇总（任何通道读不到都算未验证） | 3 |
| `CI liveness: UNVERIFIABLE — <原因>` | 所选载体没有可观测的远端 CI（例如本地门禁 `--provider none`） | 4 |
| `CI liveness: DEGRADED — push 通道失效已按 carrier=<x> 留档，整体不判为通过` | push 死、PR 活，且 `.github/ci-carrier.yml` 有 owner 留档 | 5 |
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

**为什么 DEAD 不是 0，也不是 degraded**：一个通道死了就是死了。只有在
`.github/ci-carrier.yml` 里写下 `carrier: pr-only` / `mirror` / `local` 加 `decided_at`
（且没有未知键）之后，整体才降到 DEGRADED（5）——不判通过，也不混进失败计数。
UNKNOWN / UNVERIFIABLE / 静态层红 / main tip 未验证都不能被 degraded 吸收：
载体决定只能解释「为什么没有 push run」，永远不能解释「main 这个 tip 验证过」。

活性层**不允许**被降级成 report-only，也不允许静态层顶替它。是否降级必须由 owner
写进台账条目再改，代码里没有这个开关。

## bootstrap 例外（草案，尚未实现）

现状有一处自锁：required check = `quality`，而本 PR 要引入的正是这道门禁本身。
按当前规则，这个 PR 合并前的状态必然是「push 通道死 + main tip 未验证」，
于是 `quality` 在自己的 PR 上必红，等于把「修门禁的 PR」挡在门外。

这是 **bootstrap 期**问题，不是门禁该放宽的信号。可选的两种机制（arch 二选一，
都还没实现；在选定之前，入口行为保持现状，不许临场改判定）：

### 方案 A：`ci-carrier.yml` 增加 `waivers:` 段落 + 到期日

```yaml
carrier: pr-only
decided_at: 2026-12-31T00:00:00Z
note: push 通道失效，PR 通道是记录载体
waivers:
  - id: bootstrap-gate-001
    scope: main-tree-unverified
    reason: 引入这道门禁的 PR 自己无法满足它
    expires_at: 2027-01-14T00:00:00Z
    refs: [PR#1]
```

- 只对**白名单里的失败类别**生效：`main-tree-unverified`（以及 `push-dead`
  已被 `carrier` 覆盖）。`UNKNOWN`、`UNVERIFIABLE`、静态层红、`STALE` 一律不可
  豁免——前两者是「看不见」，后两者是「看见了不对」，四种都不该被一张纸放过。
- 到期即恢复红：`expires_at` 过了就等同 waiver 不存在，且结论行里印出
  `waiver bootstrap-gate-001 已过期`。有效期上限建议 14 天，超过直接判参数错。
- 防滥用：waiver 必须带 `id` + `reason` + `expires_at` + `refs`，缺一即视为
  无 waiver；每个 waiver 的 id 一旦用过不可续期（续期要换新 id，留下痕迹）；
  门禁在结论行原样打印 waiver id 和到期时间，任何 review 都能看到这次绿是
  谁批的、到哪天为止；`waivers` 段落的存在只把 verdict 从 6/3 变成
  `WAIVED`（新的独立结论行 + 独立计数），**不变 0**，也就是 required check 仍
  需要 owner 手工确认，而不是自动放行。
- 代价：`ci-carrier.yml` 变成「能改判定」的文件，它本身必须走 owner review，
  并且要防止「一次 waiver 到处复用」。

### 方案 B：`phase: bootstrap` 字段，bootstrap 期只报 degraded 不阻断

```yaml
phase: bootstrap          # 或 stable
bootstrap_until: 2027-01-14T00:00:00Z
```

- 当 `phase: bootstrap` 且未过期时，main-tree 的 `UNVERIFIED-MAIN`（6）按
  DEGRADED 处理：结论行改成 `CI gate: BOOTSTRAP — main tip 未验证，phase=bootstrap
  截止 <date>`，退出码 5，门禁摘要进 degraded 桶，不算通过也不算失败。
- 好处：不需要 waivers 列表，语义是全局的「这个仓库还在建门禁」。
- 防滥用：`bootstrap_until` 必填且有硬上限（建议 30 天）；过期后 `phase` 字段
  直接判参数错（而不是静默忽略），逼着有人来删；`phase: bootstrap` 期间
  `quality` 的结论行必须带上 `phase=bootstrap`，避免日后有人把它当成普通绿；
  只有 `UNVERIFIED-MAIN` 可被降级，`STALE`/`UNKNOWN`/`UNVERIFIABLE`/静态层红
  仍然阻断；并且 bootstrap 期内禁止把 `quality` 设成 required（这一点只能靠
  仓库设置保证，脚本无法自证）。
- 代价：`phase` 是全局开关，一旦有人忘了它，整个仓库长期停在「不阻断」状态；
  方案 A 的粒度更细但更啰嗦。

两者共同的前提：**任何 waiver/phase 都不能让 `main` 的 tip 在没有一次绿 run 的
情况下变成 0。** 它们只能把「红」改成「明示的未验证」，把判断权交回 owner。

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
