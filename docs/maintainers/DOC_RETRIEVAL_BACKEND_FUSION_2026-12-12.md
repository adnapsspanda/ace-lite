# 双后端融合：两个 BM25 后端不一致是真实缺陷，RRF 并集是零回退净收益

2026-12-12 · 起点 `d005293` · 追查 `capability-A`「全池第 2 vs 真实管线缺席」

**真实管线走 FTS5，Python BM25 只是 fallback。两个后端在相同词元上排名实质不同：同一目标章节 Python 第 2、FTS 第 13。单独切任一后端都是拿一题换一题；RRF 并集则零回退地同时保住两端。**

## 1. 触发点：一个无法用注入解释的矛盾

`v2-capability-session-storage` A 措辞：

```text
Python BM25（绕过管线直排）：目标章节第 2，score 23.885
真实管线 inspect evidence  ：目标不在前 8（score 区间 14.27~16.30，8 份不同文档）
```

不是名额问题（重复 = 0），不是投递问题（压根没进 evidence）。

## 2. 逐一证伪了三个候选解释

### H1「中文词在 FTS5 不可搜」—— 排除

```text
FTS MATCH '会话': 5 rows | '存储': 6 rows | '能力': 17 rows
```

unicode61 分词下中文是可搜的。且该查询的命中词已含 `session/storage` 英文词，与中文词无关。

### H2「字段权重不同」—— 排除（且反向）

对齐实验（真实 sections、内存 FTS5、相同查询表达式）：

| 权重 | 目标名次 |
|---|---:|
| W0 生产 `(0.8,1.6,1.2,1.0)` | 13 |
| W1 Python 近似 `(0,3,2,1)` | **22**（更差） |
| W2 中间 `(0,2,1.5,1)` | 20 |
| W3 `(0.3,3,2,1)` | 16 |

把 FTS 权重往 Python TF 靠，名次反而更差。**权重不是原因。**

### H3「归一化压缩」—— 部分成立但不是主因

`normalize_fts5_score` 把 FTS 原始 bm25 变换为 `1/(1+score)`，会压缩差距，但排序本身不变（单调变换）。它解释的是**分数尺度不可比**，不解释**名次不同**。

名次不同源于**两个后端的打分函数本身不同**：Python 端是手写 BM25（TF 按 heading×3 + heading_path×2 + body×1 加权、长度归一、IDF），FTS5 端是 SQLite 内置 BM25（字段权重 + 长度归一，另有 `bm25()` 的默认 IDF 处理）。它们是两个不同的排序器，不是同一公式的两种实现。

## 3. 全局切换实验：拿一题换一题

强制 Python 后端（`_FTS5_AVAILABLE=False` + patch 函数，每臂独立根排除串扰）：

```text
v1 冻结集：18/20 两后端一致，零差异
v2:
  capability-A      file −→命中（rank 6）、section −→命中（rank 1）
  reuse-grade-b     file 命中→丢失
  reuse-forbidden   section −→命中
```

**净 file 不变（5→5），但内部此消彼长。** 选任一后端都会制造新的 `neither`。

`.venv` 时延：两后端同量级（9.3s vs 9.3s，v1 20 题），性能不是选边理由。

## 4. 修复：双后端 RRF 融合

生产路径从「FTS 优先、空才 fallback」改为**两路都跑、按名次 RRF 融合**：

```python
scored = _fuse_ranked_sections(fts_scored, py_scored)  # k=60
backend = f"{backend}+python_bm25"   # 如 mirror_fts5_bm25+python_bm25
```

保留原有回退语义：FTS 异常→Python（`fts5_error:*`）、FTS 空→Python（`fts5_empty_result`）、FTS 不可用→Python（`fts5_unavailable`）。融合只在两路都非空时发生。

### 融合探针先行验证（capability + reuse 两端）

```text
capability-A     py=2  fts=13  fused=4   ✓ 进窗
reuse-grade-b    py=丢失 fts=命中 fused 文档级仍在 top8  ✓ 不丢
reuse-forbidden  py=6  fts=4   fused=3   ✓
tool-flow B      py=12 fts=23  fused 文档级第 2  ✓
```

## 5. 效果（四模式门禁）

| 模式 | file | section | symbol | answer | mrr |
|---|---:|---:|---:|---:|---:|
| refs（融合前） | 18/20 | 4/10 | 2/9 | 4/10 | 0.466726 |
| refs（融合后） | 18/20 | 4/10 | 2/9 | 4/10 | **0.483393** |
| para layers | both=2 a_only=3 b_only=4 **neither=3→2** | | | | |

**零已命中项丢失，mrr +0.0167，`para_neither` 4→3→2（本轮第二步）。**

对应地，`v2-capability-session-storage` A 从 `RECALL_MISS` 变为命中——它在融合榜上第 4，真实管线证据窗（8 条）现在能容纳它。

全量 **2989 passed**，上限 7/7 复现。基线已更新到新水位（mrr 0.483393、neither=2）。

## 6. 测试改动

- 4 处 backend 字符串断言从精确值改为集合成员（含融合值）——行为变化是预期的：后端标识现在会带 `+python_bm25` 后缀。
- 融合本身的行为由门禁的 para 分层变化守护（neither 3→2 是独立于断言的量）。

## 7. 仍未解决（本轮不碰）

- `RECALL_MISS` 剩余：`v2-dependency-direction`（全池锚点第 26）、`reuse-crate-count`（第 100）、`zh-dir`（零词元）等——属词元/语义层，非后端问题。
- 融合代价：每查询多跑一路 Python BM25（实测同量级）。

## 8. 交付物

- [probe_fts5_divergence.py](../../artifacts/doc_retrieval_replay/probe_fts5_divergence.py)：三假设排除
- [debug_fts_weights.py](../../artifacts/doc_retrieval_replay/debug_fts_weights.py)：权重对齐证伪
- [probe_python_backend.py](../../artifacts/doc_retrieval_replay/probe_python_backend.py)：全局切换得失矩阵
- [probe_backend_fusion.py](../../artifacts/doc_retrieval_replay/probe_backend_fusion.py)：RRF 并集先行验证
- 生产改动：`src/ace_lite/index_stage/docs_channel.py`（融合分支 + `_fuse_ranked_sections`）
