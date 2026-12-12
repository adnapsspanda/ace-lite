# `zh-how-does-docs-channel-load` 第 30 轮：FTS 中文零命中验证

2026-12-12 · MANAGER 第 30 轮 · **只诊断，零代码改动**（lead 正在做窄修复并以四门裁决）

> 探针：[`probe_zh_how_threebackends.py`](../../artifacts/doc_retrieval_replay/probe_zh_how_threebackends.py)

## 结论

**首次丢失层是 FTS 词元层（镜像分词），不是路由、不是配额、不是 chunk 选入。** 与 lead 独立判断一致，无读数差异需指出（词元与命中数见下）。

## 证据

### 1. 词元链已含中文内容词（与第 24 轮不同）

```text
extract_terms = ['docs_channel','docs_channel.py','docs/','workflow','mechanism','overview',
  '文档','档通','通道','道如','如何','何加','加载','载章','章节','文档通道如何加载章节']
query_tokens  = 同上（16 个；文档/通道/加载/章节 均为 True）
```

第 24 轮时 extract 只有英文脚手架词；第 22 轮 CJK 兜底后中文 bigram 已进入词元链。**词元层不再是缺口。**

### 2. 三路名次（SECTION 池 1825；只比名次，不比分数）

| 路 | 目标文件最佳名次 | 说明 |
| --- | ---: | --- |
| Python BM25（直调） | **47** | 223 行中第 47，仅靠 `文档` bigram（`0. 本文档的地位`，4.68） |
| FTS5 mirror（直调） | **无（61 行中缺席）** | 无任何目标文件章节入榜 |
| 融合（同助手 `_fuse_ranked_sections`） | 87 | FTS 缺席时融合不升反降 |
| 真实管线 `run_plan` | 不在 evidence/candidates | backend=`mirror_fts5_bm25+python_bm25`，`doc_path_scores` 无目标 |

### 3. FTS 镜像 schema 与命中数（决定性证据）

```sql
CREATE VIRTUAL TABLE docs_fts USING fts5(path, heading, heading_path, body, ...)
-- 未指定 tokenize -> 默认 unicode61；存入原文（连续汉字串不切分）
```

目标文件存储样本：标题 `DSH Rust 目录规范`、正文 `本文档把 worktree 计划里的…每个目录归谁…`（原文直存）。

`MATCH '"词"'` 命中数（语料总数 / 目标文件）：

| 词 | 语料 | 目标文件 |
| --- | ---: | ---: |
| 文档 | 11 | **0** |
| 通道 | 3 | **0** |
| 加载 | 4 | **0** |
| 章节 | 0 | **0** |
| 文档通道如何加载章节 | 0 | **0** |

对照：`workflow` 语料 38、`overview` 1（英文词正常命中）。语料侧 `文档` 有 11 处命中是因那些位置该词被标点/空格隔成独立 token；目标文件中的 `文档` 嵌在 `本文档` 等连续串内，unicode61 整段成词，短语查询无法子串命中——与 lead 判断（镜像存原文 + unicode61 整段词元 vs 查询 bigram）逐项吻合。

## 定性

- Python 侧靠 bigram 尚能把目标送到第 47 名；FTS 侧因分词粒度完全失联，融合后被稀释到 87 名并最终出局。
- **首次丢失层：FTS 镜像词元层。** 不是章节排序（Python 已证明有信号）、不是 chunk 选入（目标章节在池中）、不是 doc-self 配额（目标未进 `doc_path_scores` 的原因是根本没进融合 evidence）。

## 窄切点（仅记录，不实施）

lead 在途方案「FTS 索引文本 bigram 展开」与上述机理对症。判别实验与否决条件以 lead 的四门裁决为准；本轮若要预设否决条件：FTS 侧目标文件对 `文档/通道/加载` 的 MATCH 必须由 0 变为 >0，且四门零回退（含 mrr 不降），方可合入。本轮不改代码。

## 复跑

```powershell
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\probe_zh_how_threebackends.py
```
