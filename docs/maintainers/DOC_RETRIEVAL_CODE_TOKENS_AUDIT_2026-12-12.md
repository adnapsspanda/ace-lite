# `code_tokens()` 截断规则审查

2026-12-12 · 起点 `990f29d` · MANAGER 第 14 轮 · **本轮只出探针与结论，未改生产代码**

## 0. 结论先行

| 问题 | 结论 |
| --- | --- |
| `code_tokens` 是否像 `stem()` 那样把标识符截成非词碎片？ | **没有。0 条违例。** |
| 它的切分是否「过度激进」到产生假标识符？ | **没有**，它只做切分，不做后缀剥离 |
| 本轮是否发现缺陷？ | **有，但属另一类**：`min_len` 索引/查询两侧不对称，查询侧 `min_len=3` 会丢掉真实的内容型短词元 |

一句话：**`code_tokens` 与 `stem()` 不是同类问题。** `stem()` 的缺陷是「**改写/截断**词元」（`crates → crat`），`code_tokens` 只做「**切分**」（`getUserById → get/user/by/id`），从不改写。但它确实有一个独立的小缺陷，见第 3 节。

## 1. 实现怎么做的（事实，非推断）

[`src/ace_lite/text_tokens.py`](../../src/ace_lite/text_tokens.py) 全文 62 行，逻辑只有 5 步：

1. **外部分隔符**：`[^a-zA-Z0-9_]+` → 按非字母数字下划线切分。因此 `-`、`/`、`.`、空格、`:` 都是分隔符，**`_` 不是**。
2. **整段保留**：每个切分出的 `part` 先**原样**作为一个词元加入（`internal/app/api → internal, app, api`；`get_user_by_id` 整段保留）。
3. **camelCase 再切**：`[A-Z]+(?=[A-Z][a-z]|[0-9]|$)|[A-Z]?[a-z]+|[0-9]+` 从 part 里抽出驼峰片段，也加入词元表。
4. **`min_len` 过滤**：`len(candidate) < threshold` 丢弃，默认 `threshold=2`；**在切分之后**过滤，不影响切分本身。
5. **去重 + 上限**：保留首次出现顺序，`max_tokens` 默认 64 截断。

**关键点：全文没有任何后缀剥离（无 `-es`/`-ed`/`-ing`/`-s` 处理），没有词干化，没有小写以外的变形。** 它与 `stem()` 的机理完全不同——这正是它不会产生 `stem()` 那类碎片的原因。

`_CAMEL_RE` 的一个真实行为：连续大写按整段取（`XMLHttpRequest → xml / http / request`），数字独立成段（`sha256sum → sha / 256 / sum`）。

## 2. 输入→输出对照（29 组，实跑）

`min_len=2` 为索引侧（`rankers/bm25.py:22`），`min_len=3` 为查询侧（`index_stage/terms.py:765`）。

| 输入 | 类别 | `min_len=2`（索引） | `min_len=3`（查询） |
| --- | --- | --- | --- |
| `get_user_by_id` | snake_case | `get_user_by_id, get, user, by, id` | `get_user_by_id, get, user` |
| `parse_utf8_stream` | snake+数字 | `parse_utf8_stream, parse, utf, stream` | 同左 |
| `writer_backpressure_v2` | snake+v | `writer_backpressure_v2, writer, backpressure` | 同左 |
| `read_file_2` | snake+尾数 | `read_file_2, read, file` | 同左 |
| `getUserById` | camelCase | `getuserbyid, get, user, by, id` | `getuserbyid, get, user` |
| `zstdDecodeFrame` | camelCase | `zstddecodeframe, zstd, decode, frame` | 同左 |
| `XMLHttpRequest` | 连续大写 | `xmlhttprequest, xml, http, request` | 同左 |
| `ReadFileEx` | PascalCase | `readfileex, read, file, ex` | `readfileex, read, file` |
| `myVar1` | camel+数字 | `myvar1, my, var` | `myvar1, var` |
| `legacy-zstd-decode` | kebab-case | `legacy, zstd, decode` | 同左 |
| `doc-stage-gate` | kebab-case | `doc, stage, gate` | 同左 |
| `user-id-map` | kebab-case | `user, id, map` | `user, map` |
| `internal/app/api` | 路径 | `internal, app, api` | 同左 |
| `lib.rs` | 点号 | `lib, rs` | `lib` |
| `doc-stage-gate.py` | 扩展名 | `doc, stage, gate, py` | `doc, stage, gate` |
| `http2` | 数字后缀 | `http2, http` | 同左 |
| `sha256sum` | 数字中缀 | `sha256sum, sha, 256, sum` | 同左 |
| `x86_64` | 数字+下划线 | `x86_64, 86, 64` | `x86_64` |
| `utf8` | 数字后缀 | `utf8, utf` | 同左 |
| `io_uring` | 技术名 | `io_uring, io, uring` | `io_uring, uring` |
| `responses` | **stem 曾误伤** | `responses` | `responses` |
| `statuses` | **stem 曾误伤** | `statuses` | `statuses` |
| `crates` | **stem 曾误伤** | `crates` | `crates` |
| `rules` | **stem 曾误伤** | `rules` | `rules` |
| `carried` | **stem 曾误伤** | `carried` | `carried` |
| `analysis` | **stem 曾误伤** | `analysis` | `analysis` |
| `A` / `x` | 单字符 | `[]` | `[]` |
| `a_b` | 双短段 | `a_b` | `a_b` |

**观察 1**：六组「`stem()` 曾误伤的词」在 `code_tokens` 下**原样保留**，`responses` 不会变成 `respons`。这是否证「同类缺陷」最直接的证据。

**观察 2**：所有输出都是输入中真实存在的整段或整段驼峰片段，**没有任何截断**。`analysis` 不会被切成 `analys`，`crates` 不会被切成 `crat`。

**观察 3**：`min_len=3` 造成的损失集中在 2 字符段（`id`、`by`、`ex`、`rs`、`py`、`in`、`is`、`to`、`at`、`of`、`my`、`io`）。

## 3. 全语料不变量检验（真实数据，非抽样）

对 `src/` `tests/` `skills/` `docs/` 里出现的**全部 41,360 个标识符串**做过切分，检查**边界对齐不变量**：

> `code_tokens` 产出的每个词元，必须是输入里某个完整切分段、或该段的一个完整驼峰片段。

```text
identifiers scanned          : 41360
tokens NOT boundary-aligned  : 0
```

**0 条违例。** 输出侧的次级统计：

| 统计 | 值 | 说明 |
| --- | --- | --- |
| 索引侧 2 字符词元 | 370 种 | `py`(813) `to`(377) `md`(357) `is`(291) `id`(247)… |
| 纯数字词元 | 614 种 | `2026`(184) `03`(110) `25`(96)… |
| 无元音词元 | 570 种 | `py` `src` `md` `mcp` `ms` `cfg` `fn` `ltm` `db` `rrf`…都是真实缩写，非碎片 |

### 3.1 一个重要副产品：为什么「子串检查」抓不到 `stem()` 那类 bug

本探针初版用「词元是否为输入的子串」做不变量，`--self-check` 注入一个会碎片化的假 stemmer 后**报 0 违例**——因为**截断产物永远是前缀，前缀永远是子串**。

这正是 `stem()` 的缺陷能在四个 commit 里存活的检测侧原因：任何基于「子串存在性」的检查都对它完全失效。必须用**边界对齐**（是否是完整段/完整驼峰片段）才抓得到。

`--self-check` 现状（边界对齐版）：

```text
self-check: healthy tokenizer violations = 0
self-check: broken  tokenizer violations = 3  [('crates','crat'), ('statuses','status'), ('responses','respons')]
SELF-CHECK OK: detector fires on injected fragments, quiet on real code
```

## 4. 本轮确认的另一个缺陷（**未修，留待下一轮**）

`min_len` 在**索引侧和查询侧不一致**，导致索引里存在的词元永远无法被查询。

| 位置 | `min_len` |
| --- | --- |
| [`rankers/bm25.py:22`](../../src/ace_lite/rankers/bm25.py) 索引侧 | **2** |
| [`rankers/hybrid_re2.py:75`](../../src/ace_lite/rankers/hybrid_re2.py) | **2** |
| [`index_stage/terms.py:765`](../../src/ace_lite/index_stage/terms.py) 查询侧 | **3** |

对 20 道冻结查询实测，`min_len=3` 共丢弃 **29 个词元**，其中 **27 个是纯停用词**（`is/to/at/of/in/an/by` 中除 `rs` 外均在 `_STOPWORDS`），**只有 2 个是内容型**：

| 查询 | 被丢弃 | 是否停用词 |
| --- | --- | --- |
| `legacy-zstd-decode` | `by` | ✅ 停用词，无损失 |
| `doc-lib-rs-rules` | **`rs`** | ❌ **真实损失** |

`rs` 的真实后果（跑真实 `extract_terms` 确认，不是模拟）：

```text
查询 "what are the rules for lib.rs in a crate"
  实际 terms: ['rules','rule','lib','crate']        ← 无 rs
索引侧 lib.rs 切出: ['lib','rs']
```

注意 `rs` **不在** `_STOPWORDS` 里，所以丢弃完全来自 `code_tokens(min_len=3)`。而 `doc_lib_rs_rules_rank_under_general = 0`、`..._under_doc_intent = 1` 正是七项上限之一——`rs` 是「Rust crate 规则文档」的**唯一判别性词元**，`lib` 本身无区分度（本仓库到处是 `lib`）。

**扩散面**：120 个 doc/skill 文件中，25 个包含 `rs` 词元。所以这不是免费改动——把它加回查询会引入 25 个文件的噪声面，**很可能重演 `stem()` 那次「指标升但符号层退化」的事故**。因此本轮不改。

## 5. 建议的下一轮（单轮单任务）

**仅做探针，仍不改生产代码**：
1. 用 `min_len=2` 跑一次 `regression_gate.py` + `known_ceilings.py`，看 `doc_lib_rs_rules_*` 两项与四列指标如何变化（四臂：现状 / 仅查询侧放宽 / 仅 `rs` 白名单 / 放宽+`rs` 权重降）。
2. 逐条对比哪道题的命中被 25 个含 `rs` 的文档抢走。
3. 只有「`lib_rs_rules` 名次前移 **且** 零已命中项丢失 **且** ceilings 不退化」才允许改生产代码。

**先定否决条件再跑**，不要跑完再解释。

## 6. 复跑

```powershell
# 完整对照表 + 不变量 + min_len 不对称
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\probe_code_tokens_fragments.py
# 证明检测器会红（注入碎片版 stemmer）
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\probe_code_tokens_fragments.py --self-check
```

## 7. 为什么这不是「没努力」

本轮回答了一个明确的技术问题，并给出了可复跑的否证：`code_tokens` **不在** `stem()` 那类缺陷的范围内。同时顺带证实了两件有长期价值的事：

1. **检测方法的教训**：子串检查对「截断型」bug 结构性失效，必须用边界对齐。这条可直接用于今后审查任何 tokenizer。
2. **`rs` 是 `doc-lib-rs-rules` 上限的一把钥匙**，但代价是 25 个文件的噪声面，不能盲改。

生产代码零改动，因此四门结果应与基线一致（见第 8 节）。

## 8. 门禁（四门全绿，实跑）

本轮**未改 `src/`**，验收门与基线 `990f29d` 完全一致：

| 门 | 结果 |
| --- | --- |
| 1. `pytest -q` | **3025 passed / 5 skipped / 0 failed** |
| 2. `regression_gate.py` | **`GATE PASSED`**（refs 18/20·4/10·2/9·4/10·0.49006；snippet 18/20·3/10·2/9·3/10·0.49006；zh 3/5；para 2/11 both=2 a_only=3 b_only=4 neither=2） |
| 3. `known_ceilings.py` | **7/7**（inventory 8 / dependency 1 / stage-gate 3 / lib-rs 0,1 / symbol零交集 3 of 6） |
| 4. 探针自检 | **`--self-check` 注入碎片时报 3 条违例，真实 tokenizer 报 0 条** |
