# S22 · 在 W1 前保留每张卡的证据角色

V1 Question-conditioned Study Map → Writer 的离线适配器。原生
`full_writer.project(state)` 按 `state.answer` 的最终输入顺序生成单报告卡。
核验时分开的结果与上下文到了这里已经合并为 `source_ids`。本模块在这个边界
重放逐卡来源，供显式选择的 W1 请求使用。没有执行、准入、生产接入或默认配置改动。

## 接口

在仓库根目录调用。以下示例只用内存里的虚构材料。测试模块为可选的索引依赖提供临时导入桩。

```python
from research.writer_lineage26.test_lineage import fixture
from research.writer_lineage26 import BASELINE, project, render
from medharness import full_writer

state = fixture()
native = full_writer.project(state)
view = project(state, native=native, option=dict(BASELINE))
assert view.native == native
payload, aliases, excluded = view.native
for item in view.inventory:
    if item.proof:
        card = payload["cards"][int(item.card[1:]) - 1]
        proof = item.proof
        assert list(proof.result + proof.context) == card["source_ids"]
    else:
        assert item.reason

control = render(view)
alternate = render(view, lineage=True)
system, data, schema, wire = alternate
assert schema == control.schema
```

- `project(state)` 只需 `question/docs/spans/events/answer` 五个属性。调用方须提供同一次运行中
  W1 前的真实原卡及可信、有序、未经筛选的上游历史。保留事件槽位，允许无关事件只留
  `stage`。不用 Writer 摘要、草稿、下游判决或将来的 `uses`。无法检测原文和历史被一起改写，
  也无法仅凭五个属性鉴别调用方是否传入了错误时点的答案。
- 总是重新调用原生投影。可选的 `native` 必须是按原始顺序保存的完整
  `(payload, aliases, excluded)` 元组。过期的卡、原文、别名或排除位置触发 `ValueError`。
  可选的 `option` 固定为 `enabled=True`、`order="uses_first"`、`revision="preserve_explicit"`、
  `outcome_map="off"`、`relation_completion=True`，不接受额外开关。
- 返回冻结的 `Projection`。每次读取 `view.native` 都得到独立副本。别名方向为
  `S → 原文 ID`。跨报告行保持原生排除，位置从 1 开始。`view.inventory` 按原生 U 卡顺序
  给出 `card`、`original_position`，以及 `proof` 和 `reason` 中恰好一项。审计可用
  `dataclasses.asdict(item)`。不把审计表当作后续请求输入。
- `render(view)` 返回对照，`render(view, lineage=True)` 返回候选。二者均为
  `Request(system, data, schema, wire)`，`wire` 是 `_writer_contract.wire("write", ...)`
  产生的完整原生请求字节。使用原生 B schema 和限制。每次渲染独立，修改返回的字典不会
  回写快照。没有可用角色时请求与对照逐字节相同。没有单报告卡时，两臂均返回 `None`。

## 证明与弃权

1. 复用 `estimand_proof26.provenance.prefix`，取首次 `scope_review` 或 `scope_pool` 前的事件，
   从对应 `scope_pool` 只取 `new_reports` 复原名单。不读评审内容。普通核验只接受
   `response` 含 `supported` 和 `reason` 两个键，仅取严格布尔值，重放时将原因固定为
   空串，不访问原原因值。缺少支持位、额外响应字段、需要方向选择等其他证明格式均弃权。
2. 用原卡逐字文本和有序完整路径匹配唯一直接检查。复用
   `estimand_proof26.provenance.checked` 重切报告读取窗口，核对来源和图、成功状态、空
   flags 和原生见证。`report_check` 必须在读取后、建图前，按明确的结果及上下文重放，
   无须在图中另有同名 finding。`study_check` 要求未修订，按原生图、实际
   `study_pick` 及连续检查顺序重放，包括见证自动附上的已引上下文。
3. 初批 `P1R1` 两维从 1 开始。二次 `U0R0` 两维从 0 开始，要求 `scope_selection.papers`
   与 `scope_pool.new_reports` 一致。先保留全名单位置，再考虑已读和已有核验的报告。
   不用 Writer 的 U 卡号反推检查编号。批次依赖损坏可使同批证明失效，独立可重放的检查仍保留。
4. `proof` 包含报告键、阶段、从 1 开始的读取、建图、检查事件号，study 路径另有选择事件号
   和候选地址。只有图的身份边已经在本卡中时才记录 `map_identity_alias`，它只是线索。
   报告键和标题不能认证试验身份，`trial_identity` 保持 `unknown`。不跨报告连接或补引。
5. 只给有证明的原卡附加 `source_roles={via, result, context}`，其中 `via` 为检查阶段，
   另外两项只含本卡已有别名。原卡文本、所有来源及顺序不变。未匹配、重复、冲突、修复、
   仅有标题、仅有其他阶段记录等卡保持原样。没有检查通过标签，也不删改任何后续证据。
   角色描述上游划分，不认证临床含义。一个结果组可以有多项观察或仅有设计事实。
   不解析统计量，不指认某一行必然给出效应。提示要求只用明确关联的上下文解释所选估计，
   区分研究、比较臂、人群和分析集、结局、计数、时间、效应及不确定性，允许省略无关细节。

## 离线回归

```bash
umask 077
export CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES='' GIT_NO_LAZY_FETCH=1 GIT_OPTIONAL_LOCKS=0 GIT_ALLOW_PROTOCOL='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
python3 -B -S -m unittest -v research.writer_lineage26.test_lineage
```

在基线 `5a442045137a52bdbcc8bfcbf005ced6505cfd9d` 上，以上 `fixture()` 的原生请求
SHA-256 可用于核对重放。对照为 `d71654e1db232e0495389364b3c44da6c348cb5fc6f519cf2d9f8ee4f124e35a`，
候选为 `810db27e6957ed917ff97aeb0fb4b966b73cc665c9c8cf02298242b8dad577da`。
这些测试只检查虚构输入的结构与序列化。真实历史复核、覆盖率、成本、请求预检及是否接入和运行均由 00 独立决定。
