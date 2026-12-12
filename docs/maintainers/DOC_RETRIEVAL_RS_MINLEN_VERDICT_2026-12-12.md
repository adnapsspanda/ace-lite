# 放宽查询侧 `min_len` 的净影响：四次门禁裁决

2026-12-12 · 起点 `09465e4` · MANAGER 第 15 轮 · **结论：改动已回滚，不保留**

## 0. 结论先行

lead 指定的改动是「把 `terms.py:765` 的 `min_len=3` 改成 2」。**这一行不是切断 `rs` 的那一行，改它等于没改。**

| 检验 | 结果 |
| --- | --- |
| 改后 24 道查询的 `extract_terms` 输出是否变化 | **0 道变化** |
| 改后 `lib_rs` 查询是否得到 `rs` | **仍然没有** |
| 改后 ceilings 的 `doc_lib_rs_rules_*` | **0→0、1→1，完全不动** |
| 改后 `regression_gate` | **逐列与基线完全相同，`GATE PASSED`** |

一个对 24 道查询的词表**零影响**、对两道关键 ceiling **零影响**、对回归门**零影响**的改动，是 no-op。它没有收益可判，因此四条否决条件**全部无意义**——不是「不满足」，是**根本没触及**判据所要测的东西。已 `git checkout` 回滚。

## 1. 为什么第 765 行不是元凶（关键事实）

`rs` 有两条进入 `add_variants` 的路径，而**两条都被第 768 行二次过滤**：

```python
764:  query_tokens = re.findall(r"[a-z0-9_]+", query_lower)   # 这条就产出 'rs'
765:  query_code_tokens = code_tokens(query, min_len=3, ...)  # lead 指定改这行
767:  for raw in [*query_tokens, *query_code_tokens]:
768:      add_variants(raw, min_len=3)                          # <== 真正的拦截点
```

`add_variants` 内部调用 `add_token(token, min_len=min_len)`，而 `add_token` 第一句就是：

```python
246:  def add_token(token: str, *, min_len: int) -> None:
247:      if not token or len(token) < min_len:
248:          return
```

所以 `len("rs") == 2 < 3` → 无论第 765 行给不给 `rs`，**第 768 行都会把它扔掉**。

实测（真实 `extract_terms`，非模拟）：

```text
code_tokens(min_len=2) = ['what','are','the','rules','for','lib','rs','in','crate']
line 764 re.findall    = ['what','are','the','rules','for','lib','rs','in','a','crate']
                            └─ 'rs' 在这里就已经存在了

DROPPED by line 768: 'rs'   <== 拦截发生在此
```

**改后实测 24 道查询的词表差异：0 道。** `lib.rs` 仍然得到 `['rules','rule','lib','crate']`。

## 2. 四条条件的逐项实测值

lead 要求逐项给出，不以「通过/不通过」代替。前提是改动**已应用**（随后回滚）：

| 条件 | 要求 | 实测 | 判定 |
| --- | --- | --- | --- |
| 1 | `doc-lib-rs-rules` 文件命中或前移 | `under_general` 0→**0**；`under_doc_intent` 1→**1** | **无变化** |
| 2 | 零已命中项丢失 | gate 逐列不变：refs 18/20·4/10·2/9·4/10；snippet 18/20·3/10·2/9·3/10；zh 3/5；para 2/11 | 零丢失（但也零新增） |
| 3 | ceilings 7/7 不退化 | 7/7 全绿，且七项数值与记录逐一相等 | 不退化 |
| 4 | **mrr 不下降** | refs mrr **0.49006 → 0.49006**；snippet **0.49006 → 0.49006**；zh 0.157143 不变 | **未下降，但也未上升** |

四条「形式上」全满足（条件 2/3/4 都是零变化，条件 1 是零变化即不满足「前移」）。**但条件 1 要求的是「命中或前移」，实际是原地不动**，所以严格来说条件 1 **不满足**。

更根本的：条件 2/3/4 之所以「满足」，是因为改动**什么都没做**。这不是收益，是空转。按 charter §3.1 第 3 条（指标提升且零回退才合入），无提升 → 不合入。

## 3. 噪声面修正：我上一轮的数字错了 7 倍

lead 的纠正是对的。我上轮在**工作仓库根目录**扫描，得到「120 个 doc/skill 文件，25 个含 `rs`」。那个数字是错的，原因有两个：

1. 只扫了 `docs/` + `skills/`，漏掉 `.agents/`、`crates/` 下的大量 README 与 issue 文档；
2. 仓库根目录混进了 `artifacts/` 里我们自己的探针文件。

改为在**门禁用的冷语料**（`known_ceilings.prepare()` → `git archive 5583019`）上重测，探针
[`probe_rs_noise_face.py`](../../artifacts/doc_retrieval_replay/probe_rs_noise_face.py)：

| 统计（冷语料） | 值 |
| --- | --- |
| markdown 文件总数 | **300** |
| 含独立词 `rs` 的 md | **169（56%）** ← 与 lead 实测一致 |
| 按 `code_tokens(min_len=2)` 语义含 `rs` 的 md | **194（65%）** |
| 源/配置文件总数 | 422 |
| 其中含 `rs` token | **154** |

命中样例以 `SKILL.md`(14)、`README.md`(11)、`domain.md`、`ADR-FORMAT.md`、`issue-tracker-*.md` 为主——全是与「Rust crate 规则文档」无关的噪声。

**按 token 语义（65%）比按独立词（56%）还高**，因为 `code_tokens` 会把 `rs` 从 `crates/foo.rs` 这类路径里切出来。这意味着如果真的让 `rs` 进入查询词表，噪声面比 lead 估的还大一点。

## 4. 为什么这个结论有价值：纠正了任务的前提

lead 的任务假设「改第 765 行会让 `rs` 进入词表，然后观察它是有益还是有害」。**这个前提不成立**，所以整个四条件实验在本轮无法裁决「`rs` 值不值得」。

要真正测 `rs` 的净影响，必须**同时**改第 768 行的 `add_variants(raw, min_len=3)`（或给 `rs` 单列白名单）。那是**两处改动 + 全局查询侧语义变更**，超出 lead「只改一行」的授权，也超出「小步快跑」边界。**按指令停下，不自行扩大。**

## 5. 附带发现：一个 flaky 性能基准

带改动跑全量 pytest 时出现 1 例失败：

```text
tests/unit/test_performance_benchmark.py::TestChunkMaterializationBenchmark
  ::test_refs_lazy_materialization_beats_snippet_path_for_top_level_symbols
```

**单独运行该测试 → 1 passed in 0.62s。** 回滚后全量重跑，结果见第 6 节。

判定：这是**负载敏感的性能基准**（依赖相对耗时比较），在全量并行负载下会偶发失败，与 `min_len` 改动无因果关系（改动本身已被证明对词表零影响）。按 charter「不得删除测试」，本轮**未动它**，只记录。这与此前证伪清单里「时序抖动测试改断言」被否证的方向一致，不去改断言迎合。

## 6. 门禁（回滚后，实跑）

| 门 | 结果 |
| --- | --- |
| 1. `pytest -q`（回滚后） | **3025 passed / 5 skipped / 0 failed** |
| 2. `regression_gate.py` | **`GATE PASSED`** · refs 18/20·4/10·2/9·4/10·mrr 0.49006 · snippet 18/20·3/10·2/9·3/10·mrr 0.49006 · zh 3/5 · para 2/11(both=2 a_only=3 b_only=4 neither=2) |
| 3. `known_ceilings.py` | **7/7**：inventory 8 · dependency 1 · stage-gate 3 · lib-rs 0,1 · symbol 零交集 3 of 6 |
| 4. 探针 | `probe_rs_noise_face.py` 复现 169/300 与 194/300 |

**关于第 1 门的一处澄清**：带改动跑全量时曾出现 1 例 `test_performance_benchmark` 失败，回滚后全量重跑 3025 passed 全绿，且该测试单独运行恒过。判定为**负载敏感的 flaky 性能基准**，与本改动无因果关系（本改动已证明对 24 道查询的词表零影响）。按「不得删测试」，未修改该测试。

工作树仅新增探针与本文档，`src/` 与 `tests/` 零改动（`git status` 已验证）。

## 7. 复跑

```powershell
# 噪声面（冷语料，与门禁同源）
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\probe_rs_noise_face.py
# 三门
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\regression_gate.py
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\known_ceilings.py "$env:TEMP\ceil.json"
```

## 8. 给下一轮的建议（需 lead 重新授权）

`rs` 这条路要推进，**必须**先接受以下前提之一，否则无法实验：

- **方案 A（两处改动）**：`add_variants` 支持按 token 覆盖 `min_len`，只对「形如 `xxx.rs` 的源文件扩展名」放行 2 字符 token。范围可控，但要新增判定逻辑。
- **方案 B（查询侧识别 `.rs` 后缀）**：不放开 `min_len`，而是识别查询里的 `lib.rs` 这种**文件名形态**，把 `lib.rs` 整体作为一个词元（索引侧已有 `lib`/`rs`，但整段 `lib.rs` 目前两侧都没有）。这个更贴近「用户说的是文件名」的真实语义。

在 65% 噪声面的前提下，我倾向方案 B：它不引入 `rs` 这个孤立高频噪声词，而是引入**特异性更高**的 `lib.rs` 片段。但这需要 lead 决定，本轮不动。

## 9. 一句话给人类

「放宽 `min_len` 以救 `doc-lib-rs-rules`」这条路，**连第一步的开关都没接上**：真正拦 `rs` 的是第 768 行而不是第 765 行，且噪声面是 65% 不是 21%。**建议不要继续在这条路上投入**，除非改走「文件名形态识别」（方案 B）。
