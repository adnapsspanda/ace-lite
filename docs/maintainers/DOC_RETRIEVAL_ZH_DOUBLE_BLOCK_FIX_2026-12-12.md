# 中文目录查询双层阻断修复

2026-12-12 · 起点 `ba861c0` · 承接第 21 轮双层诊断

**`每个阶段哪些目录被允许存在` 曾经两层都被堵死：路由层被单词 `目录` 一票否决，词元层中文查询抽出空列表。两层分开修、分别验证，合入后该查询的文档通道开启且证据非空。**

## 1. 双层阻断（第 21 轮已定位）

| 层 | 机制 | 证据 |
| --- | --- | --- |
| 路由层 | `目录 ∈ QUERY_CODE_INTENT_MARKERS`，子串匹配 → `code_intent=True` → `and not code_intent` 否决 `doc_intent` | `plan_quick_strategies_shared.py:168`；逐词实测仅 `目录` 触发 |
| 词元层 | ASCII 正则看不见 CJK → `extract_terms=[]` → `query_tokens=[]` | 强开 `doc_intent` 后仍 `reason=empty_query_terms, evidence=0` |

两层串联：任修一层都无效。第 21 轮的处方是**分开验证、不得同轮合并归因**，本轮按此执行（先词元、后路由，各自过门）。

## 2. 词元层修复（先行，独立验证）

`terms.py` 在 ASCII 词元之后补 CJK bigram + 全串，复用章节端已在用的 `cjk_tokens`，不另造分词器。

**第一版是无条件追加，门禁当场否决**：

```text
zh: zh-what-crates-exist lost file_hit
zh: file_hits regressed 3 -> 2
```

原因：已有 ASCII 词元的查询（如 `工作区里有什么 crate` 靠复合短语表工作）被低 IDF 的 bigram 稀释——与停用词污染同构。

**收窄为仅当词元为空时才补**：

```python
if not terms:
    for cjk_token in _cjk_tokens(query_lower):
        add_token(cjk_token, min_len=2)
```

验证：

```text
每个阶段哪些目录被允许存在 -> ['每个','个阶','阶段',...,'每个阶段哪些目录被允许存在']
检索里有什么规则             -> ['检索',...,'规则',...]
工作区里有什么 crate         -> ['worktree_prior','vcs_worktree.py','index_cache','crate']  ← 不变
how many crates are there really -> ['crates','crate','really']                              ← 不变
```

强制 `doc_intent` 下，目标文档证据非空并占据前列；但 `auto` 仍走 `general`（第一层未修）。词元层门禁子集全绿。

## 3. 路由层修复（词元层通过后）

从 `QUERY_CODE_INTENT_MARKERS` 移除 `"目录"`。

```text
每个阶段哪些目录被允许存在   general -> doc_intent   ✓
目录结构是什么               general -> doc_intent   ✓
哪个目录存放配置             general -> doc_intent   ✓
检索里有什么规则             doc_intent（不变）
在哪个文件里定义了这个函数   general（不变）          ← 文件/定义守卫仍生效
```

**为什么删整个标记而不是加例外**：`目录` 作为子串会命中任何提到目录的问句，而「目录是用来做什么的」本质是文档问题。真正的代码定位问句仍由 `文件/函数/类/路径/模块/接口` 与定义查找守卫拦截（实测 `在哪个文件里定义了这个函数` 保持 `general`）。

### 真实管线（双层合入后）

```text
每个阶段哪些目录被允许存在  policy=doc_intent docs=True/ok  ev_n=8
  1. docs/directory-conventions.md '0. 本文档的地位'
  2. docs/directory-conventions.md '7.1 阶段 0（契约冻结）'
  3. docs/directory-conventions.md '7.4 禁止的"顺手"目录'
```

该查询的文档通道由关变开，证据非空。

## 4. 全量裁决（更新测试期望后）

全量首跑出现 2 例失败，均为**断言旧行为的测试**，不是回归：

```text
FAILED test_chinese_code_words_outrank_the_question_word[...目录...]
FAILED test_chinese_guard_contrast_pair
```

其 docstring 写明旧设计「`目录`/`文件` correctly stays general」——正是本轮要修正的缺陷。已更新为：`文件` 仍是 code-intent 词并继续胜出，`目录` 改走文档通道，并新增双向对照断言。**不是放宽门禁迎合改动，而是把断言改到正确的行为上**（与上一轮 `fil` 断言同性质）。

| 门 | 结果 |
| --- | --- |
| pytest 定向（policy/docs/priors） | 87 passed |
| 四模式回归门 | `PASS`（refs 18/20 · 4/10 · 2/9 · 4/10 · mrr 0.490060；zh 3/5；para neither=2） |
| ceilings | 7/7 |
| pytest 全量 | **3024 passed / 5 skipped** |

`zh` 在后续空池注入修复后变为 **4/5**（见下节）。

### 2b. 第三层：空候选池提前返回吞掉文档注入

双层修复后真实管线出现新的断点：通道已开、evidence 有 8 条，但 `candidate_files` 仍为空，`prior_applied` 显示 `docs_expand=False/0`、`boosted=0`（空摘要）。

根因在 `priors.py`：初始词法候选为空时，入口直接返回 `_empty_summary`，文档注入分支永远到不了。英文查询通常有代码候选，所以这一层长期隐形；中文查询词元补齐后首次暴露。

修复：仅当 policy 允许展开且 `doc_path_scores` 有信号时才跳过提前返回；`max_score` 用 `default=0.0` 处理空池。冷语料验证：目标文件进入 `candidate_files` 第 2 位，`docs_self_injected=2`。四模式门禁复验 `zh 3/5 -> 4/5`，其余模式不变，ceilings 7/7。

## 5. 方法论（本轮新增）

1. **双层缺陷必须分层修、分层验。** 第一版词元层无条件追加被 `zh` 门禁否决，正是因为没有先独立判断触发条件。
2. **"无条件补信号"在 CJK 侧和英文侧是同一个错误**：低信息信号（停用词、bigram）会**拉平区分度**。注入前先问：这个查询现在靠什么工作，会不会被稀释。
3. **删标记要验证守卫没被连带拆掉**：`文件/函数` 类定位问句仍须保持 `general`，已用对照问句锁定。

## 5b. 第三题补记：脚手架词元不能冒充内容词元

`zh-how-does-docs-channel-load`（「文档通道如何加载章节」）的诊断（第 24 轮）定位了同一词元层的一个更隐蔽形态：

```text
extract_terms = ['docs_channel','docs_channel.py','docs/','workflow','mechanism','overview']
```

非空，但全部是复合短语表的英文脚手架词；中文内容词（文档/通道/加载/章节）一个没进来，与目标文件**零交集**。目标不在 `doc_path_scores` 表内，**不是配额（4）截断**，与 `reuse-crate-count[B]` 不同型。

此前 CJK 注入只在 `terms` 完全为空时触发，该查询有脚手架词元，故被跳过。收窄条件改为「ASCII tokenizer 未产出词元」（`not query_tokens`），脚手架词保留、内容词补入：

```text
文档通道如何加载章节 -> [...脚手架..., '文档','通道','加载','章节', 全串]
工作区里有什么 crate  -> 词元不变（已有 ASCII）
```

真实管线四模式门复验全绿（`zh 4/5` 不变），`3026 passed`。新增回归断言同时锁住正例（内容词须在）与反例（已有 ASCII 时不注入）。**教训：以「terms 是否为空」判触发会漏掉被脚手架填满的查询；应以 tokenizer 是否产出为准。**

## 6. 交付物

- 生产改动：`src/ace_lite/index_stage/terms.py`（CJK 词元，空时触发）、`src/ace_lite/plan_quick_strategies_shared.py`（移除 `目录` 代码标记）
- 测试：`tests/unit/test_policy_chinese_question_words.py`（期望更新 + 目录对照）
- 探针：`probe_zh_which_directory.py`（第 21 轮）、`probe_zhdir_token_arm.py`（本轮，正/负两臂）
