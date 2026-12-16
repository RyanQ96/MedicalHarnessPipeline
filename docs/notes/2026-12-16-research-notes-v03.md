# 研究讨论笔记 v03（2026-12-16）

> 用户提供的讨论记录原文（与另一个 agent 的讨论，基于 GitHub 上 `e188a6e` 的代码和运行记录）。
> 据此制定的工程计划见 [`docs/plan/2026-12-16-phase1-harness-rsi.md`](../plan/2026-12-16-phase1-harness-rsi.md)。

---

我觉得我们现在应该把整个 research plan 重新梳理一下，因为这里其实存在两个不同层面的研究问题。

**第一个问题是，我们能不能设计出一套更好的科学证据推理机制？**

**第二个问题是，模型能不能通过学习，掌握这套推理机制，并且在有限的计算预算下做出更好的决策？**

这两个问题恰好对应你提出的两个阶段。我的建议是，第一阶段完全可以冻结所有基础模型的参数，通过 Harness、Inference-time Reasoning 和 RSI 来实现。第二阶段再利用第一阶段积累的 execution traces 和 verification signals，进行针对性的 learning。

我也重新检查了我们目前 GitHub 上的代码和历史运行记录，做了一些新的量化分析，整理成了一份完整的研究规划。

**:chatgpt-content-reference{index="9"}[SPARK-Research-Plan-v03.pdf](sandbox:/workspace/scratch/adf815863374/SPARK-Research-Plan-v03.pdf)**

共 10 页，包含现有系统诊断、研究架构、监督信号设计、训练决策和具体实验计划。下面我先带你把整个逻辑理清楚。

---

# 一、重新理解我们的 Research Narrative

我们之前确定的题目，我认为仍然非常合适。

> **Learning the Value of Evidence for Scientific Synthesis**
>
> From Identifying Missing Warrants to Adaptive Evidence Acquisition

但现在我们需要把这个标题背后的核心问题再往深处推进一步。

传统 RAG 主要在解决：

\[
P(\text{Relevant}\mid Q,D)
\]

给定问题 \(Q\)，这篇文献 \(D\) 有多相关？

而我们真正希望解决的是：

\[
P(\text{Justified}\mid Q,C,E,R)
\]

给定问题 \(Q\)、候选结论 \(C\)、已有证据 \(E\)，以及推理所依赖的条件 \(R\)，这个结论到底有没有充分依据？

进一步，我们希望知道：

\[
V(a\mid Q,E,C,R)
\]

在当前推理状态下，执行某一个新的行动 \(a\)，到底能给最终答案带来多大的改善？

这个行动可能是：

- 再检索一篇论文。
- 阅读已经找到的论文的某个段落。
- 搜索反例。
- 核实两篇论文是不是在讨论相同的人群。
- 验证一个跨研究推论。
- 收窄已经写出的结论。
- 直接停止搜索。

**这才是我们整个 research 最核心的转变，从文献相关性预测，走向证据对科学推理的价值预测。**

而这个过程可以拆成四项核心能力。

| Research direction | 要解决的问题 |
|---|---|
| Inference-conditioned Evidence Representation | 当前证据究竟允许我们得出什么结论？ |
| Discriminating Evidence Identification | 什么样的新证据能够改变当前判断？ |
| Adaptive Evidence Acquisition | 下一步应该去哪里寻找这种证据？ |
| Value-based Budget Allocation | 是否值得为此投入更多计算资源？ |

我建议我们以后就按照这四项能力组织整个系统和论文。

---

# 二、首先明确 Harness、RSI、Fine-tuning 和 RL 的区别

这是整个规划里面最重要的一层。

## 2.1 Harness 能做什么？

Harness 可以理解为我们为模型设计的一整套工作环境和执行机制。

包括：

- 模型可以看到什么信息。
- 模型需要按照什么结构表达推理结果。
- 模型可以调用哪些工具。
- 哪些推论必须经过验证。
- 验证失败后应该怎么办。
- 什么时候继续检索，什么时候停止。
- 哪些历史结果需要保留。

例如，同一个 Qwen3.5 模型，我们可以要求它直接回答一个问题，也可以要求它依次完成以下过程。

```mermaid
flowchart TD
    Q["Research Question"] --> P["问题分解与检索规划"]
    P --> R["检索候选文献"]
    R --> E["提取结构化证据"]
    E --> I["构建候选推论"]
    I --> V["验证推理条件"]
    V --> G{"仍有重要缺口？"}
    G -->|有| A["选择下一步行动"]
    A --> R
    G -->|无或预算耗尽| W["生成并核验最终答案"]
```

整个过程可以使用完全相同的模型权重。

这里我们改变的是模型解决问题的方式。

---

## 2.2 RSI 又能做什么？

这里我们需要区分两种循环。

### Inner loop：解决当前问题

例如 Q4 第一次没有找到关键证据，就重新生成检索词，补充证据，然后修正答案。

这是 inference-time refinement，也就是单题内的自适应推理。

### Outer loop：改进解决问题的方法

例如，我们在 30 道开发题上发现：

- 模型经常遗漏特定类型的证据。
- 某种 query expansion 效果特别差。
- 全文重读经常无法带来新证据。
- Writer 经常在重写时丢掉已经正确的结论。

系统根据这些失败轨迹提出改进方案，运行实验，在其他开发题上验证，然后保留有效的改动，进入下一轮。

```mermaid
flowchart TD
    H["Harness v1"] --> T["运行开发问题集"]
    T --> L["收集执行轨迹与错误"]
    L --> D["LLM 分析失败原因"]
    D --> M["提出 Prompt / Policy / Tool 修改"]
    M --> X["独立对照实验"]
    X --> J{"质量和成本改善？"}
    J -->|是| N["保留新版本"]
    J -->|否| B["丢弃修改"]
    N --> T
    B --> D
```

这就是我建议我们第一阶段实现的 **Harness-level RSI**。

它可以修改：

- Retrieval strategy
- Query generation prompt
- Evidence selection policy
- Verification rules
- Action priority
- Stopping policy
- Evidence representation schema

而所有 LLM 都可以保持 frozen。

GEPA 已经展示了利用执行轨迹、自然语言反馈和迭代实验来优化 prompt 的可行性。这可以作为我们研究中的一个重要 baseline。[arxiv.org](https://arxiv.org/abs/2507.19457?utm_source=chatgpt.com)

---

## 2.3 Fine-tuning 和 RL 改变什么？

Fine-tuning 改变模型内部的参数，使它在看到新的问题时，能够更准确或更高效地执行某项任务。

例如：

- 更准确地抽取研究人群和实验条件。
- 更准确地判断一个 Evidence 是否足以支持一个 Claim。
- 更准确地识别缺失的推理条件。
- 更准确地预测一次搜索的预期收益。

RL 则进一步允许我们通过行动产生的结果，学习一系列决策。

而且这里有一个非常重要的认识：

**Learning 并不意味着我们必须 Fine-tune 一个 35B 的 LLM。**

我们完全可以训练一个只有几十万甚至几千个参数的 Value Model，让它专门决定下一步应该执行什么动作。

这是我目前最推荐的第二阶段起点。

---

# 三、我们的四个 Research Direction，分别应该由谁实现？

这是整个规划的核心表格。

| 能力 | Harness + Frozen LLM | RSI 优化 | 参数学习 |
|---|---|---|---|
| Question decomposition | ✅ 完整实现 | 优化拆题方式 | 可选 |
| Hybrid retrieval | ✅ 完整实现 | 优化检索组合 | 可选 |
| Semantic reranking | ✅ 使用现成模型 | 优化筛选策略 | 可选 |
| Evidence extraction | ✅ LLM 结构化提取 | 优化提取与校验 | 错误持续时微调 |
| Inference representation | ✅ 设计结构和逻辑 | 优化条件发现 | 学习隐含条件 |
| Missing warrant detection | ✅ LLM + 规则 | 优化推理检查 | 提高泛化能力 |
| Discriminating evidence | ✅ LLM 生成需求 | 优化查询与选择 | 学习判别价值 |
| Adaptive acquisition | ✅ 工具与策略 | 优化行动组合 | 学习行动策略 |
| Marginal evidence value | ✅ 分支实验测量 | 优化评价方法 | **核心学习目标** |
| Budget allocation | ✅ 固定规则 | 优化阈值与预算 | **核心学习目标** |
| Logical verification | ✅ 确定性规则 | 扩充测试条件 | 通常不需要 |
| Semantic verification | ✅ LLM 评估 | 优化验证机制 | 可训练 Verifier |
| Multi-step planning | ✅ 有限深度搜索 | 优化规划策略 | 后期考虑 RL |

所以我的结论是：

**这四个 research direction，没有任何一个必须等到 Fine-tuning 才能开始实现。**

但我们要区分三个层次。

1. 实现一种能力。
2. 可靠地执行这种能力。
3. 从大量历史经验中学习这种能力，并泛化到未见问题。

Harness 可以帮助我们完成第一层和相当一部分第二层。

参数学习最值得投入的地方，是那些我们能够测量、但很难用人工规则准确预测的决策。

---

# 四、我们目前的 Pipeline 到底缺了什么？

这里我重新检查了 [MedicalHarnessPipeline 当前实现](https://github.com/RyanQ96/MedicalHarnessPipeline/tree/e188a6e6cc38d5e230f0b5c406700c4f66d708bb)。

有一点需要先修正我们对 existing framework 的认识。

目前 LLM 实际上已经参与了 Query Planning 和 Writing，另外也实现了可选的 Verification，只是默认关闭。

目前的完整流程是：

```mermaid
flowchart TD
    Q["Question"] --> P["LLM Planner<br/>Facets + Queries"]
    P --> A["PubMed BM25"]
    P --> B["PMC BM25"]
    A --> F["RRF Fusion"]
    B --> F
    F --> D["Top 30 Articles"]
    D --> S["Lexical Selection<br/>24 Spans"]
    S --> W["LLM Writer"]
    W --> C{"S1 固定策略"}
    C -->|继续| R["补检索或重读"]
    R --> F
    C -->|停止| V["Optional Verifier"]
    V --> O["Final Answer"]
```

其中最主要的问题是，**真正决定模型能看到哪些证据的部分，目前仍然高度依赖 lexical matching。**

而且系统目前也没有完整表示一个推论依赖什么前提。

我认为这比我们尚未加入 embedding retrieval 更值得优先关注。

## 4.1 我重新分析了六道题的文献流失情况

我读取了 Qwen3.5-35B 的六道 S0 运行记录，重新统计了示例文献在各个阶段的保留情况。

12 篇示例文献中，有 1 篇不在比赛语料快照内，因此这里跟踪剩余 11 篇。

| Pipeline Stage | 保留的示例文献 | 比例 |
|---|---:|---:|
| 官方语料内可获得 | 11 | 100% |
| BM25 多查询候选池 | 6 | 54.5% |
| RRF Top 30 | 4 | 36.4% |
| 进入 Writer 的证据 | 3 | 27.3% |
| 最终被答案引用 | 2 | 18.2% |

注意，这里的 18.2% 不能理解成系统准确率。其他论文同样可能提供正确证据。

但这些数据可以帮助我们定位问题。

### Q4：Retrieval Failure

[Q4 运行记录](https://github.com/RyanQ96/MedicalHarnessPipeline/blob/e188a6e6cc38d5e230f0b5c406700c4f66d708bb/runs/s0-q35-iter2/traces/PMT2_4.json)

我们一共找到了 **365 篇候选文章**，但是两篇示例中的核心图谱论文都没有出现。

这种情况下，即使加入一个非常强的 LLM Verifier，它也无法从现有候选里恢复这两篇论文的内容。

应该优先解决：

- Dense retrieval
- Query reformulation
- Semantic expansion
- 多通道召回

### Q5：Ranking Failure

[Q5 运行记录](https://github.com/RyanQ96/MedicalHarnessPipeline/blob/e188a6e6cc38d5e230f0b5c406700c4f66d708bb/runs/s0-q35-iter2/traces/PMT2_5.json#L1391-L1411)

这个发现很有意思。

我们其实已经找到了 ASPREE 的目标文献，PMID 40796244，并且获得了 5 个全文段落。

但是，我按照保存的 RRF 分数重新计算了全部 187 篇候选文章的排名。

**这篇文章排在第 32 名，而我们的系统只保留前 30 名。**

所以在 Writer 看到它之前，它就已经被过滤了。

这里最直接的改进是 Semantic Reranking。

### Q6：Evidence Selection Failure

[Q6 运行记录](https://github.com/RyanQ96/MedicalHarnessPipeline/blob/e188a6e6cc38d5e230f0b5c406700c4f66d708bb/runs/s0-q35-iter2/traces/PMT2_6.json)

其中一篇目标文章排在第 13 位。

但是它没有任何一个片段进入最终的 24 个 evidence spans。

这里需要检查合规摘要是否包含所需事实，以及现有的选句算法是否漏掉了它。

---

## 4.2 更重要的发现，我们目前的 Refine 并没有稳定地引入新证据

我进一步检查了六道 S1 的运行记录。

模型一共执行了 12 次额外行动，其中 6 次是全文重读。

我逐轮比较了每一次重读前后 Writer 实际收到的 evidence span IDs。

| 问题 | 重读后新增片段 | 来自目标文章 | 最终引用新增片段 |
|---|---:|---:|---:|
| Q3 第一次 | 1 | 0 | 0 |
| Q3 第二次 | 2 | 2 | 2 |
| Q4 | 1 | 1 | 0 |
| Q5 第一次 | 1 | 0 | 0 |
| Q5 第二次 | 0 | 0 | 0 |
| Q6 | 0 | 0 | 0 |

结果非常值得注意。

- 6 次重读中，4 次没有让 Writer 看到目标文章的新片段。
- 只有 1 次重读后，Writer 引用了新增的目标文章片段。
- 其中 2 次，前后 24 个片段及顺序完全一致，生成的答案却发生了变化。

这也帮助我们理解之前的实验结果。

| Qwen3.5-35B | S0 | S1 |
|---|---:|---:|
| GNF1 | **0.455** | 0.408 |
| Tokens / Question | 2.8K | 7.5K |

来源为[现有实验报告](https://github.com/RyanQ96/MedicalHarnessPipeline/blob/e188a6e6cc38d5e230f0b5c406700c4f66d708bb/docs/results/2026-12-11-iter1.md)。

这些是六道题上的本地代理分数，尚不足以支持统计结论。

但是，它揭示了一个非常重要的研究问题。

**如果我们现在直接训练一个 RL Agent，奖励它去执行 READ_FULLTEXT，它可能因为下游 Selector 丢弃了新证据，而错误地学到全文重读没有价值。**

所以我们必须先修好 Evidence Acquisition 和 Evidence Utilization 之间的连接，才能获得可信的学习信号。

---

# 五、第一阶段应该搭建什么样的新 Framework？

我建议将当前系统升级成下面这套架构。

```mermaid
flowchart TD
    Q["Research Question"] --> P["LLM Question Planner"]

    P --> B["BM25"]
    P --> D["Dense Retrieval"]
    P --> L["LLM Query Expansion"]

    L --> B
    L --> D

    B --> R["Fusion + Semantic Reranking"]
    D --> R

    R --> E["LLM Evidence Reader"]
    E --> M["Structured Evidence Memory"]

    M --> I["Inference Constructor"]
    I --> V["Logical + Semantic Verifier"]

    V --> G["Missing Warrants"]
    G --> A["Candidate Action Generator"]
    A --> C{"Budget Controller"}

    C -->|Search| R
    C -->|Inspect| E
    C -->|Revise| I
    C -->|Stop| W["Grounded Writer"]

    W --> F["Final Verification"]
    F --> O["Final Answer"]
```

我们逐个理解里面新增的模块。

## Module 1：Hybrid Retrieval

这一部分属于基础工程，也很可能是近期最直接的性能提升来源。

我建议采用三个层次。

| 模块 | 负责什么 |
|---|---|
| BM25 | 精确术语、基因名称、数字、专有名词 |
| Dense Retriever | 语义相关但表达不同的文献 |
| Cross-encoder Reranker | 深入判断问题与候选文献的相关性 |

可以首先测试 NCBI 的 MedCPT，它同时提供 Biomedical Dense Retriever 和 Cross-encoder Reranker。[GitHub](https://github.com/ncbi/MedCPT/blob/main/README.md?utm_source=chatgpt.com)

这里不需要任何 Fine-tuning。

另外，目前的 RRF 实现把 PMC 的结果接在 PubMed 排名之后，再统一计算 reciprocal rank。我建议首先测试两个通道独立排名后再融合，避免 PMC 的第一名天然受到排名偏移。

我也不建议让 LLM 直接承担全部 3900 万篇文章的检索。

LLM 更适合决定我们应该查什么、如何表达查询、哪些候选值得深入阅读。

---

## Module 2：Structured Evidence Reader

这是我们目前缺失的第一个核心研究模块。

现在 Writer 直接收到一组文本片段。

我希望它以后收到的是结构化的 Evidence Objects。

例如下面这个假设性的研究结果：

```json
{
  "evidence_id": "E17",
  "study_id": "Study_A",
  "population": "Population A",
  "intervention": "Treatment X",
  "comparator": "Placebo",
  "outcome": "Outcome Y",
  "effect_direction": "Decrease",
  "follow_up": "5 years",
  "study_design": "RCT",
  "source_span": "S102"
}
```

另外一篇文章：

```json
{
  "evidence_id": "E18",
  "study_id": "Study_B",
  "population": "Population B",
  "outcome": "Outcome Y",
  "effect_direction": "No significant change",
  "follow_up": "10 years",
  "source_span": "S305"
}
```

这样，我们后续就可以对这些字段进行程序化检查。

例如：

- Population 是否相同？
- Outcome 是否相同？
- Follow-up 是否一致？
- 是否来自独立研究？
- 是否存在明确的直接比较？

第一阶段完全可以通过 Frozen LLM + JSON Schema + Python Validator 实现。

---

## Module 3：Inference-conditioned Evidence Representation

这是我认为最可能成为我们论文核心贡献的部分。

我们继续用刚才的例子。

现在有两个 Evidence：

- E17 显示 Treatment X 在 Population A 中有效。
- E18 显示 Treatment X 在 Population B 中没有显著效果。

模型可能想得出：

> Treatment X 对 Population A 比 Population B 更有效。

这个结论能够直接成立吗？

不能仅凭上述两项观察成立。

我们需要额外的比较依据。

于是，系统应该显式构造一个 Inference Object。

```json
{
  "claim": "Treatment X is more effective in A than B",
  "inference_type": "effect_modification",
  "premises": ["E17", "E18"],
  "requirements": {
    "outcome_comparable": true,
    "followup_comparable": false,
    "direct_comparison": "unknown",
    "interaction_evidence": "unknown"
  },
  "status": "insufficient"
}
```

这里的 requirements 就是我们之前讨论过的 **Warrants**。

也就是从已有事实推导到目标结论时，必须满足的推理条件。

我们可以将某一类推论的验证规则写成逻辑表达式。例如，在一个预先限定的效应差异判断任务中：

\[
\text{Admissible}(C)=
\text{Comparable}(E_1,E_2)
\land
\text{ValidContrast}(E_1,E_2)
\]

其中 ValidContrast 可以由可信的交互分析或其他针对差异的有效比较提供支持。

这样，我们就可以通过程序检查哪些前提缺失。

**这正是你提到的 logical expression 可以发挥巨大作用的地方。**

不过这里存在一个明确的 limitation。

逻辑程序可以检验给定前提是否满足规则，但它不能自动保证 LLM 从论文中提取的前提正确，也不能保证我们预先编写的规则覆盖所有合理推论。

这部分恰好可以成为未来 Verifier Learning 的目标。

---

## Module 4：Discriminating Evidence Acquisition

这是整个系统从普通 RAG 走向我们研究方向的关键一步。

继续上面的例子。

当前缺少的是两个人群之间的有效比较。

传统 RAG 可能继续搜索：

> Treatment X effectiveness in Population A.

这样可能找到更多支持 E17 的文章。

但即使我们再找到 100 篇类似的论文，也不一定能解决 A 和 B 之间的差异问题。

我们的系统应该生成：

> Treatment X subgroup interaction Population A versus Population B.

或者查找原研究中的 subgroup analysis、interaction test 等直接比较信息。

两种搜索的目标完全不同。

| 搜索目标 | 可能获得的证据价值 |
|---|---|
| 再次确认 A 中有效 | 可能增加重复证据 |
| 再次确认 B 中没有显著效果 | 可能增加重复证据 |
| 寻找 A 与 B 的直接比较 | 可能补齐推理条件 |
| 寻找研究设计差异 | 可能解释表面分歧 |
| 寻找反例 | 可能迫使系统撤回原结论 |

我们所说的 Discriminating Evidence，就是有能力帮助系统区分不同解释、确认或修正某项推论的证据。

第一阶段可以让 LLM 根据缺失的推理条件生成这种 evidence requirement，再调用检索工具。

第二阶段则可以学习，在哪些情况下，哪种 evidence requirement 真正具有较高价值。

---

# 六、如何在没有 Ground Truth Paper Annotation 的情况下进行 Verification？

我觉得这里你的直觉是非常有价值的。

我们并不一定需要为每个问题标注几百篇论文的 relevance，才能建立有效的监督机制。

但是，我们需要把监督信号分成不同的可信度等级。

## 6.1 第一类：Deterministic Verifiable Rewards

这部分可以直接使用程序完成。

| Verification | 实现方法 |
|---|---|
| PMID 是否存在于规定语料 | 数据库查询 |
| Citation 是否真实对应原文 | String / Offset Matching |
| 引用数字是否一致 | 数值和单位校验 |
| 必要推理条件是否完整 | Logical Expression |
| 是否重复计算同一研究 | 已核验的 Study ID |
| 是否超过预算 | Token / Cost Counter |

这些可以成为可靠的局部奖励或硬约束。

例如：

\[
r_{\text{citation}} =
\mathbb{1}[\text{Excerpt exists in source}]
\]

但一篇文章真实存在，并不代表它支持模型写出的结论。

因此还需要下一层。

## 6.2 第二类：Semantic Verification

由独立的 LLM Verifier 判断：

- 证据是否支持该 Claim。
- 是否发生了 population generalization。
- 是否遗漏了关键限定条件。
- 两个研究是否具有可比性。
- 是否存在真正的科学分歧。

这里需要明确，LLM Judge 提供的是 noisy supervision。

而且我在我们现有系统中已经发现了具体错误。

例如，[Q5 的参考标注](https://github.com/RyanQ96/MedicalHarnessPipeline/blob/e188a6e6cc38d5e230f0b5c406700c4f66d708bb/eval/demo_gold.jsonl#L5)要求匹配的一个事实是：

> USPSTF 的综述纳入了 13 项试验。

但是，[当前 Judge](https://github.com/RyanQ96/MedicalHarnessPipeline/blob/e188a6e6cc38d5e230f0b5c406700c4f66d708bb/runs/s0-q35-iter2/judge/PMT2_5.json#L11-L19)把一句只提到荟萃分析未能证明净获益的陈述，判成已经覆盖了这个事实。

它既没有提 USPSTF，也没有提 13。

如果现在直接用这个评委做 RL Reward，模型就可能学会利用这种误判。

因此，**Reward Calibration 必须先于 Reward Optimization。**

---

## 6.3 第三类：Counterfactual Evidence Supervision

这是我认为最值得我们深入做 research 的部分。

我们可以主动控制模型看到的证据，观察它是否做出了合理的推理变化。

例如，我们构造四个 Evidence Packages。

| 证据包 | 输入内容 | 预期模型行为 |
|---|---|---|
| A | E1 + E2 | 分别报告两个研究 |
| B | E1 + E2 + 重复证据 | 保持原判断 |
| C | E1 + E2 + 决定性比较证据 | 允许形成新结论 |
| D | E1 + E2 + 反证 | 收窄或撤回原结论 |

在确认不存在其他替代支持路径的情况下，我们可以测量四种能力：

- **Sensitivity**：加入决定性证据，是否正确更新。
- **Invariance**：加入无关或重复证据，是否保持稳定。
- **Retraction**：撤掉推理依据，是否撤回相关结论。
- **Preservation**：修正一个结论时，是否保留其他正确事实。

这些任务不需要完整的 Ground Truth Paper Set。

我们只需要对构造的关键证据和预期逻辑关系进行局部核验。

从研究角度看，这是一个非常有潜力的监督数据生成方法。

---

# 七、Marginal Evidence Value 应该如何定义？

这是整个研究从 Harness 进入 Learning 的桥梁。

假设当前系统已经有了证据集合 \(E\)，能够生成答案：

\[
A_0=F(Q,E)
\]

再加入一个新的证据 \(e\)：

\[
A_1=F(Q,E\cup\{e\})
\]

那么，这条证据的边际价值可以定义为：

\[
\boxed{
\Delta U(e\mid E,Q)
=
U(A_1)-U(A_0)
}
\]

其中 \(U\) 是答案质量的评价函数。

假设下面是一个示意实验。

| 新增证据 | 原始质量 | 新质量 | Marginal Value |
|---|---:|---:|---:|
| 重复论文 | 0.60 | 0.60 | 0 |
| 新的必要事实 | 0.60 | 0.72 | +0.12 |
| 决定性比较证据 | 0.60 | 0.85 | +0.25 |
| 干扰证据 | 0.60 | 0.51 | −0.09 |

这里就出现了一个非常关键的 learning opportunity。

我们可以在离线实验中测量这个 \(\Delta U\)，然后训练模型在执行行动之前预测它。

但是，我们必须进一步区分：

| 概念 | 含义 |
|---|---|
| Evidence Value | 如果能获得这条证据，它有多大帮助？ |
| Acquisition Probability | 执行这次搜索，能否找到这种证据？ |
| Action Value | 综合成功率、实际收益和失败风险，这次行动是否值得？ |

举个例子：

- 某种证据如果找到，可以带来 0.4 的提升，但找到概率只有 10%。
- 另一种证据如果找到，只能带来 0.15 的提升，但找到概率有 80%。

在其他结果收益为零的简化假设下：

\[
V(a_1)=0.4\times0.1=0.04
\]

\[
V(a_2)=0.15\times0.8=0.12
\]

所以系统应该优先执行第二个行动。

这就是 Value-based Budget Allocation 的本质。

实际模型还应该考虑动作失败时产生的负收益、意外获得其他信息，以及不同动作之间的互补性。

---

## 7.1 如何获得这个学习信号？

我建议我们将目前已有的 Branch Rollout 进一步升级。

```mermaid
flowchart TD
    S["同一个推理状态"] --> A["A. STOP"]
    S --> B["B. 只重写"]
    S --> C["C. 真实搜索"]
    S --> D["D. 注入核验过的关键证据"]

    A --> E["统一独立评价"]
    B --> E
    C --> E
    D --> E

    E --> R["比较质量变化与成本"]
    R --> T["构造 Action Value 训练数据"]
```

这里我特别增加了两个对照。

**B：只重写**

它帮助我们估计即使完全不搜索，单纯再生成一次答案会发生什么。

**D：Oracle Evidence Injection**

它帮助我们判断，将真正需要的证据直接放在模型眼前，模型是否有能力利用它。

这样就可以区分：

- Search 找不到。
- Selector 没有选中。
- Reader 没有理解。
- Writer 没有正确利用。
- Action Policy 选择错误。

这五种失败需要不同的解决方案。

还有一点需要强调，**Marginality 衡量的是相对于某个评价标准的增益，它本身不能证明正确性。** 如果没有可信的 \(U\)，我们只能获得经过明确限定的代理监督信号。

---

# 八、第二阶段，我们究竟应该训练什么？

我的建议是依次考虑下面三个模型。

## S2-A：Evidence Action Value Model

这是第一个应该尝试训练的组件。

输入：

\[
x=[
Q,E,C,R_{\text{missing}},
a,B_{\text{remaining}}
]
\]

输出：

\[
\hat V_\theta(s,a)
\]

预测当前状态下执行某个行动的预期收益。

初期甚至可以直接使用：

- Logistic Regression
- XGBoost
- 小型 MLP
- Pairwise Ranking Model

不需要先微调 LLM。

训练数据来自同一状态下的多个分支。

实际上，我们现有的 [Branch Results](https://github.com/RyanQ96/MedicalHarnessPipeline/blob/e188a6e6cc38d5e230f0b5c406700c4f66d708bb/runs/branch-s1-30b-iter2/gains.json) 已经出现了这种信号。

| 问题 | 固定策略选择的增益 | 当次实验最佳选择的增益 |
|---|---:|---:|
| Q1 | +0.038 | +0.133 |
| Q4 | −0.375 | STOP，0 |
| Q5 | +0.045 | 搜索反证，+0.247 |

这是另外一组 30B Writer、单个随机种子的本地实验，而且 Writer 与 Judge 使用同一模型。

目前它能证明不同动作具有不同的观测结果，还不能证明这些结果能够被可靠预测。

---

## S2-B：Inference Verifier Fine-tuning

如果我们发现，即使给模型正确的证据，它还是经常出现以下错误：

- 混淆不同研究人群。
- 把相关性解释为因果关系。
- 把不显著解释为没有效应。
- 将两个独立成立的事实组合成没有依据的推论。

这时就值得训练一个专门的 Verifier。

输入可以是：

```text
Question
Candidate Claim
Supporting Evidence
Inference Type
Required Conditions
```

输出可以是：

```text
Supported
Partially Supported
Contradicted
Insufficient
Indeterminate
```

同时预测：

```text
Missing Conditions
Discriminating Evidence
Acceptable Weaker Claim
```

这一部分可以首先进行 SFT，再通过经过校准的偏好数据和验证奖励进一步优化。

---

## S2-C：Multi-step RL Agent

最后才是完整的 RL。

因为部分行动可能具有 delayed reward。

例如：

第一步，判断两个研究的分类标准不同。

第二步，定位分类体系的定义。

第三步，获得跨研究对应关系。

第四步，修正最终答案。

第一步本身可能完全没有提高最终答案分数。

但没有第一步，后面的三步可能都无法完成。

当这种多步依赖在真实问题中被验证为普遍存在时，我们才有充分理由使用 RL。

\[
\max_\theta
\mathbb E_{\pi_\theta}
\left[
U(A_T)-\lambda\sum_{t=1}^{T}c(a_t)
\right]
\]

其中：

- \(U(A_T)\) 是最终答案质量。
- \(c(a_t)\) 是每一步执行成本。
- \(\lambda\) 控制质量与计算成本的取舍。

RL 阶段再考虑 GRPO 等优化方法，以及经过独立校验的过程奖励。

近期的 RioRAG 就已经探索了用原子事实验证与跨来源检查，为长答案 RAG 提供强化学习反馈。[ACL Anthology](https://aclanthology.org/2026.acl-long.612/?utm_source=chatgpt.com)

---

# 九、我们的 Research Novelty 应该放在哪里？

这里我要稍微谨慎一点。

因为我重新检查了一些相关研究，发现我们的部分设想已经有非常接近的工作。

| Existing Research | 已经解决的部分 |
|---|---|
| GEPA | 基于执行轨迹和反馈进行 Prompt 自我优化。[arxiv.org](https://arxiv.org/abs/2507.19457?utm_source=chatgpt.com) |
| U-RAG | 预测文献加入上下文后的 Marginal Gain，并决定何时停止。[sciencedirect.com](https://www.sciencedirect.com/science/article/pii/S0306457326005765?utm_source=chatgpt.com) |
| DynaKRAG | 使用同状态的反事实动作分支，学习行动选择，其训练目标使用支持文档的召回信息。[arxiv.org](https://arxiv.org/html/2607.06507v2?utm_source=chatgpt.com) |
| RioRAG | 基于可验证的信息量和原子事实进行强化学习。[ACL Anthology](https://aclanthology.org/2026.acl-long.612/?utm_source=chatgpt.com) |

所以，如果我们最后的贡献只有 adaptive retrieval、marginal utility 和 RL，我认为论文的差异化还不够。

我现在更愿意将我们的 research question 精确定义为：

> **Can an AI system learn which evidence is worth acquiring by explicitly modeling the conditions required to justify scientific inferences, without exhaustive document-level supervision?**

在没有完整文献级标注的情况下，一个 AI 系统能否通过显式建模科学推论成立所需的条件，学习哪些证据值得获取？

这个问题可以进一步形成三个可验证的研究假设。

### H1：Relevance–Value Gap

高度相关的论文，未必能够给当前推理带来高价值。

### H2：Warrant–Value Connection

显式表示缺失的推理条件，可以帮助系统更准确地识别有价值的证据。

### H3：Learnability of Evidence Value

通过受控证据干预、逻辑验证和反事实分支比较，可以在缺乏完整论文标注时，学习优于固定策略的证据获取决策。

**我认为 H2 和 H3 的结合，是最值得我们投入的研究方向。** 其新颖性仍需要通过更完整的文献对照和实验来确认。

---

# 十、最终执行规划

考虑到我们之前明确的 Competition First 原则，我建议采用如下路线。

## Phase 1 — Frozen Model + Harness + RSI

目标是先获得具有竞争力的 SPARK 系统。

| 优先级 | 工作 | 需要训练吗 |
|---|---|---|
| P0 | 修正 Judge、建立可靠评价 | 否 |
| P0 | 修正 RRF、测试 Semantic Reranking | 否 |
| P0 | 加入 Dense Retrieval | 否 |
| P0 | 加入 LLM Evidence Reader | 否 |
| P1 | Structured Evidence Memory | 否 |
| P1 | Inference Representation | 否 |
| P1 | Logical + Semantic Verification | 否 |
| P1 | Evidence-directed Acquisition | 否 |
| P1 | 保留正确事实、局部修正答案 | 否 |
| P2 | Harness RSI 自动实验循环 | 否 |
| P2 | Counterfactual Branch Generation | 否 |

建议第一轮采用 24 道独立开发题，每题两个推理状态，每个状态四个分支。

\[
24\times2\times4=192
\]

先产生约 192 个终态用于诊断，另外增加只重写和关键证据注入的对照。

这一规模主要用于判断是否存在可靠的学习空间。

## Phase 2 — Learning Evidence Value

| 顺序 | 研究模块 | 学习方式 |
|---|---|---|
| 1 | Action Value Predictor | Supervised Regression / Ranking |
| 2 | Budget Controller | Cost-aware Policy Learning |
| 3 | Inference Verifier | SFT / Preference Learning |
| 4 | Evidence Retriever | Contrastive Learning，视诊断决定 |
| 5 | Multi-step Acquisition | RL / Verifiable Rewards |

SPARK 官方要求参赛系统及其相关模型、索引等材料在 **2027 年 1 月 15 日**前完成冻结，并且运行时要求使用公开可用的开放权重模型，限制外部服务调用。[National Institutes of Health (NIH)](https://www.nih.gov/challenges/semantic-precision-ai-retrieval-knowledge-spark-pubmedpmc-challenge?utm_source=chatgpt.com)

因此，我建议将比赛前的大部分精力投入第一阶段。第二阶段只在已有可信增益的情况下，将轻量级的 Value Model 纳入正式提交。

---

# 十一、我现在最推荐的整体研究架构

```mermaid
flowchart TD
    A["固定基础模型与检索工具"] --> B["Evidence Synthesis Harness"]

    B --> C["Inference Representation"]
    C --> D["Missing Warrant Detection"]
    D --> E["Adaptive Acquisition"]
    E --> F["Verification and Revision"]
    F --> G["Grounded Answer"]

    G --> H["Evaluation and Traces"]
    H --> I["Harness RSI"]
    I --> B

    H --> J["Counterfactual Supervision"]
    J --> K["Learned Evidence Value"]
    J --> L["Trained Verifier"]

    K --> E
    L --> F

    G --> M["SPARK Competition"]
```

这套设计最重要的好处，是第一阶段和第二阶段可以共享几乎全部的基础设施。

第一阶段我们获得一个可以参加比赛的系统，同时产生高质量的研究数据。

第二阶段我们只需要逐步替换其中的决策模块，就可以严格比较 Learning 到底带来了多少增益。

---

**最后，我想总结一下我认为我们现在真正应该做的事情。**

我们目前缺少的确实包括 Embedding Retrieval、LLM Reader 和更好的 Verifier，但这些主要解决系统能力的问题。

真正值得研究的是：

> 在系统已经具备检索、阅读和推理能力之后，它如何知道自己还缺什么，以及获得什么信息最值得？

第一阶段，我们通过 Harness 把这个问题显式地表达出来，让它可以执行、检查和测量。

第二阶段，我们再让模型从大量这样的经验中，学习如何做出更好的判断。

**先让推理过程变得可验证，再让证据价值变得可学习。**

我认为这应该是我们接下来整个 SPARK Competition + Research 项目的主线。
