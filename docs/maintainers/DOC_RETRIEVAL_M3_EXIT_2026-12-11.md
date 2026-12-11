# M3 出口：中文分词与概念映射已落地，路由按 D2 回滚

2026-12-11 · 起点 `1eacacf` · 依据 [六个月规划](DOC_RETRIEVAL_SIX_MONTH_PLAN_2026-12-11.md) M3 与 [M2 出口](DOC_RETRIEVAL_M2_EXIT_2026-12-11.md)

**M3 主体（WS-B 落地）完成并合入；WS-C（路由）按 D2 硬门回滚。** 全量 **2931 passed / 5 skipped / 0 failed**。

## 1. 合入的三处生产改动

| 文件 | 改动 |
| --- | --- |
| `docs_channel_loading.py` | `token_counts` 增加 CJK bigram + 整段；新增 `cjk_tokens()` |
| `docs_concept_map.py`（新） | 版本化概念映射，每条带 provenance，`expand_query_terms()` |
| `docs_channel.py` | 查询词先经映射扩展再分词；缓存 schema v1→**v2**；payload 带 `concept_mapping_version` |
| `runtime_bootstrap.py` | 映射版本进候选缓存键 |

共 54 行新增。`docs-sections-cache-v1` 的旧缓存中中文章节 token 为空，schema 提升强制其重建——这条是 M3 一开始踩到的：未提 schema 时 `cache_hit=True, layer=disk`，中文 token 根本没进索引。

## 2. 效果（全池排序，生产路径）

| 题 | M3 前 | M3 后 | 首次丢失 |
| --- | ---: | ---: | --- |
| `doc-dependency-direction` | 321 | **2** | **delivered** |
| `doc-stage-gate` | 缺席 | **15** | evidence_window |
| `doc-lib-rs-rules` | 11 | **3** | delivered |
| `core-crate-naming`（对照） | 7 | 7 | delivered |
| `doc-crate-inventory` | 41 | 41 | evidence_window（WS-D） |

公开入口（20 题，refs，冷语料）：

| 列 | M3 前 | M3 后 |
| --- | ---: | ---: |
| file | 14/20 | **15/20** |
| section | 2/10 | 2/10 |
| symbol | 2/9 | 2/9 |
| answer | 2/10 | 2/10 |
| mrr@8 | 0.340476 | **0.352976** |

新命中：`mixed-layout-gate-and-script`（文件第 3）。无任何已命中项丢失。

## 3. 一处探针错误，必须记录

M3 首次跑 `t03_docs_recall_probe.py` 时，`doc-stage-gate` 仍显示 `never_ranked`，与 M2 实验的 rank 3 矛盾。原因是**探针没有走概念扩展**：它直接调 `_rank_sections` 并只传 `extract_terms` 的结果，而生产路径在分词前先扩展。探针修正后得 rank 15。

教训与 T-03 那次同类：**探针必须走与生产相同的代码路径**，否则测的是另一条路径。已在探针里写明并镜像生产调用。

## 4. WS-C 路由：按 D2 硬门回滚

按规划 M3.2 重新落地规范性谓词，路由层测试全绿（15 项既有测试通过），但公开入口触发 D2 硬门：

| | 无谓词 | +谓词 |
| --- | ---: | ---: |
| file | **15/20** | **14/20** |
| mrr@8 | 0.352976 | 0.344643 |

**`doc-stage-gate` 掉出前八**，与 T-02 那次 14→13 同一形状。诊断：

```text
auto         -> doc_intent 路由生效，但目标文档不在前八
doc_intent   -> 目标文档第 8 名（恰在窗口边缘）
```

即开启文档通道后，目标文档在**同池竞争**中被挤到第 8，而 auto 路径的其他候选又把它挤出去。这不是确定性回归，是边界不稳定。

**按 D2 明文规则「任一题文件掉出前八即回滚」执行 `git checkout`，谓词未合入。**

## 5. D4 守卫：验证会真红

`tests/unit/test_docs_concept_map.py` 18 项，含硬编码题面扫描。**关键**：第一版守卫读模块导入时的 `CONCEPT_MAP` 快照，实测**注入违例后仍通过**——是个空测。改为直接读源文件文本后才有效：

```text
注入 "which directory is allowed to exist at each stage" 后 → 守卫变红，明确指出命中文档
移除后 → 恢复绿
```

守卫还拒绝 `-` 形式的 case-id 式 source，以及多词 source（那等于把短语答案塞进映射）。

## 6. 出口门核对

| 门 | 结果 |
| --- | --- |
| `doc-lib-rs-rules` 默认 auto 下文件进前八且章节命中 | ❌ 未达成——路由回滚，该题仍走 general。此为 WS-C 未落地所致，非 WS-B 失败 |
| 其余题零回归 | ✅ 无已命中项丢失，file 反而 +1 |
| 中文分词生效 | ✅ 1033 个空 token 章节已可匹配，`tf(阶段)=5.0` |
| 映射版本进缓存键 | ✅ 已进，且 schema 提升强制重建旧缓存 |
| D4 守卫生效 | ✅ 已用注入验证会红 |

M3.1（`doc-lib-rs-rules` 默认 auto 命中）**未通过**，按规划「达不到则顺延」处理：WS-C 不结案，M4 继续。

## 7. 给 M4 的输入

1. **WS-B 主体已合入**，`doc-dependency-direction` 已送达、`doc-stage-gate` 从缺席到第 15。剩下 7 名差距属排序质量（WS-D）而非召回。
2. **WS-C 的路由必须在 WS-D 之后再试**：本次证据表明文档文件已经能进窗口（第 8），再多一个候选就会把它挤掉——先做 WS-D 提升文档排序质量，路由才有余量。
3. `doc-crate-inventory` 41 名不变，WS-D 的第一优先。
4. 符号 2/9 未动（M4 后半 WS-E 词元边界）。

## 8. 状态

- `src/` 改动：4 文件 54 行（+1 新文件）
- 新增测试：18 项（`tests/unit/test_docs_concept_map.py`）
- 全量：2931 passed / 5 skipped / 0 failed
- 路由谓词：已回滚，工作树无残留
