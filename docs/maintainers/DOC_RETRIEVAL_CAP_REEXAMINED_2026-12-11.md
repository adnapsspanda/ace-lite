# 每文档限条数：结论对，理由需要修正

2026-12-11 · 起点 `2c8dcc1` · 复核 MANAGER 的 cap 实验

**MANAGER 的结论（cap 不可行）成立，但它给的理由只对了一半。** cap=2 破坏负样本是**参数选择问题**，不是方向问题；cap 真正失败的原因是**目标文档根本不在证据榜上**。

## 1. 它说得对的部分

**cap=3 零收益、cap=2 破坏负样本**这两个实测我复现了：

```
负样本 evidence（8 条）里 directory-conventions.md 占 5 条：
  1. 1.1 'core' 不能作为 crate 名   score=25.34
  2. 2.2 包命名规则                 score=23.68
  4. 2.1 完整清单                   score=16.67
  6. 10.1 校验脚本自身的验证记录      score=13.41
  7. 9. 与 DSH 原仓库的关系          score=12.98
```

cap=2 会切掉 `2.1`、`10.1`、`9.` 三条，同时切掉 `2.2`——而负样本的用途正是「验证 2.2 **不会**被错误计入 1.1 的答案」，需要两条同时在场才能判断。

**它的核心洞察是对的：同文档多章节有时正是检测精度所必需的，不是浪费。**

## 2. 但它把「cap=2 失败」误判成方向问题

我测了 cap=3/4/5/6 对负样本的存活情况：

| cap | 保留行数 | 目标文档行数 | 1.1 在 | 2.2 在 | 存活 |
| ---: | ---: | ---: | :--: | :--: | :--: |
| 3 | 6 | 3 | ✓ | ✓ | **✓** |
| 4 | 7 | 4 | ✓ | ✓ | ✓ |
| 5 | 8 | 5 | ✓ | ✓ | ✓ |
| 6 | 8 | 5 | ✓ | ✓ | ✓ |

**cap=3 完全保得住负样本的关键两条，而且释放了 2 个名额。**

所以「cap 会破坏检测精度」这个结论**只在 cap=2 时成立**，属于参数选错，不是方向错误。

## 3. cap 真正失败的原因：目标不在证据榜上

这才是决定性的。释放名额后，目标文档仍然进不来：

```text
"how many crates are there really"       dup_rows=2  target_in_evidence=N
  evidence: h06-gate-split, h18-team-workflow, three-worktree-plan,
            directory-conventions ×3, h20-plugin-lifecycle, c03-session-list-fixtures

"which session and storage capabilities" dup_rows=0  target_in_evidence=N
  evidence: h19-capabilities-cli, implementation-plan-v2, status, HANDOFF,
            n14-n16-capability, h19-capability-inventory, month2-status, h13-version-matrix
```

第一题释放 2 个名额后，空出来的位置会被**证据榜第 9、10 名**填上，而不是目标文档——因为目标文档排在更后面。

第二题本来就没有重复名额（8 条来自 8 个不同文档），cap 完全无从作用。

**所以 cap 的失败不是「负样本不允许」，而是「目标文档不在候选池里，腾出名额也没用」。**

## 4. MANAGER 这轮最有价值的两个自我修正

### 4.1 它发现自己的实验曾是空测

它一度以为「cap=3 通过、cap=2 失败」说明方向对参数错，后来发现：**备份是在回滚之后做的**，那次「安装 cap=3」实际没有 cap 代码（`hasattr` 返回 False），PASSED 是空实验。

**它主动记录了这个错误**，并把「测量工具本身也要验证」写进经验。这与本会话反复出现的「探针与真实管线不一致」是同一类错误，能自己抓到很关键。

### 4.2 它把 `OUTRANKED` 标签拆成了四态

我上轮给的 `OUTRANKED` 标签**太粗**。它拆开后：

```text
RECALL_MISS 7 / EVIDENCE_LOST 1 / FILE_WITHOUT_EVIDENCE 0 / DELIVERED 0
```

其中一个案例是 `EVIDENCE_LOST`：目标文档已进 evidence 第 4 名，文件却没进 `candidate_files[:8]`——**这是 evidence→file 传递失败，不是召回失败**。

**这更正了我的判断。** 8 次测量里 7 次连 evidence 都进不去，所以 `capability-session A` 那个「全池第 2 vs 真实管线缺席」的矛盾，既不是名额问题也不是投递问题，**是召回阶段就没进来**。

## 5. 矛盾的正确表述

manager 这个判断我认可，而且它把话说圆了：

> 那个「全池第 2」读数是**探针假象**，真实管线里它没有被召回。

这与本会话已确认的规则一致：**任何绕过 `run_plan` 的测量都不可信**。`dc._load_sections` + `dc._rank_sections` 的组合与真实管线走的不是同一条路径。

## 6. 当前真正的矛盾：RECALL_MISS 7/8

| 类别 | 组数 | 性质 |
| --- | ---: | --- |
| ZERO_OVERLAP（零词元交集） | 2 | 语义鸿沟，需外部模型 = 需人类批准 |
| 有交集但排不进 evidence | 5 | 排序质量，与 KNOWN_CEILINGS 4.2「三方死结」同源 |
| EVIDENCE_LOST | 1 | evidence→file 传递，单样本，不建议改代码 |

**7/8 是召回问题，这是主要矛盾。**

## 7. 状态

| 模式 | 结果 |
| --- | --- |
| refs | file 18/20 · section 4/10 · symbol 2/9 · answer 4/10 · mrr 0.475476 |
| snippet | file 18/20 · section 3/10 · symbol 2/9 · answer 3/10 · mrr 0.475476 |
| zh | file 3/5 |
| para | file 2/11（both=2 a_only=3 b_only=2 neither=4，四态：MISS 7 / LOST 1 / NO_EVIDENCE 0 / DELIVERED 0） |

全量 **2988 passed**，三门全绿，`src/` 零 diff。

## 8. 交付物

- [cap_shape_probe.py](../../artifacts/doc_retrieval_replay/cap_shape_probe.py)：cap 3/4/5/6 对负样本的存活检验，证明「只有 cap=2 会破坏检测精度」
