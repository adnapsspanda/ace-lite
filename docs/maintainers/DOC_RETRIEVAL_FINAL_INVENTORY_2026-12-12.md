# 剩余未命中总表（最终水位盘点）

2026-12-12 · MANAGER 第 34 轮 · **只盘点，零代码改动**

水位（串行实跑 `regression_gate.py` + `known_ceilings.py`）：
refs file=19/20 · section=5/10 · symbol=2/9 · answer=5/10 · mrr=0.535893；zh file=4/5 · mrr=0.357143；para both=2 a_only=4 b_only=4 neither=1；ceilings 7/7。

下表「首次丢失层」以各轮真实管线实测为准；「归档」指 lead 已登记 KNOWN_CEILINGS 或本会话裁决关闭，不再试探已否决路径。

## refs 未命中（14 行明细，含符号 7 项）

| case | 未命中列 | 首次丢失层 | 状态 |
| --- | --- | --- | --- |
| `layout-stage-gate` | file | 初始词法排名（7.5 vs 第8名 16.5–19.7；三策略恒定） | **已归档**（RANK_GAP，非索引/非通道/非 priors） |
| `doc-crate-inventory` | section, answer(lists) | 融合证据窗竞争（PY#8→FTS#20→融合#13，第29轮 lead 归档 `1f2967a`） | **已归档** |
| `doc-dependency-direction` | section, answer(direction) | 父章节 chunk 覆盖/选入（第29轮 lead 归档） | **已归档** |
| `doc-stage-gate` | section（answer 已可见） | 父章节 chunk 覆盖/选入 | **已归档** |
| `mixed-layout-gate-and-script` | section, answer(stage) | 章节选入（文件已投递，锚点未计） | 已归档（同上族） |
| `negative-weak-doc-single-evidence` | section, answer(unreachable) | 章节选入（负控样例） | 已归档（负控，不立项） |
| `negative-adjacent-section-overlap` | answer(package_name) | 文件投递后正文不可见（refs 模式 `no_visible_text_in_mode_refs`；section 已中 #9） | 已归档（模式层限制） |
| `writer-backpressure` | symbol | 语义鸿沟（`symbol_diagnostics=[]`，符号名与查询零词元交集） | **已归档**（ceilings 符号零交集 3/6） |
| `approval-digest-enforced` | symbol | 语义鸿沟（diag=[]） | 已归档 |
| `legacy-zstd-decode` | symbol | 语义鸿沟（diag=[]） | 已归档 |
| `cli-entry-assembly` | symbol | 语义鸿沟（diag=[]，`main_with` vs 查询无交集） | 已归档 |
| `approval-registry-ttl` | symbol | 语义鸿沟（diag=[]） | 已归档 |
| `mixed-approval-doc-and-code` | symbol | 语义鸿沟（diag=[]） | 已归档 |
| `jsonl-tail-policy` | symbol | 章节/文件投递后的符号身份（diag=`same_tail_different_symbol`，非零交集，唯一同文件异名） | **仍可验证窄切点**：符号身份归一判别实验（见下） |

## zh / para 未命中

| case | 状态 | 首次丢失层 | 归档 |
| --- | --- | --- | --- |
| `zh-how-does-docs-channel-load` | file 未中（zh 唯一未命中） | FTS 镜像词元层（第30轮实测：Python #47、FTS 缺席、融合 #87；镜像 unicode61 整段 vs bigram） | 窄切点验证中（lead 的 bigram 展开在途，须四门裁决；本表不预判合入） |
| `v2-reuse-crate-count`（para neither，唯一） | 两臂皆未中 | A：章节竞争（`1.6` TF>目标 `1.3`，移除实验证伪）；B：doc-self 配额（表内 #7 vs 4，放宽已证伪 `d23e2bb`） | **已归档**（双层皆关） |

para 其余为措辞敏感（a_only 4 / b_only 4），非召回缺口，不单列。

## 唯一仍可验证的窄切点（先写判别实验，不实施）

**`jsonl-tail-policy` 符号身份**：`symbol_diagnostics=['TailPolicy: same_tail_different_symbol:JsonlEventStore.TailPolicy']`——文件与符号名均已命中查询词，仅限定名归一不一致。

- 判别实验：只读核对该符号在真实管线输出中的实际 qualified_name 与真值期望，确认是否仅为 `TailPolicy` vs `JsonlEventStore.TailPolicy` 的归一差异；不得改生产代码。
- 否决条件：若实验表明差异在索引侧符号提取（非归一层）或需全局符号重命名，则否决关闭；若仅归一层单点可修，须四门串行全绿（目标前移 + 零已命中丢失 + ceilings 不退化 + mrr 不降）才允许立项。

除此之外，全部剩余未命中项均已归档，无其余可验证窄切点；doc-self 配额、章节去重、memory 等已否决路径不重提。

## 复跑

```powershell
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\regression_gate.py
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\known_ceilings.py "$env:TEMP\ceil.json"
```
