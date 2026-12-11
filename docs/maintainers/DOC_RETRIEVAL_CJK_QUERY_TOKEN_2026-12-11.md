# 中文查询分词：缺陷已确认，但 bigram 修法被独立证伪

2026-12-11 · 起点 `c2afdbc` · 独立复核 MANAGER 的结论

**MANAGER 的两条结论我都复现了：中文查询确实零词元，naive bigram 修法确实让 zhs 数据倒退。** 我把机制定位得更精确了一层，但没能推翻它的判断。`src/` 零 diff。

## 1. 缺陷确认：中文查询确实抽不出词元

```text
0 tokens | 每个阶段哪些目录被允许存在   -> []
0 tokens | 检索里有什么规则             -> []
0 tokens | 会话存储在哪里实现           -> []
```

根因在 `terms.py`：

```python
query_tokens = re.findall(r"[a-z0-9_]+", query_lower)
```

ASCII 正则在中文上抽出空列表，而紧随其后的 `code_tokens` 只认代码标识符。中文查询的 16 个词元配额**全部由写死的英文复合短语表填充**。

6/10 中文题「看起来能工作」，正是因为它们命中了复合短语表——**局部兜底掩盖了整体缺陷**。这是 MANAGER 抓到的一个有价值的观察。

## 2. 我的修法与它的差别（以及为什么还是不行）

MANAGER 的 arm 是「直接 append」。我的 arm 是：

1. 复用 M3 已有的 `cjk_tokens()`（不另造分词器）；
2. **追加在 ASCII 词元之后**，避免挤掉复合短语；
3. 只在查询确实含 CJK 连续段时触发。

实测词元抽取正常：

```text
13 | 每个阶段哪些目录被允许存在 -> ['每个','个阶','阶段','段哪','哪些',...]
11 | 工作区里有什么 crate -> ['worktree_prior','vcs_worktree.py','index_cache',
                              '工作','作区','区里','里有','有什','什么','工作区里有什么','crate']
```

**但门禁结果：zh 3/5 → 1/5，丢 `zh-what-crates-exist` 和 `zh-why-core-cannot-be-named-core`。**

与 MANAGER 报告的完全一致。**顺序调整救不了它。**

## 3. 机制定位得更精确了一层

我要弄清「丢」发生在哪一层。先测文档章节层：

```text
工作区里有什么 crate        tokens=11  target 全池第 1  matched=['crate','有什','什么']
为什么 core crate 不能命名为 core  tokens=13  target 全池第 1  matched=['core','crate','不能','命名','名为']
```

**文档章节层反而变好了——目标文档都到第 1 名。**

再看真实文件层：

| 题 | 无 CJK | 加 CJK |
| --- | --- | --- |
| `工作区里有什么 crate` | target Y | target **N** |
| `为什么 core crate…` | target Y（第 2） | target **N** |

**文档通道仍然开启（sections=8），但 `directory-conventions.md` 在文档内部的相对排序被其他文档挤下去了。**

结论：稀释不是「挤掉了英文词元」，而是**低 IDF 的中文 bigram 让所有文档都涨分，相对差距被压缩**，原本领先的那份文档优势变小。这与停用词污染是同一种病——**低信息量信号拉平了区分度**，只是从英文功能词换成了中文 bigram。

## 4. 为什么这个方向在此架构下走不通

要让中文查询有词元，必须给 CJK 某种表征。可选：

| 表征 | 问题 |
| --- | --- |
| bigram | IDF 极低，拉平区分度（已实测） |
| 单字 | 更糟，IDF 更低 |
| 整段 CJK 串 | 只对完全相同措辞有效，泛化为零 |
| 词典分词 | 需要中文词典，且要与已索引的章节 bigram 对齐 |

**章节端索引的是 bigram**（M3 的实现），查询端若不用 bigram 就无法与索引对齐；用 bigram 就会稀释。**这是一个自洽但无法突破的闭环。**

除非改变索引端的分词粒度，而那是全语料重建 + 缓存 schema 升级的改动。

## 5. 所以当前状态是

| 项 | 值 |
| --- | --- |
| 英文 refs | file 18/20 · section 4/10 · symbol 2/9 · answer 4/10 · mrr 0.475476 |
| 英文 snippet | file 18/20 · section 3/10 · symbol 2/9 · answer 3/10 · mrr 0.475476 |
| 中文 zh | **file 3/5** |
| 全量测试 | 2979 passed |
| 三门 | 全绿 |

中文 3/5 里的 2 题：

- `zh-which-directory-each-stage`：词元层（`extract_terms=[]`），被 `目录` 的 code_intent 挡住；MANAGER 已测过移除无收益
- `zh-how-does-docs-channel-load`：排序层，有 8 条证据但无截断名次 83

## 6. 关于那个时序抖动测试

MANAGER 报告 `test_runtime_fingerprint_stays_within_budget_on_large_dirty_repo` 在首次全量复跑时失败、之后自愈，且本轮 `src/`/`tests/` 零 diff，**判定不是本轮引入，并未修改断言**。

我认可这个处置。断言 `elapsed_ms <= 2000` 且内部真跑 git 计时，本质是时序敏感测试；改断言会削弱价值。它应当作为独立议题记录，不混进检索工作。

## 7. 交付物

- 独立复现探针：[cjk_query_tokens.py](../../artifacts/doc_retrieval_replay/cjk_query_tokens.py)（四 arm 对照）、[cjk_dilution_probe.py](../../artifacts/doc_retrieval_replay/cjk_dilution_probe.py)（分层定位）、[patch_cjk_query_terms.py](../../artifacts/doc_retrieval_replay/patch_cjk_query_terms.py)（复现用补丁，未合入）

`src/` 零 diff，三门全绿。
