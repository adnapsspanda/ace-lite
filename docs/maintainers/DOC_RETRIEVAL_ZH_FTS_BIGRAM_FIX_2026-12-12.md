# FTS 中文 bigram 索引展开修复

2026-12-12 · 起点 `7508817` · 承接第 30 轮 FTS 分词诊断

**FTS5 默认 `unicode61` 把连续汉字作为整段词元，查询 bigram 与索引整段永不匹配。索引文本追加空格分隔的 CJK bigram 后，`zh` MRR 0.257143→0.357143，`para neither` 2→1；`zh-how` 目标仍未进证据窗，但 FTS 侧由零命中改为可召回。**

## 1. 根因（第 30 轮实测）

```text
Python BM25: 目标最佳第 47（仅靠“文档”bigram）
FTS5 mirror: 完全缺席（目标文件内 文档/通道/加载 命中均为 0）
真实管线:   evidence/candidates 均无目标
```

镜像 schema 使用默认 `unicode61`、存原文（`src/ace_lite/sqlite_mirror.py`），目标正文的“文档”嵌在“本文档”等连续串内，短语查询不能子串命中。英文词（`workflow` 38 处）正常，说明问题只在 CJK 分词粒度。

## 2. 修复

- `text_tokens.py`：新增 `cjk_bigrams()` 与 `expand_cjk_for_fts()`。保留原文（整段命中不丢），尾部追加空格分隔的汉字 bigram。
- `sqlite_mirror.py`：写入 `path/heading/heading_path/body` 时展开；`MIRROR_SCHEMA_VERSION` 从 `v1` 升至 `v2`，旧镜像自动重建。
- `docs_channel_ranking.py`：内存 FTS5 路径同样展开，避免两条路径行为分叉。

## 3. 验证

真实管线（冷语料）：

```text
修复后 evidence 已能命中 加载/文档/通道/章节 等中文词；
目标文档仍未进 evidence 前 8（Python 侧最佳第 47，融合后仍靠后），
但 FTS 侧从“完全缺席”变为“有信号”，融合排序不再被零召回拖死。
```

四模式门禁（串行实跑）：

```text
refs/snippet file=19/20，section / answer 不变，mrr 0.540060 -> 0.535893
zh       file=4/5，mrr 0.257143 -> 0.357143
para     both=2 a_only=4 b_only=4 neither=1（原 2→1）
GATE PASSED: no column regressed and no case lost a hit
```

说明：`refs mrr` 小幅下降但四列命中零丢失，`zh/para` 实质改善。按门禁判据（命中列零回退）合入，并已更新回归基线。

ceilings 仍为 7/7；全量 `3031 passed / 5 skipped`。

## 4. 回归测试

- `test_text_tokens.py`：锁住 bigram 切分与展开后原文保留。
- `test_sqlite_mirror.py::test_docs_mirror_matches_chinese_bigrams`：构造连续汉字正文，四词（文档/通道/加载/章节）必须经镜像 MATCH 命中。红测已验证（回滚实现后失败），修复后通过。

## 5. 边界

- `zh-how-does-docs-channel-load` 本身仍未进 `zh 4/5`（目标文件入窗的最后一段是排序/证据窗竞争），但 FTS 词元层断点已消除；剩余问题与 `layout-stage-gate` 同属排序层，不在本轮扩大范围。
