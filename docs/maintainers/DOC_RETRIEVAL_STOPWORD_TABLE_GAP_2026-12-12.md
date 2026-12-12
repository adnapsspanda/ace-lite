# 第九轮：两套停用词表的 47 词缺口，补上后 mrr +0.0067、零回退

2026-12-12 · 起点 `8492c0b` · 承接 [BACKEND_FUSION](DOC_RETRIEVAL_BACKEND_FUSION_2026-12-12.md)

**一句话：`terms._STOPWORDS`（65 词）比 `docs_channel_ranking` 的停用词表（105 词）少了 47 个词，这些词因此绕过过滤直接进了代码通道打分。补齐后 mrr 0.483393 → 0.490060，四列命中零损失，回滚即精确回到 0.483393。**

## 1. 四门确认（本轮起点）

| 门 | 实跑 |
| --- | --- |
| pytest | **2989 passed / 5 skipped / 0 failed** |
| gate | PASSED（四模式），mrr 0.483393，para neither=2 |
| ceilings | 7/7 |
| para 自检 | `all para-gate self-checks passed` |

## 2. 复核 lead 提的第 1 条候选：47 词缺口

上轮我报过「补上这 47 词对排序零影响」，但那是**在旧水位上、用离线探针**得出的。按本轮纪律，我重做了：

### 2.1 先测「哪些词真的漏进去了」

用真实 `extract_terms` 跑全部三套用例集（47 道查询）：

```text
gap words: 47
queries checked: 47
queries with at least one leaked word: 12
```

12 道查询有漏词，代表样本：

```text
[frozen] leaked=['each']     which directory is allowed to exist at each stage of the migration
[frozen] leaked=['than']     why is the core crate packaged as dsh-core rather than core
[v2]     leaked=['other']    which way may crates depend on each other
[v2]     leaked=['between']  what is the allowed dependency direction between layers
[v2]     leaked=['before']   how is a persisted event wrapped before it is written
[v2]     leaked=['only']     when may code be reused as a read-only semantic sample
[v2]     leaked=['many']     how many crates are there really
```

**上轮「零影响」的结论是错的**，因为那次只在旧基线上看整体命中数，没看 mrr，也没逐题查漏词。

### 2.2 改真实代码，让门禁裁决

把 47 词并进 `terms._STOPWORDS`（65 → 112 词），两张表缺口归零：

```text
terms: 112   docs: 105   docs-only remaining: []
```

门禁结果：

| 模式 | file | section | symbol | answer | mrr |
| --- | ---: | ---: | ---: | ---: | ---: |
| refs（改前） | 18/20 | 4/10 | 2/9 | 4/10 | 0.483393 |
| refs（改后） | 18/20 | 4/10 | 2/9 | 4/10 | **0.490060** |

**四列命中零变化，mrr +0.0067（+1.38%），零已命中项丢失。**

## 3. 排除缓存干扰（项目已知陷阱）

改配置后缓存不 invalidate 会让实验「看起来没生效/生效」。所以做了双向验证：

```text
装回 47 词  -> mrr 0.490060
回滚 47 词  -> mrr 0.483393   （精确回到改前值）
再装回      -> mrr 0.490060
```

**双向精确复现，说明提升确实来自这 47 个词，不是缓存或抖动。**

## 4. 为什么这 47 个词会伤到代码通道

这些是功能词，但它们在**路径/符号字符串**里会命中子串：

| 漏词 | 可能误匹配 |
| --- | --- |
| `all` | `allow`、`allowlist`（`crates/tools/tests/h11_command_allowlist.rs`） |
| `only` | `read-only`、`only_` 前缀标识符 |
| `each` | `foreach`、`each_` 前缀 |
| `other` | `another`、`other_` 前缀 |
| `i`、`he` | 极短词，任何含该子串的路径 |

代码通道（`rankers/bm25.py` 与 `heuristic.py`）对 `symbol`/`path`/`content` 做子串匹配，**没有二次停用词过滤**——它完全信任 `extract_terms` 的出品。所以上游少 47 个词，等于下游多 47 类噪声。

## 5. 与前几轮的区别：这次是净收益

| 轮次 | 改动 | 结果 |
| --- | --- | --- |
| 第 4 轮 | 中文 CJK bigram 进查询词元 | 3/5 → 1/5，**严重回归，拒绝** |
| 第 7 轮 | 每文档 evidence 条数上限 | cap=2 破坏负样本；cap=3 零收益，**拒绝** |
| **第 9 轮** | **两套停用词表补齐** | **mrr +0.0067，零回退，接受** |

**前两次都是「多塞信号」，这次是「去掉噪声」。** 同一个输入侧位置，方向相反，结果相反。
这印证了停用词污染那条经验的适用面：**噪声过滤比信号注入更安全**，因为注入会稀释已有区分度，过滤只会让已有信号更清晰。

## 6. 测试（11 项，双向验证）

`tests/unit/test_stopword_table_agreement.py`：

1. docs 停用词必须是 extraction 停用词的子集（结构性守卫）
2. 7 条**实测漏词**查询逐条固定（不是编的例子）
3. 内容词仍被保留（防止列表膨胀到吃掉真词元）
4. 代码标识符不被误滤（`config`/`profile` 保留）
5. 词表规模下限 112（防止 47 词块被无声回滚）

**双向验证**：回滚 47 词后 **9 项报红**，装回后 11 项全绿。

## 7. 状态

| 项 | 值 |
| --- | --- |
| 全量测试 | **3000 passed / 5 skipped / 0 failed**（实跑，+11） |
| refs | 18/20 · 4/10 · 2/9 · 4/10 · **mrr 0.490060** |
| snippet | 18/20 · 3/10 · 2/9 · 3/10 · **mrr 0.490060** |
| zh | 3/5 |
| para | 2/11（both=2 a_only=3 b_only=4 neither=2） |
| ceilings | 7/7 |
| `src/` 改动 | `terms.py` +57 行（纯新增 47 词 + 注释） |

基线已更新（diff 仅 12 行，全是 mrr 相关）。

## 8. 本轮没做的

- 没碰 `RECALL_MISS` 剩余项（`reuse-crate-count` 第 ~100、`dependency-direction` 锚点 26、`capability-B` 第 183——深度排名/措辞远）
- 没重试：中文 bigram 任何变体、全局切单一后端、每文档 cap、时序抖动测试
- 没查 `crat` 截断变体（lead 的第 2 条候选，本轮时间用于第 1 条；上轮测过 `crat` 多命中 15 个 `.scratch/` 文件但丢弃后 file 18→18 零收益，本轮补上了真实收益后建议重测）

## 9. 下一步建议

lead 的第 2 条候选（`extract_terms` 的 `crate→crat` 截断变体）值得在新水位上重测：
上轮测它时基线是 18/20 · mrr 0.475476，现在是 18/20 · mrr 0.490060。
`crat` 实测会命中 15 个 `.scratch/` 文件，若能带来 mrr 提升且零回退，就是下一个净收益点。
