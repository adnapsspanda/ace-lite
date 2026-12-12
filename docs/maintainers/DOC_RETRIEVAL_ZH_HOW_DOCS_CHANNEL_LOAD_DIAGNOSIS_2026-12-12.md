# `zh-how-does-docs-channel-load`：不是配额截断，是词元层无交集

2026-12-12 · 起点 `53b4123` 后续 · MANAGER 第 24 轮 · **只诊断，零代码改动**

> 探针：[`probe_zh_how_docs_channel_load.py`](../../artifacts/doc_retrieval_replay/probe_zh_how_docs_channel_load.py)

## 结论先行

| 问 | 实测 |
| --- | --- |
| 路由 | `policy=doc_intent`、`docs_enabled=True`（`docs_weight=1.35`，expand=True/3，self_limit=4），真实管线 `docs.enabled=True reason=ok evidence=8` |
| 词元 | `extract_terms=['docs_channel','docs_channel.py','docs/','workflow','mechanism','overview']` 非空，但为英文脚手架词；与目标文件全部章节词元**零交集** |
| `doc_path_scores` | 目标文件**不在表内（无名次）**；表内 6 项全为 evidence 自身路径 |
| 配额截断？ | **否**（与 `reuse-crate-count [B]` 不同型：那是表内第 7 被 quota=4 截断；本例是根本没进表） |
| 分类 | **RECALL_MISS（TOKEN_GAP）**：目标文件在 evidence、`doc_path_scores`、`candidate_files` 三处皆缺席；直调仅 8 行结果、目标文件 0 节入榜 |

## 证据链（冷语料 5583019，真实 `run_plan`）

- evidence 8 条：`h21-acp-bridge`（mt=overview）、`six-month-optimization-plan`×3、`agents/domain`、`archive/README`、`capability-matrix`、`three-month-plan`（mt 多为 workflow）。无 `directory-conventions.md`。
- `doc_path_scores`：#1 h21-acp-bridge 1.0、#2 six-month-plan 0.991284、#3 domain 0.23679、#4 archive/README 0.157632、#5 capability-matrix 0.131049、#6 three-month-plan 0.112132。目标文件不在。
- 直调章节层（相对口径）：`ranked rows=8`（全部由 `workflow` 单词元撑起），目标文件章节入榜 0。查询中文内容词（文档/通道/加载/章节）在 `extract_terms` 阶段已被脚手架展开吞掉，未进入 tokens。

## 与已关闭项的区分

- `reuse-crate-count [B]`：目标在 `doc_path_scores` 第 7（0.109994），被 self quota=4 截断；试探放宽至 7 致两题丢 file_hit，已否决（`d23e2bb`）。
- 本例：目标连 `doc_path_scores` 都未进入，配额放宽（4→7 或更大）对此题**无效**——没有可放宽的对象。
- 第 21/22 轮 `zh-which-directory` 的双层阻断在此不成立：本例路由已开、词元非空，缺口单一在「脚手架词与目标章节零交集」。

## 处置

只诊断，不修复，不立项扩散。最小下一步候选（需授权、独立验证）：让中文内容词（文档/通道/章节）进入 query tokens 后复测目标文件是否进 evidence；与配额无关。

## 复跑

```powershell
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\probe_zh_how_docs_channel_load.py
```
