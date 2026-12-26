# S21 · 已核原卡到 Writer 的事件计数限定词比较

这个离线模块只构造一对待比较的答案，核对一次新裁决。它不发请求、不修改输入、不接入生产流程。
字面缺词只能触发比较。跨句已说明、等义表达、证据不足或含义冲突都不能据此补词。

## 接口

从 `research.estimand_pair26` 导入 `prepare` 和 `validate`。输入是同一次运行的内存快照。

- `state` 提供 `docs`、`spans` 和 `events`。`summary` 必须保留 `original`、`aliases`、`excluded_positions`、`uses`、`flags`、完整 `first_draft` 和完整 `candidate`。两版逐句同路径。不要传筛选后的残稿。
- `prepare(state, summary)` 只有在全答恰有一个安全候选时才返回 `status="ready"` 和一个含 `system/data/schema` 的 `request`。其余返回 `status="abstain", request=None`。准备阶段不交付补丁。
- `data.position` 从 1 开始。`report.result` 和 `report.context` 按原路径列出原始 ID、视图和全文片段。`card` 保留 Writer 卡号、原卡位置、原文和路径。`first_draft`、`options.A`、`options.B` 都是完整有序句列，共用逐句 `uses`。按目标文本的 SHA-256 排序分配字母，`current` 标记未改的完成稿。另一版仅在该位置插入一词和一个空格。
- `validate(state, summary, sent, reply)` 接收完整原请求和已严格解析、无重复键的 JSON 对象。重建请求，比较结构与规范 JSON，核对绑定 `case`、封闭字段、枚举、角色和票决。返回 `status`、`proposal` 和恒为 `"not_run"` 的 `admission`。`keep` 和 `abstain` 的 `proposal` 均为 `None`。无效或过期输入一律弃权。
- 仅 `proposed` 返回只读映射。字段为完成稿的一基 `position`、原句中从零开始的 Python 字符偏移 `start`、精确 `insert`，以及保持原顺序的元组 `uses` 和 `spans`。在该偏移移除插入串即可撤销。补丁由程序重新定位，回复无权指定文本、偏移或引文。

## 两道检查

1. 复用 `estimand_proof26.prepare` 重放投影、具名图和原始直接检查。只接受目标句单卡、单个直接结果、同一估计且目标无机械标记的路径。只读取证明原卡已核所必需的上游信息。原检查理由、以往字段判断、下游核验、交付答案均不进入裁决。原结果与原卡必须唯一共享 `first`、`recurrent` 或 `total` 之一及紧邻的完整端点短语。初稿与完成稿都必须保留同一短语和估计，不含这些字面修饰词。再对插入后的文本重查锚点、Writer 标记和来源约束。
2. 新裁决须把估计和计数依据分别指向直接结果，把卡上依据指向实际卡号。两处计数规则须与插入词一致。初稿和未改稿均须明确为 `under_specified`，另一版须为 `explicit`。所有检查均须为 `yes`，包括同一观察、实质遗漏、整句支持、研究与臂序、人群、分析、时间、端点、估计与方向、不确定性、仅改计数含义、语法及解释唯一。优胜票和选择票必须同时指向修改版。即使满足这些条件，也只得到待独立 Local 和 Whole 核验的建议。

## S21b · 有两臂计数的论文

另一条比较通道接受分臂人数及百分比。原报告和原卡的组名、顺序、各组百分比、同一比值与区间须分别一致。要求原卡与原文共享包含修饰词的完整事件短语，W1/W2 唯一保留同一端点，且 W2 仅在尾部追加同序的臂比较；复用既有局部限定条件锚点检查。组名顺序不是效应方向的证明；仍需配对语义审核、Local 和 Whole。只兼容部分英文表述，不适用于任意事件、双臂标签、计数或改写。新增 `test_groups.py` 包含虚构的合同正反例，不是模型裁决。

## 限制与测试

只覆盖部分英文句式。要求冠词后至少两个端点词，保留前置比较短语，估计在句末，沿用原解析器对比值或带标记置信区间的点估计的限制。额外数量（包括分臂计数）、重复点值、复杂并列、部分标点或语序变化会导致弃权。数据在加入 `case` 前超过 24,000 个 UTF-8 字节时整对弃权，绝不截断。

程序无法穷尽隐含否定、修饰范围、跨句等义或臂归属。需要可信完整的快照与新裁决。`case` 用于发现漂移，无法认证调用来源、识别一致伪造或禁止相同输入被重复使用。这里没有语义效果或上线收益的测量。

在仓库根目录运行虚构单测。测试复用原测试夹具的索引导入桩，只检查结构、可逆性和独立拒绝条件，不构造裁决回复，不运行模型或准入。

```bash
umask 077
export CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES='' GIT_NO_LAZY_FETCH=1 GIT_OPTIONAL_LOCKS=0 GIT_ALLOW_PROTOCOL='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
python3 -B -S -m unittest -v research.estimand_pair26.test_pair
```
