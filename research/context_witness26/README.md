# S17 · W2 跨报告入组条件候选

研究问题发生在完整 Writer 候选生成后、Local 之前。原句只引了结果卡，另一篇报告的已核卡可能同时给出注册声明和入组方法。`_writer_contract.issues` 只做数字溯源，同值可以出现在完全不同的字段。S17 只把两条可追溯的原文指针列给独立核查者。它不判结果真伪，不改句子、顺序、原引用或默认流程。

## 纯函数接口

在有原生 medharness 依赖的仓库根目录导入。传入同一次运行的 State 和整个 `full_writer` 摘要。

```python
from research.context_witness26 import propose, request, validate

audit = propose(state, summary)
for proposal in audit["proposals"]:
    position = proposal["position"]
    sent = request(state, summary, position)
    if sent is not None:
        system, data, schema = sent
        # 主会话另行获取独立回复，保留原始 sent 三元组。
        # review = validate(state, summary, position, sent, parsed_reply)
```

- `propose` 返回 `status`、`proposals`、`abstained`。输入结构或投影漂移时整批 `invalid_input`，带 `reason`。只处理原 flags 恰为 `["unlocated_number"]` 的位置。逐句拒绝时在 `abstained` 记录位置和首个结构原因，其他位置不受影响。无提案为 `abstain`。
- 每个 `pending_semantic_review` 保留完整 W2 的 1 起算 `position`、原样 `candidate`、`uses` 和原 flags。`additions` 单列注册行和方法行的原文 ID，`aliases` 是所涉原文 ID 到 Writer 别名的反查表。用 `state.spans[sid]` 逐行校原文。`origin`、`donors` 列出原卡位置、报告、结果和上下文、1 起算的读取、图和检查事件号，可在 `state.events[n-1]` 核对。`identity` 标注单侧或双侧具名声明。`condition` 中的 `claim` 与 `excerpt` 分别指向原候选句和方法行，偏移为 Python 字符索引，左闭右开。
- `request` 对不存在或已弃权的位置返回 `None`。其余返回 `(system, data, schema)`。所有角色共用同一份 ID 菜单，允许 `unknown`。只呈现该句、原引文、额外两行、报告键、视图和请求标识。题面、角色答案、其他卡的结果、检查意见和下游状态不进入请求。
- `validate` 接收原请求及已解析的回复字典。外部解析时应拒绝重复 JSON 键。它从原输入重建请求，核对字段、请求标识、原文角色、条件短语位置及界限。身份、条件、同一分析人群任何一项冲突或未知都弃权，指针错配或请求漂移也弃权。三项均报告匹配且指针一致时仅返回 `review_recorded` 和对应记录。所有路径均为 `admission="not_run"`。不调用模型，不提供自动合入接口。

## 证据与拒绝边界

1. 只读摘要的 `original`、`uses`、`candidate`、`flags`、`aliases`、`excluded_positions`，以及 State 的 `docs`、`spans`、上游事件。用 `Harness.spans_of` 重切，按 `full_writer.project` 重建单报告卡及排除位置，用 `expand` 逐句核对引用顺序并重算全部 flags。不依赖 `State.answer`、`State.evidence`、W3、Local 或 Whole。只支持能从原 uses 精确展开的普通投影，其他机制另加引用导致的漂移也会拒绝。
2. 读取到首个 `scope_pool` 为止，仅可用其 `new_reports` 复原 U 地址。缺少该事件时在 scope 选择、合并或 Writer 入口停止。对两侧重放原 reader 窗口和 `study_binding.graph`，要求同报告、原文地址、身份、注册、角色边及 finding 绑定一致。只认精确匹配卡文和有序路径的明确成功 `report_check` 或未修订 `study_check`。分别重跑原 guard 或按 P/U 地址重放 witness，存在方向检查时也复核。重复证据必须同意结果和上下文的划分。未引用行只能校验来源或否决冲突。
3. 仅处理一张原结果卡。要求原卡已经引用明确的摘要身份行或具名注册声明。只在其他可见卡中寻找唯一对应报告，不能按数字或卡序挑选。同名多报告、异号、混合研究、显式亚组或竞争界限等均拒绝。在同一张已核卡上同时要求具名注册声明和 `population` 或 `conditions` 所指的入组行。多卡重复承载同一对原文时保留所有检查出处。没有注册声明的结果报告只能形成单侧身份假设。双侧声明一致也不能证明分析人群相同。
4. 一个数字标志可能含多个缺失值。这里要求恰好一个缺失值，在句子和方法行各出现一次，均有入组语境、显式界限和可解析的同单位同方向同开闭性。排除明显的区间、效应、剂量等用法。用原 `issues` 在临时别名列表上检查数字是否可定位，不生成修改后的候选。相同数值和单位仍可能属于不同变量，故三项语义状态初始始终是 `unknown`。

## 限制与测试

这是保守的英文摘要原型。最多 64 条原记录、10 个 W2 位置，每句最多一对新增原文，核查原文总长每句不超过 12,000 字符。仅覆盖部分具名注册格式、数值界限与测量单位。不支持无图、修订卡、隐式入组条件、复合范围、跨多卡拼接或泛化名称消歧。词法筛查可能漏掉自然语言冲突，也可能拒绝有效表述。输入需来自可信的固定快照，结构回放无法认证被整体一致改写的历史，回复指针一致也无法证明语义判断正确。

在仓库根目录仅用宿主 Python 执行合成单测。测试进程用空模块满足 `tantivy` 导入，构造虚构记录和检查事件，不改依赖或访问索引。

```bash
umask 077
export CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES='' GIT_ALLOW_PROTOCOL='' GIT_NO_LAZY_FETCH=1 GIT_OPTIONAL_LOCKS=0 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
python3 -B -S -m unittest discover -s research/context_witness26 -p 'test_*.py' -v
```

单测覆盖单侧和双侧注册、年龄和百分比阈值、完整 W2 与交付子集、冲突与借用、角色交换、未知回复、输入漂移和副作用。测试里的回复只检验解析器。真实语义、原生 Local/Whole、导出及效果仍需主会话另行实测。
