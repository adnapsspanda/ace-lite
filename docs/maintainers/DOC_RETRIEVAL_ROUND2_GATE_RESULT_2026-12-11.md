# 章节检索下一轮：卡 A 完成与卡 B 配对结果

2026-12-11 · 承接 [DOC_RETRIEVAL_NEXT_GATE_2026-12-11.md](./DOC_RETRIEVAL_NEXT_GATE_2026-12-11.md)

本轮先修验收口径，再修摘录，最后用冻结题集做 λ=0 / λ=2.2 配对回放。λ 仍为 **2.2**。

## 卡 A · 验收口径（已完成）

原探针只按目标**路径**判定，返回同文件的错误章节 §2.2 也报 `target_chunk_hit=True`。新口径 [gate.py](../../artifacts/doc_retrieval_replay/gate.py) 把判定拆成四列，每列独立定义：

| 列 | 定义 |
| --- | --- |
| `file_hit@8` | 目标路径在前八 |
| `section_hit@K` | 标题锚点命中**且**返回区间覆盖该章节区间 |
| `symbol_hit@K` | 目标路径下的符号名命中 |
| `answer_visible` | 该章节**可读正文**包含全部必需事实锚点 |

未命中记倒数排名 **0**（不是 1/99）。只有题目声明过的列参与 `pass`，所以纯代码题不会因为没有章节而被判失败——这条是测试抓出来的设计缺陷。

红绿行为已用测试钉住（`test_gate.py`，15 项）：错误兄弟章节、整篇父区间、同名异路径、只有标题的正文、缺一个事实的正文，全部跑红；正确粒度跑绿。

## 卡 A · 正文缺口（已修复）

**复现**：默认 `refs` 正确定位 §1.1（26–49 行，730 字符，两事实齐全）。显式 `chunk_disclosure="snippet"` 后该章排最终第 2，但摘录只有 547 字符，含 `sysroot`、**不含 `dsh-core`**。

**根因**：§1.1 是 24 行，默认预算 18 行，而 `_extract_snippet` 永远取**头部** 18 行，正好截在第 43 行——`dsh-core` 在第 44 行。该节全文只有 730 字符，远低于 1200 字符上限，**字符预算本来够用**。

**修复**：不改任何上限，只改"取哪一段"——在同一行数预算内选**覆盖查询词最多**的窗口。查询词从 query 提取，不依赖这道题。

| | 修复前 | 修复后 |
| --- | --- | --- |
| snippet 字符数 | 547 | 583 |
| 含 sysroot | 是 | 是 |
| 含 dsh-core | **否** | **是** |
| 正文答全 | 否 | **是** |

章节已能容纳全文、或不传查询词时，行为与旧版逐字节一致（有测试钉住）。

**过程中两个坑**（都已写进测试）：
1. 第一版无效——`section_last_line` 在预算截断**之后**才读，窗口只能在已截断区间内滑动，永远够不到第 44 行。
2. `chunk_disclosure` 在缓存键里，但 `snippet_max_lines` / `snippet_max_chars` **不在**。改限值却拿到旧摘录，让修复看起来完全没生效。已补进键。

## 卡 A · 重叠回退（已修复）

原实现下，与章节**只重叠一行**的 chunk（49–70）和**整篇父区间**（1–432）都能拿满 `+2.2`，且都记为 `covered`，回放无法区分。

现在按覆盖率折算，并分开报告原因：

| chunk 区间 | 覆盖 | 得分 | 原因 |
| --- | ---: | ---: | --- |
| 26–49（严格包含） | 1.000 | 2.200 | `covered` |
| 26–26（在内部） | 1.000 | 2.200 | `covered` |
| 49–70（一行交叠） | 0.045 | **0.100** | `partial_overlap` |
| 40–70 | 0.323 | 0.710 | `partial_overlap` |
| 1–432（整篇父区间） | 0.056 | **0.122** | `partial_overlap` |
| 50–70（不相交） | — | 0.000 | `no_covering_section` |

严格覆盖路径不变，所以 §1.1 仍是 **rank 11 / 11.884286**，预选末位 11.038125。

## 卡 B · 冻结题集与配对回放

题集 [cases_frozen.py](../../artifacts/doc_retrieval_replay/cases_frozen.py)，**跑分前冻结**，共 20 题四组：9 道代码题（补了符号真值）、6 道新文档题（3 份以上文档）、3 道混合题、2 道困难负例（弱相关文档单条证据、邻章重叠）。所有章节真值都用实际标题逐个核对过锚点。

每臂独立冷语料、独立缓存，只切换权重。

**refs 模式**

| 组 | 章节命中 | 正文答全 | 文件 | 符号 | 回归 |
| --- | --- | --- | --- | --- | --- |
| code | 0 → 0 | 0 → 0 | 8 → 8 | 3 → 3 | 无 |
| docs | 1 → **2** | 0 → 0 | 3 → 3 | 6 → 6 | 无 |
| mixed | 0 → 0 | 0 → 0 | 1 → 1 | 2 → 2 | 无 |
| negative | 0 → 0 | 0 → 0 | 2 → 2 | 2 → 2 | 无 |

**snippet 模式**

| 组 | 章节命中 | 正文答全 | 文件 | 符号 | 回归 |
| --- | --- | --- | --- | --- | --- |
| code | 0 → 0 | 0 → 0 | 8 → 8 | 2 → 2 | 无 |
| docs | 1 → **2** | 1 → **2** | 3 → 3 | 6 → 6 | 无 |
| mixed | 0 → 0 | 0 → 0 | 1 → 1 | 2 → 2 | 无 |
| negative | 0 → 0 | 0 → 0 | 2 → 2 | 2 → 2 | 无 |

`core-crate-naming` 在 refs 下的二次读取由 False 转 **True**；snippet 下正文由残缺转 **答全**。这是本轮唯一被权重改变行为的题，且方向正确。

## 决策

按任务单决策表：**新文档题章节命中净增、原题仍中、正文覆盖通过、代码符号与混合题两类均无已命中项丢失、冷热一致 → 保留当前权重在已验策略中的设置。**

不扩仓：样本只有 20 题，且 docs 组 6 题里只有 2 题命中章节，分母太小，不足以做跨仓库声明。

**已知限制**（据实记录，未粉饰）：
- docs 组仍有 4 题章节未命中，其中 3 题文件本身也不在前八（`doc-crate-inventory`、`doc-dependency-direction`、`doc-lib-rs-rules`）。这是**文件级**检索问题，不是章节加分能解决的，与 `layout-stage-gate` 同类。
- 代码题 refs 模式符号命中 3/9、snippet 模式 2/9，说明这些题大多命中文件但未返回准确符号。这是独立缺口，本轮未动。
- 混合题 3 题全部只有 1 个文件命中，章节 0 命中。这些真值是我按"需要同时给规范与实现"命名的，未经历史验证，属于新题。

## 复跑

```powershell
$base = <临时目录>; git -C D:\Dev\dsh-rust archive -o $base\c.zip 5583019fc913689cfbbca9717e358d2745ca1b2c
Expand-Archive -LiteralPath $base\c.zip -DestinationPath $base\a
Expand-Archive -LiteralPath $base\c.zip -DestinationPath $base\b
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\paired_replay.py $base\a $base\b $base\paired.json
$env:GATE_DISCLOSURE='snippet'; <同上重跑>
```

两臂必须用独立语料副本或独立缓存目录，否则第二次读到第一次的候选载荷。

## 测试

- 定向：`test_gate.py` 15 项、`test_chunking_snippet_window.py` 9 项、`test_index_candidate_cache_key_snippet.py` 5 项、`test_chunking_section_evidence.py` 11 项
- 全量：**2908 passed, 5 skipped, 0 failed**

`test_refs_lazy_materialization_beats_snippet_path_for_top_level_symbols` 曾在全量并发下偶发失败一次（speedup 0.979 vs 阈值 1.0）。单独复跑 8 次全绿（0.50–0.51s，抖动 < 3%），改动前后同样稳定，判定为负载相关抖动而非回归。
