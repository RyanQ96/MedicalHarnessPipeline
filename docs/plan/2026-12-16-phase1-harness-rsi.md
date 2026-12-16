# Phase 1 计划：冻结模型下的 Harness + RSI

**2026-12-16 → 2027-01-15（代码冻结）**。输入：[`docs/SPARK_v02.md`](../SPARK_v02.md)、
[研究讨论 v03](../notes/2026-12-16-research-notes-v03.md)、[`docs/results/`](../results/)。

本阶段不做 fine-tuning、RL 或任何参数学习（包括小的 value model）。所有改进来自四个地方：harness 结构、
检索工具、prompt 与策略、RSI 外环。是否启动 Phase 2（学习证据价值），由本阶段 W6 测出的 headroom 决定。

## 12 月 16 日启动调整

- 优先跑通冻结权重的 pipeline，改善可靠性和准确率。W6 中为训练专门做的分支数据生产以及 fine-tuning 准备推迟到这两个条件有实验证据后。论文定位稍后讨论。保留已有运行日志和小规模诊断对照。
- [W0 首轮实测](../results/2026-12-16-w0-pilot.md) 开始检查评估器，校准与工程可并行。校准完成前先用代理分做诊断，暂缓自动采纳 RSI 候选。
- 专家时间优先用于医学含义有分歧、可能改变结论的项目和少量一致性抽查。先跑自动检查，初筛后再决定是否需要复核。校准样本量取决于实际误差和不确定性。定向抽样只为找错。
- Evidence Memory 先记录文献、片段、引用和轮次，接着验证增量改写。可用相同输入和预算比较表格与图表示对重复研究、跨研究推论和证据遗失的影响。

## 0　结论

1. **先修评价，再优化。** 现在的 judge 会把笼统的句子匹配到带具体数字或具体试验的 nugget。`s0-q35-iter2`
   的 PMT2_5 记为覆盖 7/9 个 nugget，其中至少 5 个是这种误判，例如"meta 分析未证明净获益"被算作覆盖了
   "USPSTF 纳入 13 项试验"。在这个 judge 上做 RSI，系统会学到"写得越笼统分越高"。所以 W0（judge v2、
   校准、扩开发集）是使用总分驱动自动优化的前置条件。
2. **竞赛主线（P0）**：检索（深池 + cross-encoder rerank + dense）→ 证据利用（rerank 选句、保留已支持事实、
   增量修订、简洁性）→ 验证与修复 → 离线 Docker。
3. **研究主线（P1）**：结构化 Evidence → 显式 Inference / Warrant → warrant 驱动的取证动作。分支实验 v2
   产出可信的动作价值数据，用来检验 H1（relevance–value gap）和 H2（warrant–value connection）。
4. **RSI 外环**：先在受限的搜索空间里做（配置、外置 prompt、策略规则顺序），带锁定验证集、噪声地板和守门
   指标。代码改动仍然由人审。
5. **报名截止是门户上的 2027-01-01 23:59 ET**，这一步只能你来做。

## 1　现状（截至本计划提交）

| 层 | 已有 | 实测问题 |
|---|---|---|
| 语料与索引 | PubMed 快照 3,917 万条（BM25：title / abstract / MeSH）；PMC 白名单 53.2 万篇、2,252 万段落（BM25） | 没有 dense；语义和同义匹配全靠 planner 生成的 query |
| 融合 | **2026-12-16 修复**：每个 (query, 索引) 排名单独计 RRF；每轮检索单独计分，动作轮有自己的候选名额 | 修复前，全文命中的排名整体后移约 50 位；每个动作自己的前 8 篇里只有 0–2 篇能新进入候选池 |
| 选句 | 词法打分 × 轮内文章先验，共 24 句，每篇 ≤3 句（被精读全文的文章 ≤6 句） | 词法打分会漏掉相关句：PMT2_6 的 41066010 在候选池里，却一句都没被选上 |
| 写作 | 一次性生成（JSON 约束），3–7 句，每句引用 E-id | 每轮从头重写，会丢掉已支持的事实；答案偏笼统，很少写出具体数字 |
| 动作与策略 | S1 固定顺序：SEARCH_FACET > READ_FULLTEXT > SEARCH_COUNTER，最多 2 轮 | 修复后，12 个动作里 10 个改变了证据，8 个的新证据被下一版答案引用；但 S1 的 GNF1 仍低于 S0（0.384 vs 0.505），新增事实带来更多不匹配的 claim |
| 验证 | 导出时逐字回查 excerpt；可选的 LLM 逐句支持检查（默认关闭） | 没有数字、否定词、限定词检查，也没有修复步骤 |
| 评价 | 6 道 demo 共 40 个 nugget；judge 是 Qwen3-30B-A3B；bootstrap 比较；`medharness recall` | judge 偏宽松（见上）；PMT2_5 引用的 USPSTF 报告不在语料里，对应的 nugget 不可能被有据覆盖；n=6 |
| 研究数据 | `medharness branch`：单步、全候选、统一 continuation | continuation 从头重写，分支差异里混着写作噪声；没有 REWRITE-only 和 ORACLE 对照 |

示例文献的流失情况（Qwen3.5-35B，S0，修复后；语料内共 11 篇）：初始轮 top-30 有 5 篇，进入 writer 证据
4 篇，被引用 3 篇。其余损失分三类：

- PMT2_3 的 2 篇、PMT2_4 的 2 篇图谱论文、PMT2_6 的 WHI 综述，都不在 BM25 前 1000 名里。需要 dense 检索或更好的 query。
- PMT2_1 的 34248972 排在第 130 位。需要加深候选池再 rerank。
- PMT2_6 的 41066010 已经在候选池里，但一句都没被选上。需要用 rerank 选句。

## 2　原则

- 比赛和研究用同一套代码。每个模块都可替换，每一步都写 trace。
- **先看阶段指标，再看总分。** 每个改动都必须先在它负责的阶段指标上（召回、利用率、精度、成本）有可测的
  变化。n=6 的总分只作参考。
- 能确定性检查的就用程序：引用、数字、逻辑条件都用程序检查；语义判断交给 LLM；价值判断留给 Phase 2 去学。
- 数据纪律：dev 和 locked 两个 split 分开，同主题、同族的变体不跨 split；locked split 在冻结前只开一次。

## 3　研究问题在本阶段怎么落地

| 研究问题（v03 笔记） | 本阶段做法（冻结模型） | 产出 |
|---|---|---|
| Inference-conditioned evidence representation | W3 Finding + W4 Inference / Warrant | 推论对象和缺失条件写进 trace |
| Discriminating evidence identification | W4.3 从缺口生成证据需求 | SEARCH_WARRANT / INSPECT 的命中率和 ΔU |
| Adaptive evidence acquisition | S1 v2 规则，再由 RSI 优化规则 | dev 集上的质量–成本曲线 |
| Value-based budget allocation | W6 用分支实验测量，本阶段不学习 | ΔU 数据集、headroom、决策门 |
| H1 relevance–value gap | W6：rerank 相关性分数 vs 实测 ΔU | 二者的相关性 |
| H2 warrant–value connection | W6：warrant 定向搜索 vs facet 搜索 | ΔU 对比 |
| H3 learnability | Phase 2 | — |

## 4　目标架构

```mermaid
flowchart TD
    Q["Question"] --> P["Planner<br/>facets + queries (+HyDE)"]
    P --> B["BM25<br/>PubMed + PMC"]
    P --> D["Dense<br/>MedCPT"]
    B --> F["RRF per ranking<br/>per-round quota"]
    D --> F
    F --> R["Cross-encoder rerank<br/>articles, then sentences"]
    R --> E["Evidence Reader<br/>Finding objects + validator"]
    E --> M["Evidence memory<br/>findings by study"]
    M --> I["Inference objects<br/>+ warrant checker"]
    I --> G["Missing warrants<br/>-> evidence requirements"]
    G --> A["Candidate actions"]
    A --> C{"Controller<br/>S1 rules (S2 later)"}
    C -->|search / inspect| F
    C -->|narrow / separate| I
    C -->|stop| W["Incremental writer<br/>keep / add / qualify / retract"]
    W --> V["Verify + repair<br/>deterministic + semantic"]
    V --> O["Export"]
    O --> T["Traces + evaluation"]
    T --> X["RSI outer loop"]
    X -.-> P
    X -.-> F
    X -.-> W
    X -.-> C
```

| 模块 | 代码位置 | 状态 |
|---|---|---|
| BM25、融合 | `index.py`、`pipeline.retrieve` | ✅ 已有（融合已于 12-16 修复） |
| Dense、rerank | 新建 `medharness/dense.py`、`medharness/rerank.py` | W1 |
| 选句、保留、增量修订 | `pipeline.select` / `pipeline.compose` | W2 |
| Evidence Reader、study linking | 新建 `medharness/reader.py` | W3 |
| 验证与修复 | 新建 `medharness/verify.py` | W3 |
| Inference / Warrant | 新建 `medharness/warrants.py` | W4 |
| 动作与策略 | `policy.py` | W2–W4 |
| 评价、归因、分支 | `evaluate.py`、`policy.rollouts` | W0、W6 |
| RSI 外环 | 新建 `medharness/rsi/` | W5 |
| 部署 | 新建 `deploy/`（Dockerfile、启动脚本、资源说明） | W7 |

## 5　工作流

### W0 评价基础（P0，第 1 周，前置）

- **Judge v2**
  - 给每个 nugget 加 `key_elements` 字段（实体、数字、方向、人群、具体研究）。匹配时要求 claim 陈述出
    nugget 的全部关键要素：缺数字或缺具体研究名，就不算匹配。支持判定只看提交的 excerpt。
  - 换一个和 writer 不同家族的 judge。首选 `openai/gpt-oss-120b`（Apache-2.0，单张 B200 可跑；HF 可下载），
    在校准集上和现在的 Qwen3-30B 比较一致率，再决定用哪个。GPU 1–3 目前空闲。
  - 校准集：从现有 run 里抽约 150 个 (claim, nugget) 匹配对和约 100 个 (claim, excerpt) 支持对。先机器初标。
    只将高影响歧义交专家，另留独立概率样本估计误差。样本充足后，报告 judge 的 precision、recall 和 κ。
    **验收**：匹配 precision ≥ 0.9，支持判定一致率 ≥ 0.85。
  - 同一份答案打两次分（换 seed，或用两个 judge），估计评价本身的噪声。
- **Gold 清理**：PMT2_5 里只能由 USPSTF 报告支持的 nugget 标为 `out_of_corpus`。GNR 同时报告剔除和保留
  两个版本，并允许语料内的等价来源。
- **开发集 v1**：24 道 dev 题 + 12 道 locked 题，另加 6 道 demo 作回归。来源：
  1. 语料内近两年的综述和系统综述。把标题或研究目的改写成问题，用摘要结论作参考答案；LLM 抽取 nuggets
     和 key_elements，再人工抽检。综述引用、且在语料内的 PMID 作为召回诊断用的 gold 文献。评测分两种设置：
     允许检索到这篇综述本身（贴近比赛），以及排除它（clean-room，论文用）。
  2. TREC BioGen（官方列出的往届相关比赛）的 topics 和评估数据。agent 的 shell 连不上 nist.gov 和
     github.io，需要你下载后放到 devserver。
  3. 由医学合作者优先复核自动核对后仍有歧义的关键结论，锁定集与开发集隔离。
- **诊断**：把 `medharness recall`（12-16 已加）扩展成每题的"首个损失阶段"归因，并在每次 run 后自动生成。
  损失阶段包括：没召回、没进候选池、没被选句、没写进答案、写了但不被支持。

### W1 检索（P0，第 1–2 周）

- **W1.1 RRF 修复**：✅ 12-16 已完成，见 [iter3 报告](../results/2026-12-16-iter3-rrf-fix.md)。
- **W1.2 深池 + rerank**：每条 query 从 PubMed 取 top-200、从 PMC 段落取 top-500。cross-encoder
  （`ncbi/MedCPT-Cross-Encoder`，对照 `BAAI/bge-reranker-v2-m3`）给 (问题, 标题 + 摘要 + 最佳段落) 打分，
  取 top-30。动作轮的结果也先 rerank，再分配名额。
  **验收**：dev 集上 gold 文章的 recall@30 提升，单题检索延迟 < 5 秒。
- **W1.3 Dense**：用 `ncbi/MedCPT-Article-Encoder` 编码约 2,900 万条有摘要的记录（768 维，FP16 约 45 GB；
  FAISS IVF-PQ 可以压到几 GB），查询端用 `MedCPT-Query-Encoder` 在线编码，作为第三个 RRF 通道。先用 1%
  样本实测吞吐和召回增益，再决定是否全量编码。
  **门槛**：dev 集 gold recall@100 提升至少 10 个百分点，或者 PMT2_3、PMT2_4 这类失败至少找回一半。
  MedCPT 的许可证是 NCBI 的自定义条款（HF 上标为 other），用于正式提交前需要核对。
- **W1.4 Query**：加入以实体为中心的 query、HyDE（先写一段假想摘要再拿去检索）、专门找综述和指南的
  query。planner 的 facets 只覆盖问题明确要求的维度。
- **暂不做 UMLS / UTS**：诊断显示同义词不是主要失败原因；UTS 需要授权，agent 的网络也连不上。等 dense
  做完再评估。

### W2 证据利用（P0，第 2 周）

- **W2.1 rerank 选句**：选句改用同一个 cross-encoder（query = 问题 + facet），替代词法打分。
- **W2.2 Preservation**：上一版答案引用过、且通过验证的 span 默认保留；动作新带来的证据有保留名额
  （`select.action_slots`）。
- **W2.3 增量修订**：writer 收到当前答案和新证据后，对每句给出 keep / add / qualify / retract，而不是从头
  重写。trace 里记录每句的更新类型（对应 v02 里"用新增 / 限定 / 撤销 / 保持描述更新"）。
- **W2.4 简洁性**：GNP 会惩罚参考答案以外的事实，所以要按问题类型限制句数、去掉背景句，并要求写出证据里
  的具体数字和研究名（直接针对 PMT2_5 这类笼统的答案）。
- **验收**：dev 集上 S1 ≥ S0；动作带来的新证据被引用的比例上升；用 REWRITE-only 对照测出写作噪声地板。

### W3 结构化证据与验证（P1，第 2–3 周）

- **W3.1 Evidence Reader**：对候选池前约 12 篇，每篇抽取 0–4 个 Finding，字段包括 claim、population、
  intervention / exposure、comparator、outcome、direction、magnitude / CI、design、follow-up、研究名或注册号、
  span_ids。用 Python validator 检查：span_id 必须存在；字段里的数字必须出现在对应 span 的原文里；未知字段
  写 `unknown`。
- **W3.2 Study linking**：注册号（NCT…）、试验名（WHI、ASPREE…）、队列名先做确定性匹配，模糊的情况交给
  LLM。每个 Finding 带 study_id，避免同一项研究被重复计数。
- **W3.3 确定性检查**：逐字回查（已有）、数字 / 单位 / 否定词一致性、限定词漂移（only、all、causes、
  therefore、overall）。
- **W3.4 语义验证与修复**：用独立的 verifier 逐句判定 supported / partial / contradicted / insufficient，并
  给出一个可被支持的较弱版本。修复顺序：换 span → 拆句 → 收窄 → 删除。最多 2 轮，超时就回退到已验证的
  版本。
- **W3.5 冲突校准**：只有双方都有引用证据时才写冲突句，并区分口径差异、真实分歧和证据不足。

### W4 推论与 warrant（P1，研究核心，第 3 周）

- **W4.1 Inference object**：跨研究的句子必须声明 inference_type 和 premises（Finding id）。inference_type
  包括 generalization、comparison / effect modification、net benefit、conflict、taxonomy alignment、
  causal、novelty。
- **W4.2 Warrant library v0**：把每类推论的必要条件写成 Finding 字段上的谓词，例如
  `effect_modification := same_outcome ∧ compatible_followup ∧ (direct_comparison ∨ interaction_evidence)`。
  确定性 checker 输出三样东西：判定（supported / insufficient / unknown）、缺失条件、退化后的较弱结论。
  LLM 只负责从原文补出 unknown 的字段，而且必须带 span。先做 5 类：generalization、effect modification、
  net benefit、conflict、taxonomy alignment。
- **W4.3 从缺口到动作**：缺失的 warrant → 判别性证据需求 → 新动作：
  - `SEARCH_WARRANT`：针对缺失条件的定向 query。
  - `INSPECT`：在已召回的文章里定位 section、表格或图注。
  - `CHECK_DEPENDENCY`：检查研究是否重叠。
  - `NARROW` / `SEPARATE`：不取证，直接收窄结论或分开陈述。

  S1 v2 的规则顺序：会改变直接答案的缺口 > 未覆盖的必要 facet > 会改变结论的冲突 > 停止。
- **W4.4 受控证据包基准 v0**：从 Q4、Q5、Q6 和 dev 集里的 3–5 道题开始，每题构造四个包：A（原证据）、
  B（加重复证据）、C（加决定性证据）、D（加反证，或去掉推理依据）。用它测 sensitivity、invariance、
  retraction、preservation。

### W5 RSI 外环（P1→P2；第 2 周出原型，第 3–4 周每晚跑）

```mermaid
flowchart LR
    C["champion<br/>config + prompts + rules"] --> R["run dev split"]
    R --> A["attribution report<br/>(W0 diagnostics)"]
    A --> P["proposer LLM<br/>reads failures, proposes K patches"]
    P --> X["run each patch on dev"]
    X --> G{"paired bootstrap<br/>+ guards"}
    G -->|pass| V["confirm on 2nd dev subset"]
    V --> C
    G -->|fail| L["log + discard"]
```

- **搜索空间**：配置旋钮、外置 prompt（移到 `configs/prompts/`，由配置引用）、策略规则的顺序和阈值。补丁是
  结构化的，例如 `{"kind": "config", "set": {"retrieval.docs": 40}}`、
  `{"kind": "prompt", "name": "compose_system", "text": "..."}`。代码改动不在自动搜索空间里，人审后再合入。
- **接受规则**：在 dev 集上做配对 bootstrap，要求 Δ 的 95% 区间下界 > 0（或 P(Δ>0) ≥ 0.9），并且 Δ 超过
  噪声地板。守门指标：引用回查 100% 通过、成本 ≤ 1.2 倍、verifier 判定的 unsupported 率不升、judge v2 抽检
  通过。每一代最多晋升 1 个补丁，晋升前要在第二个 dev 子集上复核。
- **记录**：`runs/rsi/<gen>/` 保存每个候选的 diff、分数、成本和父版本，形成可回放的谱系。
- **对照**：方法基线是 GEPA 风格的反思式 prompt 进化；消融是在同一搜索空间里做随机搜索。
- **起步旋钮**：检索深度、rerank top-k、spans、max_per_doc、句数范围、planner / composer prompt。

### W6 反事实分支 v2（P2，第 3–4 周；Phase 2 的数据来源）

- **分支**：
  - STOP。
  - REWRITE-only：同样的证据换 seed 重写，测写作噪声。
  - 3–5 个真实动作。
  - ORACLE-INJECT：把核验过的关键证据直接放进证据集，测利用上限。
- **continuation**：使用 W2 的 preservation + 增量修订，否则测到的只是 continuation 的副作用。
- **规模**：24 题 × 2 个状态 × 约 6 个分支 ≈ 288 个终态；不确定的动作重复 2–3 个 seed。
- **输出**：
  - headroom：最佳可行动作 vs STOP vs S1 规则。
  - regret。
  - 结果类型 z 的分布：判别证据 / 普通事实 / 冗余 / 失败。
  - 相关性分数与 ΔU 的相关性（H1）。
  - warrant 定向搜索 vs facet 搜索的 ΔU（H2）。
- **决策门**：如果最佳可行动作相对 STOP 的平均增益低于噪声地板，Phase 2 就不训练 value model，先回去改进
  检索和写作。

### W7 部署（P0，第 4 周）

- 离线 Docker 镜像：模型权重、BM25 和 dense 索引、代码、配置。
- 冷启动和崩溃恢复脚本。
- CPU / RAM / GPU / 磁盘需求说明。
- 用 200 道合成问题压测吞吐（预算：约 1,000 题、10 个生产日）。
- 官方 validation script 发布后照跑。
- 所有大文件的 SHA-256 清单，供冻结核验用。

## 6　时间线

| 周 | 日期 | 交付 | 门槛 |
|---|---|---|---|
| 1 | 12/16–12/22 | RRF 修复 ✅、`recall` 诊断 ✅、judge v2 + 校准集、dev 集 v1、深池 + rerank、dense 1% 试点 | judge 匹配 precision ≥ 0.9；rerank 提升 dev 集 gold recall@30 |
| 2 | 12/23–12/29 | rerank 选句、preservation + 增量修订、简洁性控制、Evidence Reader v0、验证与修复 v0、RSI 原型 | dev 集上 S1 ≥ S0；动作新证据的被引用率上升 |
| 3 | 12/30–1/5 | dense 全量（过门槛时）、Inference / Warrant v0、SEARCH_WARRANT / INSPECT、分支 v2（24 × 2）、RSI 每晚跑 | 证据包基准上 retraction / preservation 达标 |
| 4 | 1/6–1/12 | 锁定候选（S0+、S1+）、locked split 一次性检查、Docker 与压测、1/7 答疑会提问 | 全题完成率 100%，断网可跑，吞吐达标 |
| 冻结 | 1/13–1/15 | 哈希归档、系统文档、提交 | — |

如果延误，按 P0 → P1 → P2 的顺序取舍：W0、W1、W2、W7 必须保住；W4 和 W6 可以只做小规模版本。

## 7　每次 run 的指标面板

- **召回**：gold 文章在候选池、top-30、writer 证据、引用各阶段的比例；首个损失阶段的分布。
- **利用**：改变了证据的动作比例、新证据被引用的比例、REWRITE 噪声地板。
- **质量**：GNP、GNR、GNF1（judge v2）、CCA（两种空集约定）、verifier 判定的 unsupported 率、数字错误数。
- **成本**：每题 tokens、每题秒数、GPU 秒、峰值显存。
- **稳定性**：完成率、错误率、回退比例。

## 8　本阶段明确不做

- 任何参数学习：LLM fine-tuning、RL、value model。这些属于 Phase 2，按 W6 的决策门决定。
- 全量知识图谱、多步 RL 规划。
- UMLS / UTS 扩展（dense 之后再评估）。

## 9　外部依赖（不阻塞本地开发）

1. 门户报名，1/1 23:59 ET 截止。
2. 门户上的 *Challenge FAQ*、*Submission Timeline*，以及除 6 道 demo 外是否还有 validation set。
3. 外部开发数据：TREC BioGen（以及你想用的 BioASQ 等）需要你下载后放到 devserver，agent 的 shell 访问不了
   这些站点。
4. 已有医学合作者。按需安排少量复核，不预设每周工时。
