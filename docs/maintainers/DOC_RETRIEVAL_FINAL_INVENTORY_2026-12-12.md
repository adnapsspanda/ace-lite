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
| `jsonl-tail-policy` | symbol | 解析幻影已修（见下）；真实定义在 `verify.rs` 仍未入最终 chunks | **已归档**：解析误报（字段/参数类型引用被当成独立 `type`）已在通用提取层修复并通过四门；剩余为排序/选入，非身份归一 |

## zh / para 未命中

| case | 状态 | 首次丢失层 | 归档 |
| --- | --- | --- | --- |
| `zh-how-does-docs-channel-load` | file 未中（zh 唯一未命中） | FTS 词元层已修（bigram 展开合入，zh mrr 0.257143→0.357143、para neither 2→1）；剩余为排序层（目标最佳 Python #47） | **已归档**（分词断点消除，单题入窗属排序竞争） |
| `v2-reuse-crate-count`（para neither，唯一） | 两臂皆未中 | A：章节竞争（`1.6` TF>目标 `1.3`，移除实验证伪）；B：doc-self 配额（表内 #7 vs 4，放宽已证伪 `d23e2bb`） | **已归档**（双层皆关） |

para 其余为措辞敏感（a_only 4 / b_only 4），非召回缺口，不单列。

## 已验证并合入的窄切点：`jsonl-tail-policy` 解析幻影

**根因不在归一层，在索引侧通用提取**：`kind_for` 把节点类型含 "type" 的 `type_identifier` 映射为 `type`，于是字段类型、参数类型、枚举自身名称节点都被当成独立 `type` 符号发出（`JsonlConfig.TailPolicy`、裸 `TailPolicy` 参数引用等），压过 `verify.rs` 的真实枚举定义。

- 修复：通用 walker 跳过 identifier-like 节点（它们是声明内部的名称，不是声明本身）。
- 真值修正：`TailPolicy` 的定义文件是 `crates/session-store/src/verify.rs`（`jsonl/mod.rs` 只是 import 后使用），`SymbolSpec.path` 已随之更正；`files` 保持问句对应的使用文件不变。
- 结果：幻影条目消失，真实定义唯一；四门通过且指标提升（refs mrr 0.535893→0.582917、snippet section 4→5），零回退。该用例 symbol 列仍未命中，因为真实定义在最终 chunks 中仍未被选入（排序/选入层），故归档为排序残余，不再以身份归一立项。

除此之外，全部剩余未命中项均已归档，无其余可验证窄切点；doc-self 配额、章节去重、memory 等已否决路径不重提。

## 复跑

```powershell
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\regression_gate.py
.\.venv\Scripts\python.exe -X utf8 artifacts\doc_retrieval_replay\known_ceilings.py "$env:TEMP\ceil.json"
```
