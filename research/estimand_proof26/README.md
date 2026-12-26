# 已核结果 → Writer 限定条件的来源诊断

`prepare(state, summary)` 读取同一次运行的内存快照，返回独立副本。只需
`state.docs`、`state.spans`、`state.events` 和完整 Writer 摘要的
`original`、`aliases`、`excluded_positions`、`uses`、`candidate`、`flags`。
有 `first_draft` 时一并传入。目标始终是完整 `candidate`，即有补全时的 W2，否则为 W1。
不读取交付答案、题面或下游裁决，不发请求、补引、改写或准入。

在仓库根目录可用虚构样例查看返回结构。测试模块只为空缺的索引依赖提供导入桩。

```python
from research.estimand_proof26.test_proof import example, REG
from research.estimand_proof26 import prepare

state, summary = example("U", name="", registration=REG)
audit = prepare(state, summary)
item, = audit["positions"]
assert item["uses"] == ["U1"]
proof = item["proof"]
assert proof["candidate_id"] == "U0R0" and proof["identity"] == "unknown"
assert proof["effect_id"] == proof["result"][0]["id"]
assert "per-protocol" in proof["context"][1]["text"]
```

- 复用 `context_witness26.provenance.project`，重新切分原文，校验所有卡、排除位置、别名、逐句展开和 flags。初稿也必须等长同路径。整批结构漂移返回 `invalid_input` 和空 `positions`。
- 投影有效时按原序列出所有位置、原句、uses、flags 和可选初稿。每项有 `proof` 或弃权 `reason`。至少一项有证据时为 `ready`，否则为 `abstain`。只处理该句恰用一张卡的情形。位置和事件号均从 1 开始，事件可用 `state.events[n-1]` 核对。
- `proof` 保留原卡位置与原文、报告键、检查阶段和事件指针。按原序分别列出 `result`、`context`，两者相接恰为原引文路径。只有结果能提供 `effect_id`。分析集可写在已引上下文中。程序不提取、补全或判定限定词。
- `study_check` 要求唯一未修订的成功检查、原生 `study_pick` 顺序与图中原 finding 一致，重放 witness 和已有方向检查。`study_binding.bind` 的 P 两个序号从 1 开始。`scope_synthesis.prepare` 的 U 两个序号从 0 开始，要求 `scope_selection.papers` 与 `scope_pool.new_reports` 完全一致，先按全名单编号，再考虑已读、已核状态。Writer 卡号另计。`report_check` 单独重放读取后、建图前的直接检查，依赖事件中明示的结果和上下文，不赋予图选择编号。
- 两条路径都核验唯一读取窗口和原生图。具名图仅标记 `named_map`。匿名图只在原报告中有唯一、完整且在读窗内的注册声明时允许，身份仍为 `unknown`。仅支持部分 NCT 和 ISRCTN 声明。也接受整句、明确主语为本研究的注册声明，和完整的 ClinicalTrials.gov registry 标签；注册库与编号必须一致，不能有否定或其他归属。标题、完整摘要及匿名报告中已有的其他段落可否决冲突。未引注册行不会出现在证据里。没有跨报告链接入口。

## S20c：分开取证，不把核验结论当作证据

`fields.requests(item, summary)` 只接受前述已核位置，按报告、卡和 Writer 两版生成三组独立输入。`validate` 核对字段、地址与逐字见证，然后比较 event counting 和 analysis set；没有假设缺失字段一定需要修订。`not_stated` 是模型判断，逐字匹配不证明完整性或语义正确。`propose` 仅在具名图的两个见证一致，且同一计数修饰词和相邻端点唯一时重用 S19b 的纯机械核验，既不取旧模型结论也不运行核验模型。分析集、未知归属、多项改动、无法绑定均不自动修订；仍需独立 Local、Whole、导出与评测。无生产接入。

## 边界与测试

沿用 `estimand_guard26.review._observation` 的比值或邻接带标记置信区间的点估计，要求结果、原卡和候选的解析值相同。保留原精度，容许区间显示标点差异。区间残缺、比值和区间之间有多个数、引用路径上重复命中等情况可弃权。统计量匹配无法证明端点、人群、比较方向或语义相同。词法筛查可能误拒或漏掉多研究表述。需要可信、完整的上游快照，无法识别整个历史和原文被一致改写、或摘要被一致预筛的情况。

```bash
umask 077
export CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES='' GIT_NO_LAZY_FETCH=1 GIT_OPTIONAL_LOCKS=0 GIT_ALLOW_PROTOCOL='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
python3 -B -S -m unittest -v research.estimand_proof26.test_proof
```
