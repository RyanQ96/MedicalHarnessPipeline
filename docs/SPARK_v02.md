# Learning the Value of Evidence for Scientific Synthesis
## From Identifying Missing Warrants to Adaptive Evidence Acquisition

**NIH–NLM SPARK PubMed/PMC Task 2 · Competition and research plan v0.2 · 2026-12-10 ET**

本版取代 v0.1 的执行顺序。第一交付物是能独立完成全部问题、可复现且有竞争力的参赛系统。第二交付物是对其中一个可替换模块的可信研究。预算、超参、分工和内部验收门槛均为建议。暂无实测端到端成绩。

## 1　项目决策

**同一套系统，两项独立成功标准。** 比赛首先争取进入 Phase 2，再争取尽可能高的最终排名。论文要证明在相同检索器、reader、writer、候选动作和预算下，哪部分增益来自学习证据价值。只报告实际可核实的官方排名或入围情况。如果最佳提交没有用 learned policy，就分别报告正式系统和后续研究版本。保留每个 run 的不可变配置及输出摘要。

冻结前建议 70% 工时用于 corpus、retrieval、reader、scoring、submission，20% 用于 deterministic warrants 和分支日志，10% 用于小规模学习试验。数据与部署、标注与答案质量并行。单人时优先确保 S0 完整提交。

**对 side review 的更新。** 保留用户选择的题名。MES 与 EVIRAG 已覆盖很多综合和分歧处理能力。DIVA 涉及决策相关的信息价值，DACG 涉及检索漂移和停止，SciConBench 区分复述综述与独立综合。主假设收窄为，在相同工具和预算下，显式表示某个推论缺少什么依据、该推论与问题的关系、依据的可获得性，能否更准确预测行动对整份开放式答案的净改进？不宣称首创。

## 2　规则与依赖

依据上传的 Task 2 PDF 第 2–10 页、JSONL、[NIH 公告](https://www.nih.gov/challenges/semantic-precision-ai-retrieval-knowledge-spark-pubmedpmc-challenge)及[门户](https://repository.niddk.nih.gov/data-challenge/challenges/199)。维护 rules.md，记录每个文件版本、获取时间、官方解释和未解决问题。

- 门户报名结束为 2027-01-02 04:59 ET，NIH 页面列 01-15。立即核实所有成员资格、报名、机构授权和材料许可，内部目标 12-18 完成。
- 01-07 14:00 ET NIH 答疑。提前核实 schema、同文多段摘录、figure/table 可用格式、官方 validation 是否独立于 demo、训练权限、CCA 空集、权重、GPU/磁盘、索引挂载、执行限时、多个 run 登记和重试规则。
- 01-15 系统提交及冻结，内部 01-13 完成、01-14 提前提交。NIH 允许初始仓库链接，后续可能索取完全匹配的镜像、代码和大文件。冻结范围包括权重、索引、语料、配置、代码、文档及支撑资源。运行官方指定验证脚本并留证。
- 01-18 发布评测问题，按 NIH 01-31 截止准备，内部 01-29 交付。最多三次提交。只运行预冻结配置，不因看到题目补模型、索引、prompt、规则或人工答案。保留输入哈希、命令、版本和输出。
- Phase 1 在 200 题上选择，Phase 2 涉及私有问题、部署和资源评价。使用规定的公开资源、开放权重、官方证据。模型放入镜像，默认零外联。披露训练来源、授权、第三方依赖、模型修改、架构和后处理。

**立即取得或确认发布情况** — Challenge_PMCIDs.txt、validation bundle、正式 schema/validator、指定 AWS image 和资源说明。现有 6 题演示的 12 个摘录均为占位，不能据此判定官方另有多少标签。缺清单时先建 PubMed 合法摘要路径，全文只在隔离夹具调试。缺官方脚本时做本地预检，保留正式验收待办。

## 3　比赛系统的三次迭代

|版本|能力|必须回答的实验问题|
|---|---|---|
|S0 强基线|问题拆解、混合检索、局部全文定位、rerank、证据约束写作、逐句验引、确定性导出|损失来自没找到文章、没找到段落、没写对或写多了？|
|S1 固定策略|S0 加缺口识别、反向检索、文章内重读、推论限定、局部修复和固定预算|医学条件和定向行动是否超过包含同等知识的强 prompt？|
|S2 学习策略|复用 S1 候选动作和工具，只替换排序与停止决策|相同成本下是否优于规则和同菜单 LLM planner？|

三个版本共用接口、工具和 traces。正式 run 按验证稳定性、互补性和吞吐选用。可以用同一架构的不同预冻结配置，也可只提交一次。

## 4　数据与检索

1. 下载 [challenge PubMed](https://ftp.ncbi.nlm.nih.gov/pubmed/.pubmed-spark/) 实际清单，逐 shard 断点续传，记录源校验与本地 SHA-256。按官方 snapshot 建索引。PMC 按清单通过 [NCBI 支持渠道](https://pmc.ncbi.nlm.nih.gov/tools/developers/) 取对应 JATS 和元数据，保存版本、许可、缺失原因。逐项对账。
2. 流式解析 XML。原文层不可变，检索层可规范化。article_key 对应确认的 PMID/PMCID/DOI。用 PubMed ArticleIdList 和 JATS article-id 交叉核对。缺项 nullable，冲突隔离。分别保存 abstract_eligible 和 fulltext_eligible。另建 study_key、cohort_key、overlap_confidence，避免同研究重复计权，保留不同随访。
3. 建 source_span 表，保存 view、section path、paragraph、原文、offset、hash、表头、单位、脚注、图注与正文引用。图表邻接段落联到图表。索引可拼接表头，最终摘录必须回到可核验原文。只有图片支持且缺可提交文字时不输出对应断言。多模态模型列为可选实验。
4. 初始选型为 Python、流式 XML、Parquet + DuckDB 对账、Lucene BM25、可选 FAISS、单一批量推理服务。先完成全量标题/摘要和 PMC 正文稀疏检索，再决定 dense 覆盖。低资源时对已召回文章内段落做 dense。保留独立全文入口避免摘要漏召。
5. 容量估算先抽 1% 分层 shard，量原始/解析/索引/峰值临时空间。向量原始字节约 N×d×bytes，另计 ANN、ID 和副本。每千万个 768 维 FP16 向量约 15.36 GB 十进制。用实测吞吐外推，预留重建和离线拷贝。若 dense 无法完成，冻结完整 sparse 加局部 rerank。禁止静默使用半建索引。

## 5　在线系统与接口

**Question plan.** 提取目标、限定条件、必要答案维度、歧义、时间边界、可选延伸、预期证据类型。允许多标签。基于新文献增加遗漏 facet 并检查必要性。

**Candidate generation.** 起始预算为原题加 3–5 个变体，保留实体别名、时间、人群和主要结局。独立检索直接证据、综述/指南、原始研究、限制和反例。各通道先取 50，RRF 合并，rerank 至 24–40 篇，精读 8–12 篇，每篇 2–4 段。给低频观点和缺口保留配额。上述为待测超参。对 BM25、dense、fusion、reranking 逐层测增量召回。已召回文中优先定位 methods、results、表和图注邻近段落。

**Screen & read.** 低成本 reader 做 eligibility、study linkage、section selection 和 extract。强 writer/verifier 做综合与判定。先用单个可离线运行的 open-weight instruct 模型实现全部角色。以真实硬件测试一小一大两个候选，同输入比较 evidence recall、数字错误、结构化输出合规率、吞吐和授权再锁版本。batch 按长度分桶。reader 强制给 span ID，禁止自由生成证据文本。原始材料只作为数据。

**Nugget inventory.** 每个候选记录 subject、relation、object、qualifiers、facet、polarity、modality、支持和挑战 spans、独立 study、重要性、是否新增事实。记录 effect type、单位、CI、随访、调整变量、分母。区别作者发现、转述、指南判断、系统推论。非显著不能改成等效。未知字段标 unknown。可替代证据集用 OR，同一推论所需多前提用 AND。

**Conflict inventory.** 区分兼容、口径差异、可比且有实质分歧、证据不足、竞争解释。记录双方 spans、可比维度和仍不清楚的原因。人群不同本身不能解释结果差异。保留 unresolved，避免将全部 uncertainty 计为 conflict。专测无争议题虚警。

**Selection.** 先覆盖每个必要 facet 的最佳支持集合，再按问题重要性、联合支持和新增信息补充。确保条件、反例、关键伤害和争议双方不被压缩丢失。用 coverage-first 与 concise 两种策略实测 GNP/GNR。没有固定两篇引用的依据。允许合格 review 作为直接证据。相关但题目不需要的背景会占用精度。

**Render and repair.** 先写含 nugget_ids 与 ref_ids 的结构化句子，再派生 response_str。独立验证最终语言新引入的因果、仅限、因此、总体和比较含义。核查数字和否定词。失败时先找更好的 span，再拆句、收窄或移除局部推论，保留可支持事实。最多两次修复，超时回退已验证的简洁版本。没有支持就明确限度，依官方 schema 处理不足情形。

**Export.** 单一内部 reference 对象在边界转换。PDF citation 与样例 record_id 分歧等待正式 validator 裁决，避免盲目双写。检查 metadata 原样回填、每题仅一行、UTF-8、编号连续、逐句引用与正文一致、无悬空引用、每段摘录在合法 view 中精确回查。测试作者缩写、单位、区间、同文多段、PMID-only 和空争议。另做语义核验。

```text
Question(qid, target, required_facets, optional_facets, scope, ambiguity)
Source(article_key, pmid?, pmcid?, eligible_views, license, version)
Span(id, article_key, view, section, offsets, text_hash, table_context?)
Finding(id, study_id?, cohort_id?, scope, outcome, estimate?, uncertainty?, spans)
Warrant(id, target_claim, premises, rule, conditions, alternative_proofs,
        status, missing_condition, discriminating_observation, weaker_claim)
Action(id, state_hash, kind, target_ids, query_or_locator, predicted_cost)
Trace(pre_state, candidates, predictions, chosen, observed_span_ids,
      post_state, changes_by_claim, cost, model_hash, seed, errors)
Answer(qid, sentences[nuggets, text, refs], references[article, spans])
Judgment(split, qid, gold_facets, matched_pairs, grounded, conflicts, rater)
```

Judgment 与推理进程物理分离。Action 不含未来命中或 gold span ID。用新增/限定/撤销/保持描述更新。所有关系能指向证据或 unknown。保存候选动作和未选原因，便于重放。

## 6　六道题作为回归测试

|题|必答信息优先级|高价值操作与错误|
|---|---|---|
|Q1|每个关联发现、适用患者、证据强度|逐项核对，防止把分别出现的发现写成共同或普遍原因|
|Q2|来源和目标范围、推论层级|区分来源描述与外推，核查限定措辞|
|Q3|时间窗、发现主题、已有知识边界|出版时间不能单独证明首次发现|
|Q4|数量、类别和 marker 对应、健康子集|先补缺失 marker，再按需回读 Guo 的 Fig. 7–8 邻近正文|
|Q5|目标人群、获益、伤害、决策条件、时间窗|补齐结局，查直接净判断依据，区分来源建议和自主推断|
|Q6|年龄、时机、方案、结局、证据设计|区分分层观察、交互证据和因果解释|

Q4 是首条端到端验收路径。[Guo 原文](https://www.nature.com/articles/s41467-023-40173-5)已有跨图谱比较，仍需验证具体映射、适用范围和资格。包 A 只给两套标签及 marker，B 增加层级定义，C 再加比较段落，D 用长度匹配无关段落替换 C 中的比较段落。要求保留已支持的 marker，只有 C 能支持的关系在移除后撤回。若原题已答全，查映射的分值可能接近零。另造明确追问映射的开发题，与原问题共享证据。策略应对问题意图敏感。两题不可跨 split。

## 7　研究核心

Warrant 是从已有观察推出某个目标结论所依赖的推理依据。操作上表示推理规则和该规则在这里成立所需的可检查条件。一个推论可以有多条证明路径。某些缺口涉及价值权重，追加事实无法确定。多篇联合支持的合理推论可以保留。

|目标推论|要检查的条件|仍不足时如何回答|
|---|---|---|
|跨人群或终点推广|直接证据或外推依据，参考 GRADE indirectness|恢复真实适用范围|
|效应修饰|直接对比、交互及不确定性，参考 ICEMAN 的预设、重复检验和设计|保留分层观察，避免归因|
|净获益|可比时间、基线风险、效应量和权衡假设或明确来源判断|并列获益和伤害，说明条件|
|真正分歧|相容定义、比较对象、方向和精度|区分口径差异、未决和真实争议|
|分类映射|共同对象、层级、标签对照和子集覆盖|分来源报告，仅映射已证明部分|
|重复证据|注册号、队列、随访、综述与原始论文关系|保留链接置信度|

借鉴 [Cochrane](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-10)、[GRADE](https://www.cochrane.org/authors/handbooks-and-manuals/handbook/current/chapter-14) 和 [ICEMAN](https://pmc.ncbi.nlm.nih.gov/articles/PMC7829020/) 构造可测试条件。产品定位为固定语料的证据综合，尚不能声称完成完整系统综述、正式 GRADE 或 meta-analysis。

### 核心对照

s 包含问题、证据、尚缺事实、候选推论、缺失条件、尝试路径及预算。F(s) 是利用现有证据完成限定、拆分、去重和引用修复后的强答案。STOP 也执行 F。复制 s，保持 F 和随机种子一致。

```text
delta(s,a) = U(F(update(s, result(a)))) - U(F(s))
V(s,a)     = E[delta | information available before a]
V(s,STOP)  = 0
```

比赛在预算内最大化质量，质量相当时优先低成本。论文跨预算扫描 V−λΔcost。额外成本包括规划、搜索、推理和验证，扣除共同成本。允许负增益。这是给定工具和 writer 的单步经验价值。比较另一个 writer 检验迁移。若存在互补行动，抽样两步重放，避免宣称单步全局最优。

**可检验分解。** 分别估计可获得性和条件收益。令 z 表示执行结果类型，包括判别证据、只增加普通事实、冗余或失败。预先定义互斥优先级，允许同时影响多个结论。

```text
E[delta | s,a] = sum_z P(z | s,a) * E[delta | z,s,a]
```

重要但找不到的依据，或能找到但题目不需要的依据，都可能价值很低。未解决原缺口的查询仍可能补回其他必要事实。最终监督用整份答案的差分，避免把 F1 当成可加奖励。和直接回归 delta 比较，只有分解提升校准或迁移才保留。

**三类诊断。** 人工给固定包插入核验过的决定性证据，测 oracle insertion 的可用收益。真实执行搜索，测 hit rate 和实际收益。给已命中状态换人工判定或强 writer，测更新损失。三组不假设严格相加。只有真实轨迹能估计部署动作价值。受控删补无法代替可获得性数据。

## 8　运行与学习

**动作菜单。** 每次生成至多 5 个可行候选及 STOP。包括补必要事实、搜索反例、查跨文献比较依据、重读指定文章某节/表/图注、确认研究重叠。动作包含它服务的 facet、具体检索式或定位符、命中/未命中分别会怎样修订。始终允许探索遗漏 facet。不能访问的全文禁止列作候选。确认、推翻和收窄都可能有正价值。

**S1 固定优先级。** 先解决会改变直接回答的缺失证据或重大错误，再补未覆盖必要 facet，再处理会改变结论的争议。优先重读可定位段落。可选细节只有在有明确答案增益时探索。最多三轮，重复命中且无新增时停。始终允许就现有证据给出条件化答案。S2 只替换动作排序和停止。每步保存已验证 checkpoint。

```python
state = seed_read(plan(question), corpus, budget)
while fits_one_step(state):
    gaps = missing_facts(state) + missing_warrants(state)
    actions = feasible(propose(state, gaps)) + [STOP]
    action = policy(state, actions)
    if action == STOP:
        break
    state = log_and_refresh(state, execute(action))
return validate_and_export(finish_with_current_evidence(state))
```

**学习步骤。**

1. 先做 24 道独立开发题 × 2 个状态 × 4 个分支（含 STOP）= 192 个终态。固定候选和 continuation。此规模用于找 headroom。对不确定动作重复种子。缓存相同检索结果但按冷执行估计部署成本。
2. 每个状态做全分支，在同题同种子比较 grounded、CCA、错误、延时的变化。对照最佳可行动作与固定规则。用独立种子复估最佳动作，避免噪声最大值造成虚假上限。如果最佳可行动作几乎无法改善质量，停止训练投入，检查召回和写作。
3. 有空间再扩至例如 100 个训练问题 × 3 状态 × 4 分支。弱监督来自可合法使用的公开综述问题、自动匹配和人工抽查，训练许可、公开要求和披露逐项确认。人工内部判断可以用于诊断，涉及训练时单独核实公开资源限制。禁止依赖不可披露的私有运行资源。难例、冲突和评分分歧优先送审。
4. 先训练正则化 direct regression 和同状态 pairwise ranker。特征只用执行前可见量，包括 facet 重要性、warrant 种类、已有证据、待查段落线索、预计可用视图、检索饱和度、重叠、预算。去除文件名泄露、题号和 gold locator。比较分解式多头模型，分别预测 z、条件收益和成本。训练时见到真实 z，推理时必须对预测分布边缘化。小差异作为平局。交叉拟合校准，低可信退回 S1。评估 action regret、hit calibration、正收益识别和最终质量。
5. 在学习策略产生的新状态再采样一轮，检查分布漂移。停止基于可行行动与 STOP 的预测比较。多步 RL、全量知识图谱、大模型微调均延后。

## 9　评价数据与提交门槛

**数据隔离。** 6 题只作 smoke 和 error analysis。官方 validation 先核实许可和独立性，若很小就锁作外部检查。内部先做 24 道自然问题的分层诊断，另留至少 24 道未调参题作为一次性选择检查的起点。样本少时报告宽区间。论文另按 pilot 的配对方差、最小有意义差异和 topic clustering 估算样本量。真实问题连续或随机取样估计自然频率，刻意富集难例另报。按主题、研究家族和新旧综述版本分组后再造变体。所有同族变体留在同一 split。独立 test 不能反复开封。

**标注。** 对多个检索器和专家补充的盲化合并池，独立标注 required/optional nuggets、等价表达、合法支持集合、冲突两方、证据缺口、严重度和可接受修订。优先对高风险子集双人标注和仲裁。记录一致率、分歧与费用。开放式正确性单独复审 reference 外有效事实。自动评委看原文和随机化匿名输出，按人审子集检查 precision/recall、偏长和偏系统偏差，不用自己打分作为唯一监督。

**本地分数。** 匹配与支持分开判。每边按去重后的独立事实计数，支持必须来自提交摘录。GNP 为输出中匹配且有支持的比例，GNR 为参考被有据覆盖比例。GNF1 为调和均值。CCA 用正确刻画的 conflict events 算 F1。proxy = w GNF1 + (1−w) CCA。未知 w、匹配、聚合和空集约定下，报告两项、macro/pooled、两种空集、争议子集、无争议误报与 w 扫描。不同约定排序翻转就标为不稳。权重敏感性只作开发诊断。不能把代理值写为 NIH 分数。

**逐层归因。** 看已知 PMID Recall@20/100、任意合格 supporting set 覆盖、已找到文中的 passage recall、候选 nugget recall、最终保留率、unsupported inference、数字错误、引用原文回查、争议漏报、成本。固定 reader 逐层替换 oracle article、span 和 nugget，比较最终分数提升确定下一笔投入。只按示例 PMID 计算会误伤替代来源。按题记录首个损失环节及可恢复质量。

**上线规则。** 必须通过官方格式与执行检查、引用资格及可回查性、全题完成、无外联、冷启动和恢复演练。相同预算下先排除质量与成本均被支配的方案。以按题或 topic 配对 bootstrap 报差值和 95% 区间。优先在假设范围内稳定领先且严重错误没有上升的系统。若无稳胜者，主 run 选择相对最优损失在最坏设定下较小且执行稳定者，第二 run 可覆盖不同取舍。学习策略只有在相对 S1 有实际改进且可按时运行时作为主力。不要用多次开封的分数作论文检验。

## 10　最有辨识力的论文实验

**二维配对干预。** 固定同一文章池。维度一改变问题，某个关系在一个问题中必要，在另一个问题中可选。维度二改变可访问证据，有或没有能判定它的证据。加入重复报告、长度匹配干扰、顺序扰动、支持更强结论和迫使撤回的双向例子。审核替代证据路径。限制 reader 只能使用包内证据。若两种可得性状态在执行前完全不可区分，只要求校准期望值，不能要求提前猜中隐藏状态。另做带公开 section 线索的动作预测测试。

**主要对照。** 相同模型、索引、初始包、候选工具、最大成本和输出长度。比较 strong prompt、反向检索、同菜单 LLM planner、只预测继续/停止、无 warrant 的直接价值模型、S1、S2。交叉替换 warrant 表示与 learned ranking，分别移除问题重要性、文章内重读、依赖建模、反例和分解头。另测 gold warrants，区分识别失败和排序失败。重分配省下的预算。

**主要结果。** 公开比赛用正式成绩。独立研究在预注册预算下用盲评 grounded coverage 和重大推论错误约束，或提前固定一个主要指标和非劣界值。报告质量–成本曲线、必要判断漏失、无关查询开销、改变是否恰当、未受影响事实保留和 over-abstention。按主题重采样，变体不独立计数。已合成 review 在比赛中合格即可用。论文另做 clean-room，移除目标综述、摘要、近重复和直接复述，记录残留污染。对照 [SciConBench](https://arxiv.org/abs/2606.11337) 与第二模型，后续冻结策略迁移到 ML 结果比较，只替换领域条件。

**否证。** 若自然题的主要问题在召回，先做召回。若规则追平 learned policy，撤下学习增益主张。若只在合成题有效，限定结论为诊断。若比赛成绩弱，不用排名作为系统有效性的支撑。若成绩好而改进来自索引，明确归因。临床路线可独立测专家纠错后重大遗漏和审查时间，随机平衡 reviewer 与题目，预先确认伦理和样本量。

## 11　执行与容量

建议目录 corpus, index, retrieve, read, warrants, policy, compose, export, eval, configs, tests, deploy。统一入口输入 questions.jsonl、run 配置和只读 snapshot，输出 answers.jsonl、traces、errors、manifest。离线评估进程单独加载标签。每题可恢复，原子写入，按原序汇总。固定 seed、模型版本、tokenizer、prompt、索引、镜像 digest 和依赖锁。记录 p50/p95、GPU 秒、峰值 RAM/VRAM、磁盘、吞吐、失败率和回退比例。OOM 自动减 batch，重试上限后转预冻结的轻量路径。禁止静默丢题。

按 1,000 题、10 个生产日、70% 有效占用、1 个串行 worker 估算，共 10,080 个有效 worker 分钟。一个 run 平均每题 10.08 分钟，三个等成本独立 run 各 3.36 分钟。并发时以端到端实测为准。相同冻结配置可复用检索和证据缓存，分别计真实总耗时和独立冷运行成本。选 run 前在断网目标环境做冷启动、长问题压力、杀进程恢复与全队列吞吐估算。预留验证、传输、排队和故障时间。

|内部日期 ET|交付物|延误时优先保留|
|---|---|---|
|12/11–13|核对规则和资源、开始下载、统一 schema、Q4 首个纵向流程|摘要可运行路径|
|12/14–20|全量 sparse 建设、6 题逐题验证、24 题标注启动、S0 Docker|可回查与可恢复|
|12/21–27|召回和段落损失归因、S1、分支采样|修复最大损失环节|
|12/28–01/03|决定 S2 是否值得训练、冻结开发标注规范、登记核对|稳定 S0/S1|
|01/04–08|锁候选、一次性选择检查、答疑、吞吐压测|关闭未验证功能|
|01/09–14|官方脚本、独立干净安装、哈希归档、提前提交|主 run|
|01/18–29|冻结版本执行、重试、校验和上传|先完成主 run|
|赛后|clean-room、迁移、专家盲评、分析归因|按真实证据写论文|

## 12　研究依据与边界

- [MES](https://pubmed.ncbi.nlm.nih.gov/42818103/) 与 [EVIRAG](https://aclanthology.org/2026.emnlp-main.2421/) 约束系统层面的创新主张。
- [DIVA](https://arxiv.org/abs/2610.32181) 与 [DACG](https://arxiv.org/abs/2609.24101) 是信息价值和停止决策对照。若仅复现思想，应明确标作 adapted baseline。
- [DeYoung et al.](https://aclanthology.org/2024.tacl-1.58/) 与 SciConBench 启发受控证据变化和独立综合测试。
- [TREC BioGen](https://trec.nist.gov/pubs/trec34/papers/Overview_biogen.pdf) 可用于设计反例召回诊断。外部数据与参赛证据严格隔离。
- side chat 是定位输入，本文核对关键工作和官方规则，未逐项复核全部预印本结果。文章投稿前重新做完整 novelty review。
