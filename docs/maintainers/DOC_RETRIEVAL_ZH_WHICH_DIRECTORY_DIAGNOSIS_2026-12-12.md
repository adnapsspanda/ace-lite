# `zh-which-directory-each-stage`：双层阻断诊断

2026-12-12 · 起点 `53b4123` · MANAGER 第 21 轮 · **只诊断，零代码改动**

> 探针：[`probe_zh_which_directory.py`](../../artifacts/doc_retrieval_replay/probe_zh_which_directory.py)
> 真相来源：`cases_zh.py`（本例只断言 file=`docs/directory-conventions.md`，`sections=()`，自然锚点为 `7. 阶段门`，line 317-354）

## 0. 结论先行（双层，需分开修）

| 层 | 证据 | 结论 |
| --- | --- | --- |
| **路由层** `ROUTING_GAP` | `policy=general`、`docs_enabled=False`、`reason=policy_disabled`；`QueryFlags.code_intent=True`，触发词仅 `目录`（逐词实测） | 通道在分词前即被守卫关闭 |
| **词元层** `TOKEN_GAP`（主） | `extract_terms=[]`、`expanded=[]`、`query_tokens=[]`；强开 doc_intent 后 `ranked rows=0`、目标不在任何行 | 即使强开通道也无证据可排，**缺口不在分数，在零词元** |

**归类：TOKEN_GAP 为主、ROUTING_GAP 为辅。** 两层任修一层都无效：只开路由 → `empty_query_terms` 零证据；只补词元 → 路由仍关。

## 1. 路由层（L2 机制实测）

`resolve_retrieval_policy(query=…)` 输出 `name='general'`、`docs_enabled=False`。

守卫链（`index_stage/policy.py:655-661`）：`doc_intent` 需要 `(strong_doc_markers or doc_sync or has_req_id) and not code_intent and not is_definition_lookup and not has_bugfix_markers`。

逐词实测 `QueryFlags.from_query`：

| 输入 | code_intent | doc_sync |
| --- | --- | --- |
| `目录` | **True** | False |
| `每个`/`阶段`/`哪些`/`被`/`允许`/`存在` | False | `阶段`→True |
| 整句 | **True** | False |

触发词定位：`plan_quick_strategies_shared.py:168` 的 `QUERY_CODE_INTENT_MARKERS` 含 `"目录"`（整串子串匹配，`marker in lowered`）。查询虽含强文档标记 `哪些`（`policy.py:624`）与 `阶段→doc_sync`，但被 `and not code_intent` 一票否决。`is_definition_lookup`/bugfix 不触发（无 `在哪/定义+类/函数` 组合，无报错词）。

> 附带事实：`policy.py:620` 注释已记载同族历史缺陷（`哪些目录被允许` 曾落 `general`），本例是同一形状复现——`哪些` 已补进强标记表，但 `目录` 的代码意图否决使补表不生效。

## 2. 词元层（L1/L3 实测）

- 真实管线（auto）：`docs.enabled=False`、`evidence=0`、`section_pool_size=0`、`candidate_files=[]`。
- `extract_terms('每个阶段哪些目录被允许存在') = []`；概念扩展无命中；`_build_query_tokens = []`。
- 强开通道（L3，直调 `_rank_sections` 仅作存在性核对）：`ranked rows=0`，目标 `7. 阶段门` **不在任何行**——不是名次靠后，是根本无词元可排。与 lead 复测一致（`reason=empty_query_terms, backend=none, evidence=0`，口径为真实管线）。

注意：`每个/阶段/哪些/目录/允许/存在` 均**不在** `_STOPWORDS` 中，故零词元不是停用词过滤，而是中文查询未被切成可索引词元（与既有探针 `probe_zh_extract_terms.py`、`probe_zh_cjk_terms_arm.py` 记录一致：该查询输出 `[]`）。

## 3. 与既有归档的关系

- 本例与第 18/19/20 轮（英文查询、通道已开、章节排序竞争）**不同层**：本例通道未开 + 词元为空，两道门串联。
- 与 KNOWN_CEILINGS 4.2 三方死结**部分同源**（`code_intent` 路由守卫误关文档题），但死结的另一半（放宽 prior 暴露误判）在此不适用——本例的文档先验信号（`哪些`）真实存在，是被 `目录` 单词否决。
- frozen 集无中文题（`cases_zh.py` 头注），故任何门禁此前都看不见此缺陷；`zh` 组当前 3/5。

## 4. 最小可验证下一步候选（不实施，需授权）

按「先独立验证、再谈合入」排序，每步仍需三门串行裁决：

1. **词元层探针（优先）**：只让该查询产出非空 CJK 词元（如 `阶段/目录/允许/存在`），在临时副本验证强开后 `7. 阶段门` 能否进 evidence 前 8。判据：词元非空 + 目标进前 8。不碰路由。
2. **路由层探针**：临时从 `QUERY_CODE_INTENT_MARKERS` 中程移除 `目录`（或加 `哪些…目录…被允许` 的文档上下文例外），只看路由翻转到 `doc_intent` 与否。不与第 1 步同轮合并（避免不可归因）。
3. 两步独立验证都通过后，才允许讨论合入顺序与四判据（目标进前八 + 零已命中丢失 + ceilings 不退化 + mrr 不降）。

## 5. 门禁（串行，CHARTER §3.0；结果见 PROGRESS 第 21 轮）

本轮零代码改动（`src/`、`tests/` 零 diff）。

## 6. 复跑

```powershell
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\probe_zh_which_directory.py
```
