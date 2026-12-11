# OUTRANKED 两组：名额浪费只解释一半，另一半是纯粹的排序失分

2026-12-11 · 起点 `9080b9c` · 复核 MANAGER 的 para 判据修复 + 追查它留下的 OUTRANKED

**MANAGER 的判据修复是对的，我验证了它真能抓到退化。它提的「名额分配」假设，实测只对一半成立。**

## 1. 判据修复核实通过

它发现的问题比我上轮指出的更严重：**判据本身把 `neither` 判成了通过**。

```python
原判据: file_hit = file_agree AND route_agree
both    命中/命中 -> agree=True -> 通过
neither 失败/失败 -> agree=True -> 也通过     ← 两种措辞一起失效，无声通过
```

修复后 `para file` 从 6 → **2**，并且分层进了输出：

```text
para     file=2/11 ...
         layers: both=2 a_only=3 b_only=2 neither=4
```

### 我独立验证了门禁会红

第一次我篡改了 **baseline**，结果 `before == after`，检查自然不触发——**那是我模拟方式错了，不是门禁缺陷**。改成篡改 current 后：

```text
ok  identical data passes
ok  both->neither detected (v2-event-envelope)
      para: v2-event-envelope lost file_hit
      para: file_hits regressed 2 -> 1
      para: para_both shrank 2 -> 1
      para: para_neither grew 4 -> 5
ok  a_only -> b_only tolerated (wording sensitivity)
```

**四条独立报警，包含逐题和两个方向的层计数。** 门禁有效。

探针：[verify_para_gate.py](../../artifacts/doc_retrieval_replay/verify_para_gate.py)

## 2. MANAGER 的「名额分配」假设：只对一半

它建议先问「那 8 条 evidence 里有多少是同一文档的重复章节」。我按它的规则（**只读真实管线的 `docs.evidence`**）测了四组：

| 组 | evidence | 不同文档 | 重复名额 | 名额浪费 |
| --- | ---: | ---: | ---: | --- |
| `reuse-crate-count` A | 8 | 6 | **2** | 3× `directory-conventions.md` |
| `reuse-crate-count` B | 8 | 6 | **2** | 2× + 2× 两份文档 |
| `capability-session` A | 8 | **8** | **0** | **无重复** |
| `capability-session` B | 8 | 7 | 1 | 2× `h08-shutdown-order.md` |

**`capability-session` A 组 8 条 evidence 来自 8 个不同文档，零重复。**

所以：

- `reuse-crate-count` 两组：**确实是名额问题**，8 个名额里有 2 个被同文档的重复章节占掉
- `capability-session` A 组：**不是名额问题**，是 8 份不同文档的分数都高于目标，目标纯排不进来

## 3. capability A 组的分数形态

```text
16.30 15.54 15.32 15.01 14.59 14.41 14.35 14.27    <- 8 条，8 个不同文档
```

分数密集在 14.27~16.30，跨度只有 2 分。目标章节 `capability-matrix.md` 的「二、Session、模型与存储」**全池排第 2**（我此前测过），但在真实管线里连 8 条都进不去。

**这仍是我上轮记录的「探针与真实管线不一致」问题**：全池排第 2，真实管线不见踪影。这个矛盾未解开，且它不属于名额分配。

## 4. 结论与建议

| 组 | 性质 | 可修性 |
| --- | --- | --- |
| `reuse-crate-count` ×2 | 名额浪费（同文档重复章节占位） | **可修**：同一文档在 evidence 里限 1-2 条即可 |
| `capability-session` A | 排序失分（8 份文档都更高） | 需查清「全池第 2 vs 真实管线缺席」的矛盾 |
| `capability-session` B | 名额浪费 1 条 | 部分可修 |

**下一步应当先修「同一文档在 evidence 里限条数」**——这是词法机制内明确的浪费，且不依赖任何新机制。`reuse-crate-count` 两组会直接受益。

而 `capability-session` A 组那个矛盾，优先级更高但需要先解释清楚，不建议直接动手。

## 5. 第四条盲区的再次加深

上轮我说「汇总口径会折叠性质不同的失败」。MANAGER 这轮把它推进了一层：

> **汇总口径不只是显示问题，它会写进判据。**

`both` 和 `neither` 折叠成同一个「一致」值时，判据就分不开它们，**退化因此不可见**。这不是「输出不够详细」，是「检查逻辑本身错了」。

这是本项目至今最值得记住的一条：**任何以「一致/不一致」为判据的地方，都要问一句「一致在什么情况下是坏事」。**

## 6. 状态

| 模式 | 结果 |
| --- | --- |
| refs | file 18/20 · section 4/10 · symbol 2/9 · answer 4/10 · mrr 0.475476 |
| snippet | file 18/20 · section 3/10 · symbol 2/9 · answer 3/10 · mrr 0.475476 |
| zh | file 3/5 |
| para | file **2/11**（both=2 a_only=3 b_only=2 neither=4） |

全量 **2988 passed**，三门全绿，`src/` 零 diff。

## 7. 交付物

- [verify_para_gate.py](../../artifacts/doc_retrieval_replay/verify_para_gate.py)：三向自检（相同数据通过 / both→neither 被抓 / 措辞敏感不误报）
- [evidence_slot_audit.py](../../artifacts/doc_retrieval_replay/evidence_slot_audit.py)：evidence 名额分配审计
