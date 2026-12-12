# `v2-session-actor-owner` 分层诊断：双臂均在 doc-self 配额外，配额 6 再证伪

2026-12-12 · 起点 `17f88b9` · **只诊断 + 一次配额试探（已回滚），`src/` 零 diff**

## 结论先行

两臂均不是路由或词元零交集：

| 臂 | 目标文档在 `doc_path_scores` | doc-self 配额结果 | 目标章节 ADR-002 |
| --- | ---: | --- | ---: |
| A `who owns session state and events` | 第 6（0.136597） | 配额 4 截断；真实管线第 7 位证据为同文件 §3，并非 ADR-002 | 第 74 名（宽证据池） |
| B `which component is the single owner of session state and the event log` | 第 5（0.197371） | 配额 4 截断；真实管线第 5 位证据同样为 §3 | 第 116 名（宽证据池） |

ADR-002 的直调 Python 排名为 A #62、B #86，分数同为 8.6929，`matched_terms=['session','事件']`。标题含“状态/唯一所有者”，正文用“独占”表达所有关系，但查询词 `owns/owner/component/single` 没有字面命中，因此章节层信号弱。目标文件能进入 evidence 是靠同文件 §3 等宽章节，不是 ADR-002 本身。

## 配额 6 试探（已否决）

把 `docs_self_expand_limit` 从 4 试探到 6，足以覆盖 A 第 6、B 第 5 的 doc-self 名次。四模式门禁结果：

```text
refs/snippet: file 19 -> 17，mrr 0.540060 -> 0.521726
legacy-zstd-decode lost file_hit
approval-registry-ttl lost file_hit
```

这与配额 7 试探（`d23e2bb`）完全同型：放宽配额不是单题收益，而是把两道既有命中挤出文件窗。已回滚至 4，复验门禁恢复为 refs 19/20、section 5/10、answer 5/10、mrr 0.540060。

## 定性

- **首次丢失层：文档投递层（doc-self 配额）**，不是路由、索引或零词元交集。
- **章节层另有缺口**：即使文件投递成功，ADR-002 仍排在宽证据池第 74/116 名，无法在 8 条 evidence 内交付；配额放宽只能救文件列，不能救 section/answer 列。
- **处置：不立项。** doc-self 配额 4 是当前零回退水位；6 与 7 均已实测造成两题 file 回退。继续放宽只会扩大损失面。

## 复跑

真实管线读数来自冷语料 `5583019` 的 `run_plan`；直调分数仅用于 ADR-002 的相对名次，不与真实管线分数直接对比。
