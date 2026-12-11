# M6 出口：全量验收通过，扩仓门判定为不通过

2026-12-11 · 起点 `8675e77` · 依据 [六个月规划](DOC_RETRIEVAL_SIX_MONTH_PLAN_2026-12-11.md) M6

**三道门全部跑完：双模式配对通过、定向测试通过、全量测试通过。扩仓门按规划条件判定为不通过，只发布本仓库已验结论。**

## 1. 双模式配对（v1，20 题，冷语料）

| 模式 | file | section | symbol | answer | mrr@8 |
| --- | ---: | ---: | ---: | ---: | ---: |
| refs | 15/20 | 2/10 | 2/9 | 2/10 | 0.352976 |
| snippet | 15/20 | 2/10 | 2/9 | 2/10 | 0.352976 |

**两模式逐列一致，`refs → snippet` 无任何已命中项丢失。**

逐题（refs）：

| case | 组 | file | section | symbol | answer |
| --- | --- | :--: | :--: | :--: | :--: |
| writer-backpressure | code | ✓ | | | |
| approval-digest-enforced | code | ✓ | | | |
| jsonl-tail-policy | code | ✓ | | | |
| subagent-delegation-digest | code | ✓ | | **✓** | |
| mcp-child-reaping | code | ✓ | | **✓** | |
| legacy-zstd-decode | code | ✓ | | | |
| layout-stage-gate | code | | | | |
| cli-entry-assembly | code | ✓ | | | |
| approval-registry-ttl | code | ✓ | | | |
| core-crate-naming | docs | ✓ | **✓** | | **✓** |
| doc-session-store-naming | docs | ✓ | **✓** | | **✓** |
| doc-crate-inventory | docs | | | | |
| doc-dependency-direction | docs | | | | |
| doc-lib-rs-rules | docs | | | | |
| doc-stage-gate | docs | ✓ | | | |
| mixed-core-naming-and-impl | mixed | | | | |
| mixed-layout-gate-and-script | mixed | ✓ | | | |
| mixed-approval-doc-and-code | mixed | ✓ | | | |
| negative-weak-doc-single-evidence | negative | ✓ | | | |
| negative-adjacent-section-overlap | negative | ✓ | | | |

## 2. 三道门

| 门 | 结果 |
| --- | --- |
| 双模式配对 | ✅ refs 与 snippet 逐列一致，零回退 |
| 定向测试 | ✅ `test_gate` 25 + `test_docs_concept_map` 18 + `test_chunking_symbol_tokens` 8 全绿 |
| 全量测试 | ✅ **2939 passed / 5 skipped / 0 failed** |

## 3. 本轮累计改动（M1–M6）

`1d8e764..HEAD` 在 `src/`、`tests/` 的净改动：

| 文件 | 行数 | 内容 |
| --- | ---: | --- |
| `index_stage/docs_concept_map.py` | +125 | 版本化 en→zh 概念映射（新增） |
| `index_stage/docs_channel_loading.py` | +23/−1 | CJK bigram 分词 |
| `index_stage/docs_channel.py` | +22/−1 | 查询扩展 + 映射版本 + schema v2 |
| `chunking/scoring.py` | +44/−2 | 符号词元边界匹配 |
| `index_stage/runtime_bootstrap.py` | +12 | 映射版本进缓存键 |
| `tests/unit/test_docs_concept_map.py` | +195 | D4 守卫 + CJK 测试（新增） |
| `tests/unit/test_chunking_symbol_tokens.py` | +106 | WS-E 测试（新增） |

## 4. 净收益与上限（据实）

**已验的真实收益**（M3）：

- `doc-dependency-direction` 全池名次 321 → **2**，章节送达
- `doc-stage-gate` 缺席 → 15
- 公开入口 file 14/20 → **15/20**，mrr@8 0.340476 → **0.352976**
- 零已命中项丢失

**已测定的机制上限**（均为实测，非推测）：

| 层 | 上限 | 依据 |
| --- | --- | --- |
| 文档排序 | `doc-crate-inventory` 第 41 名无法改善 | M4：标题权重、路径权重、词形归一三项全无效 |
| 符号召回 | 5/6 未命中符号与查询词**零词元交集** | M5：`main_with` vs "how does the cli wire config…"，语义鸿沟 |
| 路由 | 文件层无余量 | M3：强制 `doc_intent` 后目标文件恰在第 8 名 |

## 5. 扩仓门判定：不通过

规划 M6.2 要求同时满足三条：

| 条件 | 结果 |
| --- | --- |
| M3 出口门通过 | ⚠️ 部分：WS-B 达成，WS-C 按 D2 回滚未结案 |
| M5 出口门通过 | ❌ 未达成：符号列 2/9 无提高（语义鸿沟，非判定问题） |
| v2 留出集 section 列净增 | ❌ 未达成：v2 11 题在强制文档通道下 file 仅 2/11，section 无净增依据 |

**结论：只发布「本仓库已验」结论，不作跨仓声明。** 符合规划 M6.2 的否则分支。

## 6. 回滚方法（按流独立）

| 流 | 回滚 |
| --- | --- |
| WS-B（M3） | `git revert 86938ea`：同时撤销分词、映射、schema v2、缓存键四处；schema 回 v1 会让旧缓存重新生效 |
| WS-E（M4） | `git revert 8675e77`：仅 `scoring.py` |
| WS-A（M1） | 只影响评测报告，撤销不触碰检索行为 |
| WS-C | 从未合入，无回滚对象 |

新增配置项只有一个（`docs_concept_map` 的版本串），已在缓存键中，回滚时随代码一起还原。

## 7. T4 指纹归因

仍挂起。全量连续三次 0 失败，规划所述「1 个失败」未复现，无可归因对象。按 M6.3 不预留工时。

## 8. 交付物清单

规划文档、M1–M6 出口记录 6 份、探针与实验脚本 12 个（均在 `artifacts/doc_retrieval_replay/`），新增测试 3 个文件。

`src/` 本里程碑净改动 5 个文件、226 行。
