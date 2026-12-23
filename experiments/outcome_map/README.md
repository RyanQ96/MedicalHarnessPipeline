# 00 → 01 · Writer 的可选路径诊断

基于原件清单 `f00c72d0…`。仅改新目录的 `outcome_bridge.py`，原两种提示、schema 和默认 `off` 不变。单元回归只用合成数据。未接入线上调用，未读取封存回答。

## 挂接点

沿用 plain P1（inline off、uses_first、preserve_explicit、menu/rebind off）。在首次 write 返回之后、field_order / uses 摘要和 binding 之前，对同一次可选重写的原始响应选用一个解码入口。

```python
from outcome_bridge import prepare

req = prepare(payload, first_draft, variant=variant)  # 省略 variant 则返回 None
if req is not None:
    if inspect_paths:
        draft, expected_rows, diagnostics = req.decode_with_diagnostics(raw_json)
    else:
        draft, expected_rows = req.decode(raw_json)
```

两入口共用原始校验与绑定，非法响应抛出 `Invalid`。诊断入口只解析一次。只将前两项交给原协议校验与绑定对照。沿用原始 sources，每次都要对实际组合重跑 Local 和 Whole。诊断不加证、不改句、不触发重写或策略选择、不参与放行和旧票复用。如后续改句，记录只对应改前版本。

**已有合法解析结果**时，可独立调用下面的只读入口。传原始单个 case，保留 map、sentences 和键顺序。活动集合取自本次第一稿，不能从最终句或 map 反推。

```python
from outcome_bridge import diagnose

diagnostics = diagnose(
    case,  # {"map": [...], "sentences": [...]}
    active_ids=["a", "b", "c", "d"],
    paths_by_report={"R": {"a": ["1"], "b": ["2"], "d": ["1", "2"]},
                     "S": {"c": ["1"]}},
)
```

## 如何读记录

- 每条有右侧的 map 单独返回一项。用从 0 开始的 `map_index` 区分重复标签，单侧条目跳过。每卡限一份报告，两侧报告必须不同。同报告可在不同结局承担不同角色。
- `left/right` 各含 report 和去重排序的 planned_lines。只按 **(report, source ID)** 精确匹配。示例中 d 可覆盖 a+b，S 的 1 不能替 R 的 1。完整路径包含原有标题 ID，仅用于绑定核对。题目、标题和 map 均无科学证据效力。
- `missing_lines` 对照所有实际句子的引用并集。每侧 coverage 取 full、partial、absent 或 unknown。absent 指整侧没有一条计划行出现。partial 有可能只保留了背景行。
- `both_report_rows` 是同句出现双方报告的句子索引（从 0 起），`full_rows` 是其中单句覆盖双方全部计划行的索引。跨句不拼接。空数组表示确定无匹配，null 表示无法判定。未解析路径的行列入 `unknown_rows`，其他已证实的匹配仍保留。
- 每句最多两张不同活动卡，因此每侧必须各有一张同报告卡覆盖本侧全集。允许原文 ID 超集，忽略非活动卡。budget 为 `fits` 时，`example_pair` 仅给出按左右侧、各取字典序首个的存在性例子。完整映射下无解才记 `over_budget`。路径缺失、归属冲突等妨碍判断时记 `unknown`。
- 每项最多一个复核提示。确认整侧消失优先给 `check_absent_side`，否则仅在可装下且没有完整同句覆盖时给 `check_joint_expression`。存在未映射的实际句时不提示。分项叙述和跨句比较都可以合理，超预算本身不触发提示。
- `expression` 始终为 `unknown`。原协议没有逐句到结局的语义绑定。同句可命中多个结局的路径，无法据此确认提及、比较、归因或结论成立。以上预算仅针对完整计划原文，不能推断科学表述最少需要几张卡。

## 本地复核

```sh
/usr/bin/python3 -B -m unittest -v test_outcome_bridge test_routing
sha256sum -c SHA256SUMS
sha256sum SHA256SUMS
```

原 14 项和新增 14 项。新增覆盖 48 种排列及 162 组独立枚举对照。原样保留 `project_six.py` 仅供旧测试导入合成字典构造函数，无需运行其主程序。
