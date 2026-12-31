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

`scripts/check_ci_trigger_health.py` 分两层，结论行格式固定：

| 结论行 | 含义 | 退出码 |
| --- | --- | --- |
| `CI liveness: OK — 最近 7 天 N 次 push run` | 7 天内有 push run，且**最新一次 push run 的 `head_sha` 等于 `origin/main` 当前 SHA** | 0 |
| `CI liveness: DEAD — 最近 7 天 0 次 push run，远端未验证` | 7 天内没有 `event=push` 且 `branch=main` 的 run | 3 |
| `CI liveness: STALE — 最近 push run 为 <sha7>，origin/main 为 <sha7>，main 最新提交未被 CI 验证` | 有 push run，但跑的不是 main 现在这个提交 | 3 |
| `CI liveness: UNKNOWN — 无法访问 GitHub API` | `gh` 缺失、未登录、API 报错、或读不到 `origin/main` | 3 |
| `CI liveness: UNVERIFIABLE — <原因>` | 所选载体没有可观测的远端 CI（例如本地门禁 `--provider none`） | 4 |

静态层（`CI static: ...`）只回答「声明在不在」，失败退出码 1；参数错误 2。
`release/**` 的 push、`workflow_dispatch`、`pull_request` 一律不计入活性计数：
查询条件就是 `event=push&branch=main`，并且逐条再校验 `event` / `head_branch` /
`created_at` / `head_sha`。

**为什么必须比对 SHA**：7 天里只要有一次旧 run，按「计数 ≥ 1」就算 OK 的话，
main 之后又前进了 20 个提交也照样绿——那不是验证，是记分牌。STALE 就是为这种
「看起来验证过、其实验证的是旧提交」准备的。

活性层**不允许**被降级成 report-only，也不允许静态层顶替它。是否降级必须由 owner
写进台账条目再改，代码里没有这个开关。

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
