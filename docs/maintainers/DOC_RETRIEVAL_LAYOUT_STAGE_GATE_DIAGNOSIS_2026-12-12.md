# `layout-stage-gate` 分层诊断：初始词法分低，非索引缺失、非通道关闭

2026-12-12 · MANAGER 第 27 轮 · **只诊断，零代码改动**

> 探针：[`probe_layout_stage_gate.py`](../../artifacts/doc_retrieval_replay/probe_layout_stage_gate.py)
> 真值：`docs/` 外脚本题，目标文件 `scripts/check-layout.ps1`（`cases_frozen.py` 只断言 file）

## 三策略名次（真实 `run_plan`，冷语料 5583019）

| 策略（请求） | 解析策略 | top_k=8 名次 | 宽池名次（top_k=400） | 目标分 | 第 8 名分 | 差距 |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| auto | `doc_intent` | 不在 | **141 / 367** | 7.5 | 19.7 | +12.2（需翻倍还多） |
| doc_intent（强制） | `doc_intent` | 不在 | **295 / 367** | 7.5 | 17.7 | +10.2 |
| general | `general` | 不在 | **291 / 365** | 7.5 | 16.5 | +9.0 |

- 目标行三策略一致：`score=7.5`，`score_breakdown={path 4.5, symbol 2.0, import 0.0, content 1.0, depth 0.0}`，`symbol_count=64`；`why=signals:path,symbol,lexical`。
- `candidate_files` 总池：auto/doc_intent 367，general 365（差 2 为 docs 展开席位）；`file_count=612`。
- `prior_applied`（auto/doc_intent 宽池）：`docs_enabled=true`、`docs_expand_limit=3`、`docs_self_injected=2`、`docs_self_promoted=2`、`boosted=9~10`、`tests_penalized=161`（auto）/`0`（doc_intent 强制）——策略来源不同（auto 的 tests 惩罚生效），但**目标名次与分数不变（7.5）**，说明目标行未被 priors 抬升也未被压后。
- general 下 `docs_enabled=false`、priors 全零，目标仍是 7.5——**目标的初始词法分在无通道时已是 7.5**，通道/ priors 不是瓶颈。

## 首次丢失层

**初始词法排序层（hybrid_re2 融合前的候选分）**：目标的 path(4.5)+symbol(2.0)+content(1.0)=7.5，对比第 8 名 16.5–19.7、第 1 名 22–24。不是 docs 挤压（general 无 docs 时仍第 291 名），不是 priors 压后（priors 未触及目标行），不是索引缺失（64 symbols 已索引、宽池可定位）。属 **RANK_GAP**，与 lead 宽池 141 的背景读数一致（auto 宽池 141）。

注：强制 `doc_intent` 宽池名次更差（295 vs auto 141）且第 8 名分不同，说明强制策略改变了全体候选结构，但目标 7.5 不变——排名差距来自他人被展开席位抬升，而非目标被压。

## 是否值得立项

**不建议按「窄口径单点」立项。** 目标分需从 7.5 升至 >16.5（+120%）才能进前八，任何单变量（配额、权重微调）都不足以跨越此量级，且第 26 轮已证伪 doc-self 配额放宽（致两题丢 file_hit）。此题与语义鸿沟同源：查询的判别词 `script/enforces/allowed/stage` 在 PowerShell 脚本正文中的词面信号弱（content 仅 1.0），而 Rust 代码文件在 path/symbol 上系统性占优。

若仍要推进，须先做独立判别实验并预设否决条件（例如：只对 `scripts/*.ps1` 的 path 信号做消融，预期副作用为所有脚本类查询的 precision 漂移，需四门全测）——本轮不实施。

## 复跑

```powershell
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\probe_layout_stage_gate.py
```
