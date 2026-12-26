# S17c · W2 跨报告入组条件候选

**S17c（研究助手，不接默认）**：只在已核原卡的上下文里明确给出一次 post hoc 亚组分析说明、唯一已核结果明确以总体范围开头、原句单独说明试验入组、另一张已核卡来自有注册声明的随机对照报告时，将这条证据路径列为独立语义复核的候选。其他报告中的讨论和其他亚组效应不能提供正证。保留原始方法警示、原观察及全部旧引文；补充仍只能来自同一已核捐赠卡的原始注册与入组行。检查研究、变量和适用范围仍必须逐项独立，任意不明或角色错配都不可补引。词法规则无法排除所有隐含人群选择；`Overall`、同试验名、RCT 类型、相同数字均不单独证明范围。此路径仅为条件实验，尚未验证普适性。下方 S17b 的保守路径仍适用于没有上述条件的情形。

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
3. 仅处理一张原结果卡。要求原卡已经引用明确的摘要身份行或具名注册声明。只在其他可见卡中寻找唯一对应报告，不能按数字或卡序挑选。同名多报告、异号、混合研究、受限分析人群或竞争界限等均拒绝。在同一张已核卡上同时要求具名注册声明和 `population` 或 `conditions` 所指的入组行。多卡重复承载同一对原文时保留所有检查出处。没有注册声明的结果报告只能形成单侧身份假设。双侧声明一致也不能证明分析人群相同。
4. 一个数字标志可能含多个缺失值。这里要求恰好一个缺失值，在句子和方法行各出现一次，均有入组语境、显式界限和可解析的同单位同方向同开闭性。排除明显的区间、效应、剂量等用法。用原 `issues` 在临时别名列表上检查数字是否可定位，不生成修改后的候选。相同数值和单位仍可能属于不同变量，故三项语义状态初始始终是 `unknown`。

## S17b 的结果范围与独立复核

试验身份、混合或合并研究、明确的人群限制仍检查两篇报告的完整标题和摘要。其他可见报告的注册号冲突也可否决。对读窗外的句子只做否决检查，包括竞争入组界限。两类措辞按所在句及其证据角色处理。

- 结果报告若另有亚组描述，每处必须是可独立识别的非数值分析说明或跨组一致性描述。原卡必须只有一条已核结果原文，且该行以明确的总体范围引出观察。标题、方法、其他结果、卡片改写或 W2 句中的 overall 均不能代替它。overall survival 也不表明覆盖全体。若总体实际限于某中心、特定亚组、完成随访者等，或范围不清，弃权。
- 注册设计报告中的 among those 仅允许出现在独立的比较句中，每处都要明确指向分配或接受的治疗臂。标题、入组行、卡片主张或筛选条件中的歧义仍否决。两类例外都要求明确的试验入组依据和唯一的观察行。除待核界限外，候选句中的数值及原结果卡主张的数值都必须来自该观察行，不能借用上下文、年份或另一份报告的数字。

独立核查者仍看到原结果卡路径上的全部原文，包括亚组分析说明，以及另列的注册行和入组行。路径外的句子和设计报告的其他结果不进入请求。存在亚组描述时，分析人群指针只能落在该观察行。核查者要区分试验入组、人群进入某中心或亚组分析的条件、实际贡献该结果的人群与时相。范围修饰语可能只适用于局部人群。任何一项证据不足应答 `unknown`。三个判断和指针校验全部通过也只记录回复，仍为 `admission="not_run"`。

## 限制与测试

这是保守的英文摘要原型。最多 64 条原记录、10 个 W2 位置，每句最多一对新增原文，核查原文总长每句不超过 12,000 字符。仅覆盖部分具名注册格式、数值界限与测量单位。不支持无图、修订卡、隐式入组条件、复合范围、跨多卡拼接或泛化名称消歧。词法筛查可能漏掉自然语言冲突，也可能拒绝有效表述。输入需来自可信的固定快照，结构回放无法认证被整体一致改写的历史，回复指针一致也无法证明语义判断正确。

在仓库根目录仅用宿主 Python 执行合成单测。测试进程用空模块满足 `tantivy` 导入，构造虚构记录和检查事件，不改依赖或访问索引。

```bash
umask 077
export CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES='' GIT_ALLOW_PROTOCOL='' GIT_NO_LAZY_FETCH=1 GIT_OPTIONAL_LOCKS=0 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
python3 -B -S -m unittest discover -s research/context_witness26 -p 'test_*.py' -v
```

单测覆盖单侧和双侧注册、年龄和百分比阈值、完整 W2 与交付子集、冲突与借用、角色交换、未知回复、输入漂移和副作用。S17b 另测总体标记错位、亚组内总体、合并分析、中心限制、入组与分析混淆、独立比较句、读窗外冲突以及复核时遗漏提示行。测试里的回复只检验解析器。未验证真实语义、原生 Local/Whole、导出或效果。
