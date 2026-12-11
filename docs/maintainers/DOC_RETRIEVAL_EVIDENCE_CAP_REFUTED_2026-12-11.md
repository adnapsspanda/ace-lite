# 第七轮：每文档条数上限这条路已证伪，且它撞的是负样本

2026-12-11 · 起点 `ab06da3` · 承接 [EVIDENCE_SLOTS](DOC_RETRIEVAL_EVIDENCE_SLOTS_2026-12-11.md)

**一句话：lead 让我先修「同一文档在 evidence 里的条数上限」。我用两个参数值（2 和 3）实测，结果分别是：cap=2 破坏负样本 `negative-adjacent-section-overlap` 被门禁抓住；cap=3 门禁全绿但重复名额和 OUTRANKED 状态零变化。两者都是零收益或回归，已全部回滚，`src/` 零改动。**

## 1. 先确认门禁

| 门 | 实跑 |
| --- | --- |
| pytest | **2988 passed / 5 skipped / 0 failed** |
| gate | PASSED（四模式） |
| ceilings | 7/7 |

## 2. 我独立复现了 lead 的名额数据

不采信文档，自己用真实管线 `docs.evidence` 复测，**与 lead 完全一致**：

| 组 | slots | distinct | dup | 重复来源 |
| --- | ---: | ---: | ---: | --- |
| `reuse-crate-count` A | 8 | 6 | **2** | `directory-conventions.md` ×3 |
| `reuse-crate-count` B | 8 | 6 | **2** | `gap-report` ×2 + `gap-closure-plan` ×2 |
| `capability-session` A | 8 | **8** | **0** | **无重复** |
| `capability-session` B | 8 | 6 | **2** | `three-worktree-development-plan` ×3 |
| `dependency-direction` A | 8 | 6 | 2 | `directory-conventions.md` ×3 |
| `dependency-direction` B | 8 | 7 | 1 | `directory-conventions.md` ×2 |
| `tool-execution` A | 8 | 7 | 1 | `capability-matrix.md` ×2 |

lead 的判断成立：**名额浪费真实存在，但只覆盖一部分题**。

## 3. 但「限条数」这条修法撞上了负样本

### cap=2 的结果：门禁抓住真实回归

```text
GATE FAILED:
  - refs: negative-adjacent-section-overlap lost section_hit
  - refs: section_hits regressed 4 -> 3
```

**根因**：该负样本的设计就是要求同一文档**多条相邻章节同时在 evidence 里**：

```text
query: why can the core crate not be named core and what package name is used instead
evidence 里 directory-conventions.md 占了 5 条：
  1.1 `core` 不能作为 crate 名（MUST）   (26-49)
  2.2 包命名规则                        (75-81)
  2.1 完整清单                          (58-74)
  10.1 校验脚本自身的验证记录            (413-432)
  9. 与 DSH 原仓库的关系                (379-391)
```

这个负样本的用途是验证「**2.2 这个相邻章节不会被错误地计入 1.1 的答案**」——
它必须同时看到 1.1 和 2.2 才能做这个判断。任何 per-document cap < 5 都会把 2.2 挤掉，
于是「相邻章节是否被错误计入」这件事**变得无法检测**。

**这不是参数问题，是方向错误**：cap 假设「同文档多章节 = 浪费」，但这个负样本证明
「同文档多章节」有时正是**检测精度所必需的**。

### cap=3 的结果：门禁全绿，但零收益

改成 cap=3 后门禁 PASSED、四模式指标一字不变。但：

```text
=== 重复名额（cap=3 与改动前完全相同）===
reuse-crate-count A dup=2   B dup=2
capability-session A dup=0  B dup=2
dependency-direction A dup=2 B dup=1
tool-execution A dup=1      B dup=0
```

**一条都没减少**——因为 `directory-conventions.md` 的重复正好是 3 条，cap=3 不触发。

链条状态也完全不变：

```text
RECALL_MISS   7
EVIDENCE_LOST 1
```

**cap=3 是彻底的零收益改动**（指标不变、重复不变、缺口不变），按 CHARTER 不该保留。

## 4. 一个我自己犯的测量错误（记下来）

中途我一度以为 cap=3 会让门禁通过、cap=2 不会，怀疑是「方向对但参数错」。真相是：
**我备份文件是在回滚之后做的**，所以那次「cap=3 安装」实际上没有 cap 代码，
`hasattr(_DEFAULT_EVIDENCE_PER_DOC_CAP)` 返回 False，那次 PASSED 是**空实验**。

重新完整安装后再测，才得到上面第 3 节的可信结果。

**教训**：改代码前先确认备份点与「代码确实存在」的状态，否则会拿一次没生效的实验当结论。
这和之前「探针与真实管线不一致」是同一类错误：**测量工具本身没被验证**。

## 5. 一个比 cap 更精确的新发现：缺口在 chain 的后半段

拆开 `recall → deliver` 两段后，8 次测量里出现了一个**此前被 `neither` 标签掩盖**的状态：

```text
v2-tool-execution-flow [B]  EVIDENCE_LOST  evidence#4  not-in-files
```

**目标文档已经进了 evidence 第 4 名，但它的文件仍没进 `candidate_files[:8]`。**

这不是召回失败，是 **evidence → file 的传递失败**。我上轮的 `OUTRANKED` 标签太粗，
把它和「完全没召回」混在一起了。新的四态分类：

| 状态 | 含义 | 本次计数 |
| --- | --- | ---: |
| `RECALL_MISS` | evidence 里都没有 | **7** |
| `EVIDENCE_LOST` | 进了 evidence，文件没投递 | **1** |
| `FILE_WITHOUT_EVIDENCE` | 文件投递了但无 evidence | 0 |
| `DELIVERED` | 两段都通 | 0 |

所以 8 次测量里 **7 次连 evidence 都进不去**。这意味着 `capability-session A` 那个
「全池第 2 vs 真实管线缺席」的矛盾，不是名额问题也不是投递问题，**它根本没被召回**。
这与我上轮的判断不同，需要更正。

## 6. 结论

| 假设 | 结论 |
| --- | --- |
| 「名额浪费是普遍原因」 | ❌ 只覆盖一部分题（我上轮的猜测只对一半，lead 已指出） |
| 「限每文档条数可修」 | ❌ **已证伪**：cap=2 破坏负样本，cap=3 零收益 |
| 「OUTRANKED 两组都是名额问题」 | ❌ **更正**：7/8 是 `RECALL_MISS`，纯召回失败 |

**`src/` 零改动。** 本轮产出是：把「限条数」这条路连同两个参数值一起封死，
并发现 `evidence→file` 这一段存在独立缺口（1/8 样本）。

## 7. 需要人类决定 / 下一步

1. **`RECALL_MISS` 7/8 是主要矛盾**，其中 2 组是 `ZERO_OVERLAP`（语义鸿沟，需外部模型 = 需人类批准），
   另 5 组有词元交集但排不进 evidence——这与 KNOWN_CEILINGS 4.2「三方死结」的排序质量问题同源。
2. **`evidence→file` 那 1 例**（`tool-execution B`）是独立缺口，但只有 1 个样本，
   建议先不据此改代码。

## 8. 状态

| 项 | 值 |
| --- | --- |
| 全量测试 | **2988 passed / 5 skipped / 0 failed**（实跑） |
| 回归门 | `GATE PASSED`，四模式 |
| refs / snippet | 18/20 · 4/10 · 2/9 · 4/10 · 0.475476 / 18/20 · 3/10 · 2/9 · 3/10 |
| zh | 3/5 |
| para | **2/11**（both 2 / a_only 3 / b_only 2 / neither 4） |
| ceilings | 7/7 |
| `src/` 改动 | **零** |

新增探针：`probe_evidence_slots.py`（名额审计）、`probe_evidence_to_file.py`（链条四态分类）。
