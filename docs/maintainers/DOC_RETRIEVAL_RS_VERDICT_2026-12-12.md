# `rs` 与文件名片段：两条路都是 no-op

2026-12-12 · 起点 `5337bb9` · 复核 MANAGER2 的 `min_len` 结论 + 验证方案 B

**`rs` 这条路的两条修法都实测为零收益。** 结论：`doc-lib-rs-rules` 的缺口不在词元层，别再往这个方向投。

## 1. MANAGER2 的定位是对的

它指出真正的拦截点不在 `min_len=3`（第 765 行的 `code_tokens`），而在第 768 行 `add_variants(raw, min_len=3)` → `add_token` 的长度检查。

我独立复现：

```text
ascii tokens              : ['what','are','the','rules','for','lib','rs','in','a','crate']
code_tokens(min_len=3)    : ['what','are','the','rules','for','lib','crate']        ← rs 被丢
code_tokens(min_len=2)    : [..., 'lib', 'rs', 'in', 'crate']                        ← rs 进来
```

`rs` **在 ascii 分词的阶段就已经存在**，是 `add_variants(min_len=3)` 把它挡掉的。所以只改第 765 行是 no-op —— MANAGER2 的这个判断准确，它也因此正确地停下来没自行扩大授权。

## 2. 方案 B（文件名整段）也是 no-op

我按 MANAGER2 的建议实现了方案 B：把查询里**点名的完整文件名**作为独立片段加入（`lib.rs` 而非孤立的 `rs`），特异性远高于 65% 噪声的 `rs`。

实现（`_FILENAME_RE` + 一处 `add_token(match.group(0), min_len=5)`），效果确认：

```text
"what are the rules for lib.rs in a crate"
  -> ['rules', 'rule', 'lib', 'crate', 'lib.rs']      ← lib.rs 进来了
"how does cache.py work"
  -> ['cache', 'work', 'cache.py']                     ← 通用生效
其他查询不受影响（core-crate-naming / legacy-zstd-decode 词元不变）
```

### 四条判据实测

| 判据 | 结果 |
| --- | --- |
| 1 `doc-lib-rs-rules` 命中或前移 | ❌ `under_general` 0→0，`under_doc_intent` 1→1，**原地不动** |
| 2 零已命中项丢失 | ✅ 无 |
| 3 ceilings 7/7 | ✅ 不退化 |
| 4 mrr 不下降 | ✅ 0.490060 持平 |

**判据 1 不满足 → 按既定规则回滚。** `src/` 零 diff。

## 3. 为什么文件名片段救不了它

`doc-lib-rs-rules` 的真实缺口不在词元：`lib.rs` 作为一个词元加进去之后，文件层名次毫无变化。这与之前记录的分层一致——该题是**路由 + `source` 门控**双重锁定（`lib.rs` 触发 `code_intent`，走 `general`；强制 `doc_intent` 时 `source=auto` 又让代码 prior 生效）。词元层补什么都到不了那里。

## 4. 这轮的方法价值

MANAGER2 提的那条判据洞见值得记住：

> **截断产物永远是前缀，前缀永远是子串。** 所以「词元是否为输入的子串」这类检查，对截断类缺陷结构性失效。

我复现确认：`crat in crates`、`respons in responses`、`nam in named` 全部为 True。这解释了 `stem()` 的缺陷为什么能跨四个 commit 存活——测试用的是子串判据。

正确的判据是**边界对齐**：词元必须是输入按分隔符切开后的完整片段，或合法 camel 片段。

## 5. 噪声面的修正

MANAGER2 自报「25/120」是错的（它只扫了 `docs/`+`skills/`，还混进了 `artifacts/` 探针）。冷语料实测：

```text
md 文档 300 份，含独立词 "rs"          169（56%）
按 code_tokens 语义（含从路径切出的 rs） 194（65%）
```

**`rs` 是 65% 噪声的孤立高频词，任何放宽它的做法都会被噪声淹没。** 这条数据本身足以否掉整条路。

## 6. 结论与去向

| 路径 | 状态 |
| --- | --- |
| 放宽 `min_len` | ❌ 65% 噪声，且真正拦截点在第 768 行 |
| 文件名整段片段 | ❌ 词元到位但指标零变化 |
| 路由 + `source` 门控 | 该题的真实缺口，已被前几轮记录为「被两道误判代码题锁死」 |

**`doc-lib-rs-rules` 记为已知不可推进项。** ceilings 保持 `0 / 1`（general / doc_intent），不再尝试词元层修法。

## 7. 状态

| 项 | 值 |
| --- | --- |
| pytest | 3025 passed / 5 skipped（实跑） |
| gate | `GATE PASSED`（refs 18/20 · 4/10 · 2/9 · 4/10 · mrr 0.490060） |
| ceilings | 7/7 |
| `src/` | 零 diff |

## 8. 一个已知的 flaky 测试

`test_refs_lazy_materialization_beats_snippet_path_for_top_level_symbols` 是负载敏感用例：带改动跑全量偶发失败 1 例，单独跑恒过，回滚后全量 3025 passed。与改动无因果，**未修改断言**（改断言会削弱它唯一的价值）。记为独立议题。
