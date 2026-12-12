# 词干截断：旧规则把真实词切成了不存在的碎片

2026-12-12 · 起点 `faa2c6f` · 承接停用词补齐轮的后续候选

**旧 `stem()` 对所有以 `es` 结尾的词都剥两个字母，把真实词切成不存在的碎片：`crates→crat`、`rules→rul`、`named→nam`、`decoded→decod`。** 这些碎片作为查询词参与子串匹配，命中无关路径。修复后两项上限突破：inventory 全池 **15→8**，符号零交集 **5→3**，门禁六列零回退。

## 1. 缺陷

旧规则（`terms.py` 内部 `stem`）：

```python
for suffix in ("ing", "ed", "es"):
    if token.endswith(suffix) and len(token) > (len(suffix)+2):
        return token[:-len(suffix)]
```

问题出在 `es` 分支：它对**所有** `es` 结尾的词剥两个字母，但英语里 `es` 只有在词尾为 `s/x/z/ch/sh` 时才是真复数后缀（`classes→class`）。普通复数只加 `s`，剥两个字母就把词根也切掉：

| 原词 | 旧变体 | 正确单数 | 实测误命中 |
|---|---|---|---|
| crates | **crat** | crate | `.scratch/` 15 个无关文件 |
| rules | **rul** | rule | — |
| files | **fil** | file | （集成测试曾把 `fil` 写成期望） |
| named | **nam** | name | — |
| decoded | **decod** | decode | — |

## 2. 先证伪了「删变体」这条粗路

manager 上轮的猜想是「变体纯属噪声，删掉即可」。我先试了**完全不产生变体**：

```text
refs:     file 18->17  symbol 2->1  mrr 0.490060->0.414643
          丢 mcp-child-reaping(symbol) 与 legacy-zstd-decode(file)
```

**变体承载真实召回**：`kill`（源自 killed）、`reap`（源自 reaped）正是这两题的命中词。删变体等于删信号，所以这条路被门禁否决并回滚。

结论收窄为：**变体要留，但必须是真实词，而不是截断碎片。**

## 3. 修复

三处规则改动，都在 `stem()` 内：

### 3.1 `es` 只在真复数后剥两字母

```python
if token.endswith("es") and len(token) > 4:
    if token.endswith(("sses", "xes", "zes", "ches", "shes")):
        return token[:-2]      # classes -> class
    return token[:-1]           # crates -> crate, rules -> rule
```

`rules` 长度为 5，阈值取 `>4` 才能覆盖——这是一个可验证的边界，单测里固定。

### 3.2 `ing/ed` 后恢复静默 `e`

`named→name`、`decoded→decode`：剥后缀后若以「辅音+元音+辅音」结尾且末辅音不在 `wx y`，补回 `e`。`reaped→reap`（末尾 `ea` 为元音）正确地不补。

校验输出：

```text
how many crates are there really        -> ['crates', 'crate', 'really']
what are the rules for lib.rs...        -> ['rules', 'rule', 'lib', 'crate']
why can the core crate not be named...  -> [..., 'named', 'name', ...]
how are old compressed...decoded...     -> [..., 'compressed', 'compress', 'decoded', 'decode', ...]
how classes are laid out                -> ['classes', 'class', 'laid']
```

## 4. 效果

四模式门禁全绿，四列命中不变，`mrr` 维持 0.490060。**但两项上限记录被突破**（上限复核脚本在第一时间报红，这正是它存在的目的）：

| 上限 | 旧值 | 新值 |
|---|---:|---:|
| `docs_crate_inventory_full_pool_rank` | 15 | **8** |
| `symbol_cases_with_zero_token_overlap` | 5 | **3** |

即：原来判为「零词元交集」的 6 道符号题里，有**两道其实是有交集的**，只是交集被截断碎片掩盖了。`KNOWN_CEILINGS` 的字典与文档已同步更新为新水位。

## 5. 测试

| 项 | 结果 |
| --- | --- |
| 新增词干参数化用例（5 组） | 编写时先红 1 项（`rules` 长度边界），改阈值后绿 |
| 集成测试 `test_extract_terms_plural_stemming` | 原断言 `fil in terms` 是在断言旧 bug，已更新为 `file in terms and fil not in terms`；字节补丁改动，避免整文件行尾膨胀 |
| 红绿验证 | 回滚 `terms.py` 后 5 项红（4 词干 + 1 集成），装回全绿 |
| 全量 | **3005 passed / 5 skipped / 0 failed** |
| 四模式门禁 | `GATE PASSED`（refs/snippet/zh/para） |
| 上限复核 | 7/7（新水位） |

## 6. 经验（本系列第四次，同一形状）

| 轮次 | 缺陷位置 | 方向 |
|---|---|---|
| 停用词污染 | 查询**输出**侧 | 过滤噪声 |
| 疑问词缺失（英/中） | 查询**输入**侧 | 补齐信号 |
| 停用词表不一致 | 两张表**之间** | 对齐 |
| **词干误切** | **信号的构造**本身 | **修正构造** |

前三者都是「词对不对」的粗粒度问题；这一轮是「词怎么被造出来」的问题。**在查词表之前，先查生成规则。**

## 6b. 同一规则的剩余分支（一并修复）

复核 `stem()` 剩余分支时又发现两处同类误切，与 `es` 分支同日一并处理并经门禁验证：

- **`ies` 阈值漏掉 5 字母词**：旧条件 `len > 5` 使 `flies` 走到普通 `s` 分支得到 `flie`。改为 `len > 4` 后 `flies→fly`。
- **双写辅音未归一**：`running→runn`、`stopped→stopp` 不是真实词。剥 `ing/ed` 后若以双写辅音结尾（且不是词根天然双写 `ll/ss/zz` 等），去掉一个：`running→run`、`stopped→stop`，而 `called→call`、`filling→fill` 保持不变。

验证：新增 3 组参数化用例（`flies→fly`、`running→run`、`called→call`），回滚 `terms.py` 后 2 项红（`called→call` 在旧规则下本就正确，为防退化保留）。四模式门禁复验全绿，指标与上节相同（mrr 0.490060）。

`status→statu` 一类的截断仍存在于下游：输入词 `status` 本身（len>5、结尾 s 非 ss）会产生变体 `statu`。它与原词共存且未造成门禁回退，本轮不扩大改动面，记为已知残留。

## 6c. 第二批碎片：静默 `e` 与 `ied` 未恢复

复核第一批修复时，MANAGER 另找到 6 个非词碎片，我逐词复现确认存在：

```text
changed→chang   copied→copi   carried→carri
applied→appli   argued→argu   reused→reus
```

并扩散到 `queued→queu`、`housed→hous`、`agreed→agre`、`freed→fre`、`judged→judg`、`increased→increas`。

根因三类：

1. **`ied` 未回到 `y`**：`carried→carry`、`copied→copy` 需要先剥 `ed` 再把 `i→y`。直接检查原词尾 `ied`，而非剥后的词尾（否则 `lied` 一类会被误判）。
2. **静默 `e` 规则只认 CVC**：`reused` 剥后为 `reus`，末尾 `s` 的前一字母 `u` 属元音，第二位 `e` 又是元音，旧 CVC 条件不成立。而词根 `reuse` 本就以 `se` 结尾，`ed` 前的原词尾是 `sed`。同理 `changed/managed/agreed` 的原词尾为 `nged/ged/eed`。
3. **`ued` 形**（argued/queued）：剥后以 `u` 结尾，旧规则把 `u` 当辅音排除。按原词尾 `gued/qued` 判定恢复。

修法仍只在 `stem()` 内：先按原词尾判 `ied` 与静默 `e` 形（`nged/sued/used/ued/gued/qued/eed`，及 `ced/ged`），再走 CVC。**保持不误伤的既有正确词**：`based→base`、`reaped→reap`、`called→call`、`shared/cared→share/care` 实测均正确。

验证：新增 8 组参数化用例；回滚 `terms.py` 后 8 项红、装回全绿。四模式门禁复验全绿，指标不变（mrr 0.490060）。**结论与上一批相同：碎片是噪声，但「删变体」已被证伪，正确做法是让变体成为真实词。**

附带发现的残留（本轮不处理，避免扩大改动面）：`status→statu` 类截断仍在（输入词 `status` 本身 len>5 且以 s 非 ss 结尾会产生变体）。它与原词共存且未见门禁回退，记为已知残留。

## 6d. 第三批：`-ses` 复数与 `-sis/-tus` 单数

系统扫描剩余生成规则时又发现两类：

```text
statuses -> statuse    viruses -> viruse    focuses -> focuse
opuses   -> opuse      status   -> statu     analysis -> analysi
```

根因：
- **`-ses` 复数被当成普通 `es`**：`statuses` 剥一字母得 `statuse`（非词）。但**不能一律剥两字母**——`responses` 剥两字母得 `respons`，而 `respons` 正是符号题 `enqueue_response` 的命中来源（旧行为）。所以只对**单数以 `-us` 结尾**的词剥两字母：`tuses/ruses/cuses/puses/suses`（statuses/viruses/focuses/opuses/…），其余 `-ses` 仍只剥一个 `s`（responses→response、cases→case、causes→cause）。
- **`-sis/-tus` 单数被 `s` 分支误剥**：`analysis→analysi`、`status→statu`。这两类词的单数本就以 `s` 结尾，不剥。

**这一步的关键教训**：第一版我写的是「所有 `-ses` 且剥后长度≥4 就剥两字母」，门禁绿、全量绿，**但 ceilings 报红**——`symbol_cases_with_zero_token_overlap` 从 3 回到 4。原因是 `responses→respons` 的交集丢了。**"pytest 全绿 + gate 全绿"仍可能带着符号层退化，只有 ceilings 抓到了。**

## 7. 交付物

- 生产改动：`src/ace_lite/index_stage/terms.py`（`stem()` 三处）
- 测试：`tests/unit/test_stopword_table_agreement.py`（+5 参数化）、`tests/integration/test_orchestrator.py`（断言更正，字节补丁 +4/-1）
- 探针：`probe_truncation_variants.py`、`probe_truncation_strip.py`（结论保留：删变体被门禁否决，勿重试）
