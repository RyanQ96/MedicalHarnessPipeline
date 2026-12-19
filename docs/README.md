# MedHarness · Research dashboard

**Context** · [Questions, answers & references](questions/README.md) · [Interactive report](dashboard/index.html) · [W19 and W19B results](results/2026-12-19-w19.md) · [Expert review](calibration/README.md)

## Context

NIH SPARK Task 2 asks for a written synthesis of biomedical research with evidence for each sentence. MedHarness searches a frozen PubMed and PMC collection. It retrieves studies, drafts an answer, checks individual claims against their sources and compares the results across papers.

The [question library](questions/README.md) separates the six competition examples from 152 questions created by the research team. The [W19 study](questions/README.md#w19-verification-study) and [W19B follow-up](questions/README.md#w19b-verification-study) each use six additional questions to test verification in isolation. W19B tests a revised design on different reports. SPARK provided example answers and paper identifiers. The team prepared the individual scoring targets. Each system answer carries its own experiment label, which can differ from the question’s original round.

**Within W19B**, coverage rose from 5/12 targets for A to 7/12 for I and P. Grounded coverage rose from 5/12 to 6/12. One sentence supporting a previously credited target now had only partial citation support. The verifier found usable study descriptions in 3 of 11 attempts across 12 reports.

**For medical reviewers** start with the assigned blind form. W19 adds an [optional one-item citation check](w19_review/review.html) for independent review. No new full assignment is needed. The [W17](w17_review/review.html) and [W18](w18_review/review.html) forms remain unchanged. See the [W19 coordinator guide](w19_feedback.md). The [expert reading copy](questions/reading.html) shows answers and references for subsequent discussion. [Verifier test claims](questions/controls/README.md) are separate because some contain intentional errors.

Two local measures answer different questions. Target coverage checks whether both readers found the requested information. Citation support checks whether the excerpts attached to one sentence support its entire claim. These exploratory results have no official competition standing.

**NIH SPARK · PubMed/PMC Task 2** &nbsp; | &nbsp; [Challenge notes](rules.md) · [Research plan](SPARK_v02.md) · [All experiments](results/)

**Read here on GitHub** for paired results and cases. For the interactive workflow, prompt inspector and run explorer, open [dashboard/index.html](dashboard/index.html), choose **Download raw file**, then open the saved file in a browser. No server or installation is required.

## W19 · Can verification preserve study identity?

W19 tests the original design on six team questions. M gives the evidence locator report metadata and separately checks for mismatched publication years. I can replace a leading date with a study description supported by the cited paper. P also treats a middle dot in a percentage as a decimal point.

The four methods see identical input claims and citations within this panel. Each question has two provisional targets. This study isolates verification. Compare methods within each panel because the reports and designs differ.

| Verifier | Coverage | Grounded | Full citation support | Overreach | Empty | Rereads | Tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **A** · Existing verifier | 5/12 | 5/12 | 10/10 | 0 | 0 | 12 | 32,609 |
| **M** · Report metadata and year check | 4/12 | 4/12 | 6/6 | 0 | 1 | 12 | 37,237 |
| **I** · M + study description | 4/12 | 4/12 | 6/6 | 0 | 1 | 12 | 41,310 |
| **P** · I + decimal normalization | 4/12 | 4/12 | 6/6 | 0 | 1 | 12 | 41,310 |

Coverage counts targets credited by both AI readers. Grounded counts credited targets that also passed the citation check. Full support and overreach count sentences. An empty output contributes no sentences. Rereads and tokens cover verification alone.

Each method receives twelve claims. A dash means no study description was attempted. Identity counts successful replacements.

| Verifier | Usable descriptions / attempts | Identity | Narrowed | Omitted |
| --- | ---: | ---: | ---: | ---: |
| **A** | — | 0 | 10 | 2 |
| **M** | — | 0 | 6 | 6 |
| **I** | 0/12 | 0 | 6 | 6 |
| **P** | 0/12 | 0 | 6 | 6 |

Open a question to compare the **F** input and all four outputs with their citations. The table shows the number of targets credited out of two.

| W19 team question | A | M | I | P |
| --- | ---: | ---: | ---: | ---: |
| [Q1](questions/W19/W19_EXT_01.md) · For empagliflozin versus placebo in heart failure, what hazard ratio for cardiovascular death or hospitalization for heart failure did each trial report? Compare the 2020 report enrolling patients with an ejection fraction of 40% or less and the 2021 report enrolling patients with an ejection fraction above 40%. | 0 | 0 | 0 | 0 |
| [Q2](questions/W19/W19_EXT_02.md) · What efficacy against COVID-19 did the two mRNA vaccine trials estimate in their primary analyses? Compare the 2020 report on BNT162b2 with doses 21 days apart and the 2021 report on mRNA-1273 with doses 28 days apart. | 2 | 2 | 2 | 2 |
| [Q3](questions/W19/W19_EXT_03.md) · How did annualized severe asthma exacerbation rates with dupilumab and placebo compare in two trials of uncontrolled asthma? For the 2018 report enrolling patients aged 12 or older, what were the rates with 200 mg every two weeks and matched placebo in the overall population? For the 2021 report enrolling children aged 6 to 11, what were the rates in the type 2 inflammatory phenotype population? | 1 | 1 | 1 | 1 |
| [Q4](questions/W19/W19_EXT_04.md) · What hazard ratio for the composite of cardiovascular death, nonfatal myocardial infarction or nonfatal stroke did each trial of weekly semaglutide versus placebo find? Compare the 2016 report in patients with type 2 diabetes on standard care and the 2023 report in patients with preexisting cardiovascular disease, a BMI of at least 27 and no history of diabetes. | 0 | 0 | 0 | 0 |
| [Q5](questions/W19/W19_EXT_05.md) · In rheumatoid arthritis trials with background methotrexate, what percentages of patients achieved an ACR20 response at week 12 with each JAK inhibitor and its placebo control? Compare the 2017 report on baricitinib with 3:3:2 randomization and the 2019 report on upadacitinib with 2:2:1 randomization. | 2 | 1 | 1 | 1 |
| [Q6](questions/W19/W19_EXT_06.md) · In severe eosinophilic asthma, by what percentage did the exacerbation rate fall with intravenous mepolizumab 75 mg versus placebo in each trial? Compare the 2012 report from 81 centers in 13 countries and the 2014 report that also included a subcutaneous treatment arm. | 0 | 0 | 0 | 0 |

[Study report](results/2026-12-19-w19.md) · [Protocol](results/w19-protocol.md) · [Scores](results/w19/summary.json) · [Inputs, outputs and citations](questions/README.md#w19-verification-study) · [W16 Q6 replay, excluded from scores](results/w19/regression.json)

## W19B · Can an independent methods description identify the study?

After W19 we revised the design and tested six new team questions on different reports. M checks publication years separately and keeps metadata out of the evidence locator. I independently extracts a study description from the methods to replace a leading date. P also treats a middle dot in a percentage as a decimal point.

The four methods see identical input claims and citations within this panel. Each question has two provisional targets. This study isolates verification. Compare methods within each panel because the reports and designs differ.

| Verifier | Coverage | Grounded | Full citation support | Overreach | Empty | Rereads | Tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **A** · Existing verifier | 5/12 | 5/12 | 6/6 | 0 | 1 | 12 | 33,012 |
| **M** · Separate year check only | 5/12 | 5/12 | 6/6 | 0 | 1 | 12 | 33,012 |
| **I** · M + independent methods description | 7/12 | 6/12 | 7/8 | 0 | 1 | 9 | 34,123 |
| **P** · I + decimal normalization | 7/12 | 6/12 | 7/8 | 0 | 1 | 9 | 34,123 |

Coverage counts targets credited by both AI readers. Grounded counts credited targets that also passed the citation check. Full support and overreach count sentences. An empty output contributes no sentences. Rereads and tokens cover verification alone.

Each method receives twelve claims. A dash means no study description was attempted. Identity counts successful replacements.

| Verifier | Usable descriptions / attempts | Identity | Narrowed | Omitted |
| --- | ---: | ---: | ---: | ---: |
| **A** | — | 0 | 6 | 6 |
| **M** | — | 0 | 6 | 6 |
| **I** | 3/11 | 3 | 5 | 4 |
| **P** | 3/11 | 3 | 5 | 4 |

Open a question to compare the **F** input and all four outputs with their citations. The table shows the number of targets credited out of two.

| W19B team question | A | M | I | P |
| --- | ---: | ---: | ---: | ---: |
| [Q1](questions/W19B/W19B_EXT_01.md) · In cystic fibrosis with a G551D-CFTR mutation, how many percentage points greater was the change from baseline through week 24 in percent predicted FEV1 with ivacaftor than with placebo? Compare the 2011 report enrolling participants aged 12 or older and the 2013 report enrolling children aged 6 to 11. | 1 | 1 | 1 | 1 |
| [Q2](questions/W19B/W19B_EXT_02.md) · For previously untreated advanced clear-cell renal-cell carcinoma, what hazard ratio for death did each combination achieve versus sunitinib? Compare the 2018 report on nivolumab plus ipilimumab in the intermediate- and poor-risk population and the 2019 report on pembrolizumab plus axitinib in the intention-to-treat population at the first interim analysis. | 1 | 1 | 2 | 2 |
| [Q3](questions/W19B/W19B_EXT_03.md) · What annualized bleeding rates were reported for weekly emicizumab prophylaxis and no prophylaxis in the randomized comparisons in hemophilia A? Compare the 2017 report in participants with factor VIII inhibitors previously treated episodically with bypassing agents (groups A and B) and the 2018 report in participants without inhibitors previously treated episodically with factor VIII (groups A and C). | 1 | 1 | 2 | 2 |
| [Q4](questions/W19B/W19B_EXT_04.md) · In postmenopausal women with osteoporosis, how much lower was the relative risk of vertebral fractures at 24 months with initial romosozumab versus the respective control? Compare the 2016 placebo-controlled report in which both groups switched to denosumab and the 2017 report enrolling women with a fragility fracture in which both groups received alendronate after the first year. | 2 | 2 | 2 | 2 |
| [Q5](questions/W19B/W19B_EXT_05.md) · Among responders to ustekinumab induction, what percentages were in remission at week 44 with maintenance ustekinumab every 8 weeks and with placebo? Compare the 2016 report on Crohn&#x27;s disease using a CDAI score below 150 and the 2019 report on ulcerative colitis using a total Mayo score of 2 or less with no subscore above 1. | 0 | 0 | 0 | 0 |
| [Q6](questions/W19B/W19B_EXT_06.md) · With monthly fremanezumab and placebo, what percentages of participants had at least a 50% reduction in the specified monthly day count? Use headache days for the 2017 chronic migraine report with a 675 mg initial dose in the monthly arm and migraine days for the 2026 episodic migraine report enrolling participants aged 6 to 17 with weight-based dosing. | 0 | 0 | 0 | 0 |

[Study report](results/2026-12-19-w19.md) · [Protocol](results/w19b-protocol.md) · [Scores](results/w19b/summary.json) · [Inputs, outputs and citations](questions/README.md#w19b-verification-study) · [W16 Q6 replay, excluded from scores](results/w19b/regression.json)

## W18 · Does the first draft suffice?

On the same 12 W17 development questions, compare three early drafts against one. The three-draft path uses the last valid attempt. The one-draft path uses the first attempt from that sequence. Both paths reran the later steps, including retrieval and verification.

| W18 method | Two-reader coverage | Full citation support | Cross-paper full | Empty | Logical tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| **A3** · Baseline · three drafts | 37/48 | 71/77 | 6/9 | 0 | 1,647,887 |
| **A1** · Baseline · one draft | 37/48 | 69/75 | 6/9 | 0 | 1,569,397 |
| **R3** · Early graph · three drafts | 36/48 | 58/62 | 6/8 | 0 | 1,787,124 |
| **R1** · Early graph · one draft | 37/48 | 62/66 | 6/7 | 0 | 1,721,812 |

Compare A3 → A1 for the baseline and R3 → R1 for the early graph. Each path counts shared work in full. Matching deterministic requests shared model responses, so replay time cannot predict production latency. Both pairs address the same questions. Generalization needs a fresh cohort.

[W18 study](results/2026-12-19-w18.md) · [Protocol](results/w18-protocol.md) · [Paired results](results/w18/summary.json) · [All answers and sources](questions/README.md#w17--12)

## W17 · Early study context

**Keep the current competition configuration.** In 12 new questions, the early graph gained five targets and lost two. It also left one answer empty, used 14.3% more generation tokens and reduced full citation support by 6.1 percentage points. A separate cross-paper check was inconclusive on all six sentences it examined.

Open the English HTML at **W12–19B** for any pair of methods or **Notebooks** for the original prompts, recorded answers, checks and sources. For the W17 assignment, distribute only its [eight-item blind form](w17_review/review.html). [Review instructions and previous packets](calibration/README.md).

| W17 method | Two-reader coverage | Full citation support | Cross-paper full | Empty | Tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| **A** · Frozen baseline | 26/48 | 59/62 | 3/5 | 0 | 1,514,285 |
| **C** · Late graph | 26/48 | 59/62 | 3/5 | 0 | 1,552,741 |
| **D** · Late graph with planning | 26/48 | 59/62 | 3/5 | 0 | 1,565,968 |
| **R** · Early graph | 29/48 | 49/55 | 3/6 | 1 | 1,730,544 |
| **B** · Early graph with audit | 29/48 | 49/55 | 3/6 | 1 | 1,747,365 |

B vs A was the prespecified comparison. R and B produced identical answers. R beat A on four questions, tied on seven and lost on one (two-sided sign test p = 0.375). The two masked AI readers came from the same model family. These local scores await clinical review.

All five gains used fully supported sentence groups. Three already had one reader vote in A. Three extra partial ratings came from Q7, Q10 and Q11, where target coverage did not change. Both paths began with the same 432 excerpts. Instructions, report context and links changed together, so this experiment cannot isolate the effect of the links.

[W17 protocol](results/w17-protocol.md) · [Paired results](results/w17/paired.csv) · [Citation and evidence analysis](results/2026-12-19-pipeline.md)

## Experiments since W11

Compare methods within their cohort. W15 tested additions to frozen W14 answers. Its counts are incremental. Each linked report includes the study design and limits.

| Round | Question | Comparison | Result |
| --- | --- | --- | --- |
| [W19](results/2026-12-19-w19.md) | Can verification preserve study identity? | A 5/12 · M 4/12 · I 4/12 · P 4/12 | Component study on fixed claims with 12 targets |
| [W19B](results/2026-12-19-w19.md) | Can an independent methods description identify the study? | A 5/12 · M 5/12 · I 7/12 · P 7/12 | Revised verifier on six different questions |
| [W18](results/2026-12-19-w18.md) | What changes when we keep the first draft? | A3 37/48 · A1 37/48 · R3 36/48 · R1 37/48 | Both pairs replay the W17 cohort |
| [W17](results/2026-12-19-w17.md) | What changes when context arrives before writing? | A 26/48 · B 29/48 | Audit made no edits |
| [W16](results/2026-12-18-w16.md) | Can a graph restore missing conditions? | A 34/48 · D 34/48 · C 38/48 | All four extra targets in C came from Q6 |
| [W15](results/2026-12-18-w15.md) | Can one recheck restore a useful claim? | A · recheck only, +4 targets | Three of four additions judged useful |
| [W14](results/2026-12-18-w14.md) | Does repeating the writing step help? | A 52/72 · E2 53/72 · B2 56/72 | B2 kept the input evidence fixed |
| [W13](results/2026-12-18-w13.md) | When should a policy act? | A 51/72 · B 57/72 · D 51/72 | S1 and the late policy used different actions |
| [W12](results/2026-12-18-w12.md) | Can a graph surface mixed evidence? | A 47/72 · G 50/72 | G found five of nine reference disagreements |

### W17 · All 12 questions

Expand any question for target votes and the recorded R answer. Yes requires two votes. Split means one vote and earns no credit. Each support label comes from an independent sentence-level screen.

<details>
<summary><b>Q1 · A 2/4 → R 2/4</b> · For cancer-associated venous thromboembolism, did Hokusai VTE Cancer and Caravaggio both find an incre…</summary>

For cancer-associated venous thromboembolism, did Hokusai VTE Cancer and Caravaggio both find an increase in major bleeding with an oral anticoagulant versus dalteparin? Identify the oral drug and observation period in each trial. For major bleeding and recurrent venous thromboembolism separately, give both arm percentages and the reported effect estimate with its 95% confidence interval, using risk differences for Hokusai VTE Cancer and hazard ratios for Caravaggio.

| Reference target | A | R | B |
| --- | --- | --- | --- |
| In Hokusai VTE Cancer, major bleeding over 12 months was more frequent with edoxaban after initial heparin than with dalteparin (6.9% vs 4.0%, risk difference +2.9 percentage points, 95% CI +0.1 to +5.6). | No | No | No |
| In Caravaggio, major bleeding over 6 months showed no significant increase with apixaban versus dalteparin (3.8% vs 4.0%, HR 0.82, 95% CI 0.40 to 1.69). | Yes | Yes | Yes |
| In Hokusai VTE Cancer, recurrent venous thromboembolism over 12 months occurred in 7.9% with edoxaban and 11.3% with dalteparin (risk difference -3.4 percentage points, 95% CI -7.0 to +0.2). | No | No | No |
| In Caravaggio, recurrent venous thromboembolism over 6 months occurred in 5.6% with apixaban and 7.9% with dalteparin (HR 0.63, 95% CI 0.37 to 1.07). | Yes | Yes | Yes |

**R · S1 · full** In the Hokusai VTE Cancer trial, major bleeding occurred in 6.9% of patients receiving oral edoxaban versus 4.0% of those receiving dalteparin over a treatment period of at least 6 to 12 months, with a risk difference of 2.9 percentage points (95% CI, 0.1 to 5.6). [29231094](https://pubmed.ncbi.nlm.nih.gov/29231094/)

**R · S2 · full** In the Hokusai VTE Cancer trial, recurrent venous thromboembolism occurred in 7.9% of patients receiving oral edoxaban versus 11.3% of those receiving dalteparin over a treatment period of at least 6 to 12 months, with a risk difference of -3.4 percentage points (95% CI, -7.0 to 0.2). [29231094](https://pubmed.ncbi.nlm.nih.gov/29231094/)

**R · S3 · full** In the Caravaggio trial, major bleeding occurred in 22 patients (3.8%) in the apixaban group and in 23 patients (4.0%) in the dalteparin group, with a hazard ratio of 0.82 (95% CI, 0.40 to 1.69; P = 0.60). [32223112](https://pubmed.ncbi.nlm.nih.gov/32223112/)

**R · S4 · full** In the Caravaggio trial, recurrent venous thromboembolism occurred in 32 of 576 patients (5.6%) in the apixaban group and in 46 of 579 patients (7.9%) in the dalteparin group, with a hazard ratio of 0.63 (95% CI, 0.37 to 1.07; P&lt;0.001 for noninferiority). [32223112](https://pubmed.ncbi.nlm.nih.gov/32223112/)

**R · S5 · full** In the Hokusai VTE Cancer trial, edoxaban was associated with a higher rate of major bleeding compared to dalteparin over 6 to 12 months, whereas in the Caravaggio trial, apixaban showed a similar rate of major bleeding to dalteparin over 6 months. [29231094](https://pubmed.ncbi.nlm.nih.gov/29231094/) · [32223112](https://pubmed.ncbi.nlm.nih.gov/32223112/)

</details>

<details>
<summary><b>Q2 · A 3/4 → R 3/4</b> · In newly diagnosed multiple myeloma, what did IFM 2009 and DETERMINATION find about adding upfront aut…</summary>

In newly diagnosed multiple myeloma, what did IFM 2009 and DETERMINATION find about adding upfront autologous transplantation to lenalidomide, bortezomib and dexamethasone (RVD)? For each trial, give the planned duration of lenalidomide maintenance, the median progression-free survival by arm and the reported hazard ratio for progression or death, specifying the reference arm. Was there an overall survival benefit at four years in IFM 2009 or five years in DETERMINATION? Give the survival percentages for both arms.

| Reference target | A | R | B |
| --- | --- | --- | --- |
| In IFM 2009, with one year of lenalidomide maintenance, median progression-free survival was 50 months with transplantation versus 36 months with RVD alone (adjusted HR for progression or death 0.65, RVD alone as reference). | Yes | Yes | Yes |
| In DETERMINATION, with lenalidomide maintenance until progression or unacceptable toxicity, median progression-free survival was 46.2 months with RVD alone versus 67.5 months with transplantation (HR for progression or death 1.53, transplantation as reference). | No | No | No |
| In IFM 2009, four-year overall survival was 81% with transplantation and 82% with RVD alone, with no significant difference. | Yes | Yes | Yes |
| In DETERMINATION, five-year overall survival was 79.2% with RVD alone and 80.7% with transplantation, with no demonstrated overall survival benefit. | Yes | Yes | Yes |

**R · S1 · full** In the IFM 2009 trial, patients in both arms received lenalidomide maintenance for 1 year after induction and consolidation. [PMC5056965](https://pmc.ncbi.nlm.nih.gov/articles/PMC5056965/)

**R · S2 · full** Median progression-free survival was significantly longer in the group that underwent transplantation than in the group that received RVD alone (50 months vs. 36 months; adjusted hazard ratio for disease progression or death, 0.65; P&lt;0.001) in the IFM 2009 Study. [28379796](https://pubmed.ncbi.nlm.nih.gov/28379796/)

**R · S3 · full** Overall survival at 4 years did not differ significantly between the transplantation group and the RVD-alone group (81% and 82%, respectively) in the IFM 2009 Study. [28379796](https://pubmed.ncbi.nlm.nih.gov/28379796/)

**R · S4 · full** In the DETERMINATION trial, among 357 patients in the RVD-alone group and 365 in the transplantation group at a median follow-up of 76.0 months, the risk of disease progression or death was 53% higher in the RVD-alone group than in the transplantation group (hazard ratio, 1.53; 95% confidence interval, 1.23 to 1.91; P&lt;0.001), with median progression-free survival of 46.2 months and 67.5 months respectively. [35660812](https://pubmed.ncbi.nlm.nih.gov/35660812/)

**R · S5 · full** In the DETERMINATION trial, treatment-related adverse events of grade 3 or higher occurred in 78.2% of the RVD-alone group and 94.2% of the transplantation group, and 5-year survival was 79.2% and 80.7% respectively (hazard ratio for death, 1.10; 95% confidence interval, 0.73 to 1.65). [35660812](https://pubmed.ncbi.nlm.nih.gov/35660812/)

**R · S6 · partial** Both the IFM 2009 trial, which utilized a fixed one-year lenalidomide maintenance duration, and the DETERMINATION trial, which administered lenalidomide until disease progression, demonstrated that adding upfront autologous transplantation to RVD significantly improved progression-free survival compared to RVD alone, although neither study reported a statistically significant overall survival benefit at their respective four-year and five-year follow-up intervals. [28379796](https://pubmed.ncbi.nlm.nih.gov/28379796/) · [35660812](https://pubmed.ncbi.nlm.nih.gov/35660812/)

</details>

<details>
<summary><b>Q3 · A 4/4 → R 3/4</b> · After platinum therapy for advanced urothelial cancer, did KEYNOTE-045 and IMvigor211 both show longer…</summary>

After platinum therapy for advanced urothelial cancer, did KEYNOTE-045 and IMvigor211 both show longer overall survival with checkpoint inhibition than with chemotherapy in their respective high PD-L1 groups? Identify each drug and PD-L1 cutoff, then give the subgroup hazard ratio for death with its 95% confidence interval. For the broader safety comparison in each report, what percentages in each arm had severe treatment-related adverse events, and which grades did the report count?

| Reference target | A | R | B |
| --- | --- | --- | --- |
| In KEYNOTE-045, patients with a PD-L1 combined positive score of at least 10% had significantly longer overall survival on pembrolizumab than on chemotherapy (HR for death 0.57, 95% CI 0.37 to 0.88). | Yes | Yes | Yes |
| In IMvigor211, among patients with PD-L1 expression on at least 5% of tumor-infiltrating immune cells (IC2/3), atezolizumab did not significantly prolong overall survival versus chemotherapy (stratified HR for death 0.87, 95% CI 0.63 to 1.21). | Yes | No | No |
| KEYNOTE-045 reported grade 3 to 5 treatment-related adverse events in 15.0% of patients receiving pembrolizumab versus 49.4% receiving chemotherapy. | Yes | Yes | Yes |
| IMvigor211 reported grade 3 to 4 treatment-related adverse events in 20% of patients receiving atezolizumab versus 43% receiving chemotherapy. | Yes | Yes | Yes |

**R · S1 · full** In the KEYNOTE-045 trial, pembrolizumab showed a hazard ratio for death of 0.57 (95% CI, 0.37 to 0.88) compared with chemotherapy in the subgroup of patients with a tumor PD-L1 combined positive score of 10% or more. [28212060](https://pubmed.ncbi.nlm.nih.gov/28212060/)

**R · S2 · full** Treatment-related adverse events of any grade occurred in 60.9% of patients in the pembrolizumab group compared with 90.2% in the chemotherapy group, while grade 3, 4, or 5 events occurred in 15.0% versus 49.4% respectively in the KEYNOTE-045 trial. [28212060](https://pubmed.ncbi.nlm.nih.gov/28212060/)

**R · S3 · full** In the IC2/3 population (n=234), overall survival did not differ significantly between patients in the atezolizumab group and those in the chemotherapy group (median 11·1 months [95% CI 8·6-15·5; n=116] vs 10·6 months [8·4-12·2; n=118]; stratified hazard ratio [HR] 0·87, 95% CI 0·63-1·21; p=0·41), thus precluding further formal statistical analysis. [29268948](https://pubmed.ncbi.nlm.nih.gov/29268948/)

**R · S4 · full** In the broader safety comparison of the IMvigor211 trial, 20% of patients in the atezolizumab arm and 43% of patients in the chemotherapy arm experienced grade 3-4 treatment-related adverse events. [29268948](https://pubmed.ncbi.nlm.nih.gov/29268948/)

</details>

<details>
<summary><b>Q4 · A 1/4 → R 2/4</b> · What did the initial SOLO1, PRIMA and PAOLA-1 reports show about PARP inhibitor maintenance after a re…</summary>

What did the initial SOLO1, PRIMA and PAOLA-1 reports show about PARP inhibitor maintenance after a response to first-line platinum therapy for advanced ovarian cancer? For each trial&#x27;s full study population, identify the treatment and control regimens and give the hazard ratio for progression or death with its 95% confidence interval. Specify the BRCA eligibility restriction in SOLO1. In PAOLA-1, did patients with homologous recombination deficiency but no tumor BRCA mutation also benefit? Give that subgroup&#x27;s hazard ratio and 95% confidence interval.

| Reference target | A | R | B |
| --- | --- | --- | --- |
| In SOLO1, which required a BRCA1 or BRCA2 mutation, maintenance olaparib reduced the hazard of progression or death versus placebo (HR 0.30, 95% CI 0.23 to 0.41). | Split | Yes | Yes |
| In the overall PRIMA population, maintenance niraparib reduced the hazard of progression or death versus placebo (HR 0.62, 95% CI 0.50 to 0.76). | No | No | No |
| In the overall PAOLA-1 population, maintenance olaparib plus bevacizumab reduced the hazard of progression or death versus placebo plus bevacizumab (HR 0.59, 95% CI 0.49 to 0.72). | Split | No | No |
| In the PAOLA-1 subgroup with homologous recombination deficiency and no tumor BRCA mutation, adding olaparib to bevacizumab also reduced the hazard of progression or death versus placebo plus bevacizumab (HR 0.43, 95% CI 0.28 to 0.66). | Yes | Yes | Yes |

**R · S1 · full** In the SOLO1/GOG 3004 trial, the eligibility restriction required patients to have a newly diagnosed advanced ovarian cancer with a BRCA1 and/or BRCA2 mutation. [36082969](https://pubmed.ncbi.nlm.nih.gov/36082969/)

**R · S2 · full** The study was an international, randomized, double-blind, phase 3 trial evaluating olaparib (300 mg twice daily) versus placebo in patients with a complete or partial clinical response after platinum-based chemotherapy. [30345884](https://pubmed.ncbi.nlm.nih.gov/30345884/)

**R · S3 · full** In the 391 randomized patients with newly diagnosed advanced ovarian cancer and a BRCA1/2 mutation, the risk of disease progression or death was 70% lower with olaparib than with placebo (hazard ratio, 0.30; 95% confidence interval, 0.23 to 0.41; P&lt;0.001) after a median follow-up of 41 months, with a 3-year Kaplan-Meier estimate of freedom from disease progression and death of 60% for the olaparib arm versus 27% for the placebo arm. [30345884](https://pubmed.ncbi.nlm.nih.gov/30345884/)

**R · S4 · full** In the SOLO1/GOG 3004 Trial, the median duration of treatment was 24.6 months with olaparib and 13.9 months with placebo, with a median follow-up of 88.9 and 87.4 months respectively, yielding a hazard ratio for overall survival of 0.55 (95% CI, 0.40 to 0.76; P = .0004). [36082969](https://pubmed.ncbi.nlm.nih.gov/36082969/)

**R · S5 · full** The PRIMA trial evaluated niraparib versus placebo as maintenance therapy in patients with stage III or IV ovarian cancer who responded to frontline platinum therapy regardless of their homologous recombination deficiency status. [PMC8681040](https://pmc.ncbi.nlm.nih.gov/articles/PMC8681040/)

**R · S6 · full** In the overall population with a median follow-up of 73.9 months, the overall survival hazard ratio was 1.01 (95% CI 0.84-1.23; P = 0.8834) for niraparib (n = 487) versus placebo (n = 246). [39284381](https://pubmed.ncbi.nlm.nih.gov/39284381/)

**R · S7 · full** In the PAOLA-1 trial subgroup of patients with homologous recombination deficiency (HRD)-positive tumors that did not have BRCA mutations, the hazard ratio for disease progression or death with olaparib plus bevacizumab versus placebo plus bevacizumab was 0.43 (95% CI, 0.28 to 0.66). [31851799](https://pubmed.ncbi.nlm.nih.gov/31851799/)

</details>

<details>
<summary><b>Q5 · A 0/4 → R 0/4</b> · In people taking antihypertensive medication, did renal denervation lower systolic blood pressure more…</summary>

In people taking antihypertensive medication, did renal denervation lower systolic blood pressure more than a sham procedure at six months? Compare the 2014 trial in severe resistant hypertension with the 2018 proof-of-concept trial in uncontrolled hypertension on one to three drugs. For both office and 24-hour ambulatory readings in each trial, give the between-group difference in change from baseline in mm Hg (denervation minus sham), its 95% confidence interval and whether the difference was significant.

| Reference target | A | R | B |
| --- | --- | --- | --- |
| In the 2014 severe resistant hypertension trial, the six-month difference in office systolic blood pressure change with renal denervation versus sham was -2.39 mm Hg (95% CI -6.89 to 2.12). Superiority was not established. | No | No | No |
| In the 2018 trial on one to three drugs, office systolic blood pressure fell significantly more with renal denervation than with sham at six months (difference -6.8 mm Hg, 95% CI -12.5 to -1.1). | No | No | No |
| In the 2014 severe resistant hypertension trial, the six-month difference in 24-hour ambulatory systolic blood pressure change with renal denervation versus sham was -1.96 mm Hg (95% CI -4.97 to 1.06). Superiority was not established. | No | No | No |
| In the 2018 trial on one to three drugs, 24-hour ambulatory systolic blood pressure fell significantly more with renal denervation than with sham at six months (difference -7.4 mm Hg, 95% CI -12.5 to -2.3). | No | No | No |

No sentence survived the final scope review. Citation support has no denominator.

</details>

<details>
<summary><b>Q6 · A 4/4 → R 4/4</b> · Did the two large 2018 placebo-controlled trials of hydrocortisone for septic shock agree on survival …</summary>

Did the two large 2018 placebo-controlled trials of hydrocortisone for septic shock agree on survival and circulatory recovery? Compare hydrocortisone alone in mechanically ventilated patients with hydrocortisone plus fludrocortisone in adults. For each trial give 90-day mortality by arm, the reported relative effect measure and its 95% confidence interval. Also compare median shock duration by arm in the first trial and vasopressor-free days through day 28 by arm in the second, with the P value for each recovery outcome.

| Reference target | A | R | B |
| --- | --- | --- | --- |
| In mechanically ventilated patients with septic shock, 90-day mortality was 27.9% with hydrocortisone alone and 28.8% with placebo (odds ratio 0.95, 95% CI 0.82 to 1.10), a nonsignificant difference. | Yes | Yes | Yes |
| In the combination trial in adults with septic shock, 90-day mortality was significantly lower with hydrocortisone plus fludrocortisone than with placebo (43.0% versus 49.1%, relative risk 0.88, 95% CI 0.78 to 0.99). | Yes | Yes | Yes |
| In the mechanically ventilated cohort, shock resolved faster with hydrocortisone alone than with placebo (median duration 3 versus 4 days, P&lt;0.001). | Yes | Yes | Yes |
| Adults with septic shock given hydrocortisone plus fludrocortisone had more vasopressor-free days through day 28 than those given placebo (17 versus 15 days, P&lt;0.001). | Yes | Yes | Yes |

**R · S1 · full** In the ADRENAL trial, 3658 patients with septic shock undergoing mechanical ventilation were analyzed, with 1832 assigned to hydrocortisone and 1826 to placebo, showing no significant difference in 90-day mortality (27.9% vs. 28.8%; odds ratio, 0.95; 95% CI, 0.82 to 1.10; P=0.50). [29347874](https://pubmed.ncbi.nlm.nih.gov/29347874/)

**R · S2 · full** Patients in the ADRENAL trial receiving hydrocortisone experienced faster resolution of shock compared to placebo (median 3 days vs. 4 days; hazard ratio, 1.32; 95% CI, 1.23 to 1.41; P&lt;0.001). [29347874](https://pubmed.ncbi.nlm.nih.gov/29347874/)

**R · S3 · full** In this multicenter, double-blind, randomized trial (APROCCHSS; NCT00625209) evaluating hydrocortisone plus fludrocortisone versus placebo in patients with septic shock, the 90-day all-cause mortality was 43.0% (264 of 614 patients) in the hydrocortisone-plus-fludrocortisone group and 49.1% (308 of 627 patients) in the placebo group, with a relative risk of 0.88 (95% confidence interval, 0.78 to 0.99). [29490185](https://pubmed.ncbi.nlm.nih.gov/29490185/)

**R · S4 · full** The number of vasopressor-free days to day 28 was significantly higher in the hydrocortisone-plus-fludrocortisone group than in the placebo group (17 vs. 15 days, P&lt;0.001), as was the number of organ-failure-free days (14 vs. 12 days, P=0.003). [29490185](https://pubmed.ncbi.nlm.nih.gov/29490185/)

</details>

<details>
<summary><b>Q7 · A 2/4 → R 2/4</b> · How consistent were the survival and safety findings for adjunctive dexamethasone versus placebo in tu…</summary>

How consistent were the survival and safety findings for adjunctive dexamethasone versus placebo in tuberculous meningitis? Compare the 2004 Vietnamese trial of adolescents and adults with or without HIV with the 2023 trial of adults with HIV in Vietnam and Indonesia. For each overall trial population, give the mortality follow-up period, the reported relative effect on death with its 95% confidence interval, and the serious adverse event counts with arm denominators and P value. Indicate which differences were statistically significant.

| Reference target | A | R | B |
| --- | --- | --- | --- |
| In the 2004 Vietnamese trial including patients with and without HIV, adjunctive dexamethasone significantly reduced nine-month mortality versus placebo (relative risk 0.69, 95% CI 0.52 to 0.92). | No | No | No |
| In the 2023 trial in adults with HIV, the hazard ratio for death over 12 months with dexamethasone versus placebo was 0.85 (95% CI 0.66 to 1.10), without a statistically significant survival benefit. | Yes | Yes | Yes |
| The 2004 trial including patients with and without HIV reported significantly fewer serious adverse events with dexamethasone than with placebo (26 of 274 versus 45 of 271, P=0.02). | No | No | No |
| In the 2023 trial in adults with HIV, the numbers of participants with at least one serious adverse event were similar with dexamethasone and placebo (192 of 263 versus 194 of 257, P=0.52). | Yes | Yes | Yes |

**R · S1 · full** During the 12 months of follow-up in the ACT HIV trial, death occurred in 116 of 263 participants (44.1%) in the dexamethasone group and in 126 of 257 participants (49.0%) in the placebo group, with a hazard ratio of 0.85 (95% confidence interval, 0.66 to 1.10; P = 0.22). [37819954](https://pubmed.ncbi.nlm.nih.gov/37819954/)

**R · S2 · full** The numbers of participants with at least one serious adverse event were similar in the dexamethasone group (192 of 263 participants [73.0%]) and the placebo group (194 of 257 participants [75.5%]) (P = 0.52) in the ACT HIV trial. [37819954](https://pubmed.ncbi.nlm.nih.gov/37819954/)

**R · S3 · partial** In HIV-positive adults with tuberculous meningitis, dexamethasone did not improve survival compared with placebo. [37819954](https://pubmed.ncbi.nlm.nih.gov/37819954/)

**R · S4 · full** In the trial, the incidence of serious adverse events was similar between the dexamethasone group (192 of 263 participants) and the placebo group (194 of 257 participants; P = 0.52). [37819954](https://pubmed.ncbi.nlm.nih.gov/37819954/)

**R · S5 · full** The numbers of participants with at least one serious adverse event were similar in the dexamethasone group (192 of 263 participants [73.0%]) and the placebo group (194 of 257 participants [75.5%]) (P = 0.52). [37819954](https://pubmed.ncbi.nlm.nih.gov/37819954/)

</details>

<details>
<summary><b>Q8 · A 1/4 → R 2/4</b> · For stroke due to basilar artery occlusion, how consistent was the benefit of endovascular treatment o…</summary>

For stroke due to basilar artery occlusion, how consistent was the benefit of endovascular treatment over medical care for reaching a modified Rankin score of 0 to 3 at 90 days? Compare the 2021 trial randomizing within 6 hours and the two 2022 Chinese trials with windows of up to 12 hours and 6 to 24 hours. Give the percentages by arm, the reported ratio and its 95% confidence interval for each. In the 6-to-24-hour trial, how did the same results and the conclusion about benefit change using the original cutoff of 0 to 4?

| Reference target | A | R | B |
| --- | --- | --- | --- |
| In the 2021 trial randomizing within 6 hours, 44.2% with endovascular therapy and 37.7% with medical care reached a modified Rankin score of 0 to 3 at 90 days (risk ratio 1.18, 95% CI 0.92 to 1.50). The benefit was uncertain. | Yes | Yes | Yes |
| In the 2022 Chinese trial randomizing within 12 hours, 46% with thrombectomy versus 23% with medical care reached a modified Rankin score of 0 to 3 at 90 days (adjusted rate ratio 2.06, 95% CI 1.46 to 2.91), a significant benefit. | No | Yes | Yes |
| In the 2022 Chinese trial enrolling patients presenting 6 to 24 hours after symptom onset, 46% with thrombectomy versus 24% with medical therapy alone reached a modified Rankin score of 0 to 3 at 90 days (adjusted rate ratio 1.81, 95% CI 1.26 to 2.60), a significant benefit. | No | No | No |
| Using the original 90-day modified Rankin cutoff of 0 to 4 in the 6-to-24-hour trial, 55% with thrombectomy versus 43% with medical therapy alone met the endpoint (adjusted rate ratio 1.21, 95% CI 0.95 to 1.54). The benefit was no longer statistically significant. | No | No | No |

**R · S1 · full** In the BASICS trial, a favorable functional outcome at 90 days occurred in 44.2% of patients (68 of 154) receiving endovascular therapy compared to 37.7% (55 of 146) receiving standard medical care, with a risk ratio of 1.18 (95% CI, 0.92 to 1.50). [34010530](https://pubmed.ncbi.nlm.nih.gov/34010530/)

**R · S2 · full** At 90 days, good functional status (modified Rankin scale score 0 to 3) occurred in 46% (104 patients) of the thrombectomy group compared to 23% (26 patients) of the control group, with an adjusted rate ratio of 2.06 (95% CI, 1.46 to 2.91; P&lt;0.001) in the Trial of Endovascular Treatment of Acute Basilar-Artery Occlusion. [36239644](https://pubmed.ncbi.nlm.nih.gov/36239644/)

**R · S3 · full** In patients within 12 hours, 46% of the thrombectomy group achieved mRS 0-3 versus 23% in the control group (adjusted RR 2.06; 95% CI 1.46-2.91). [36239644](https://pubmed.ncbi.nlm.nih.gov/36239644/)

**R · S4 · full** The 2021 BASICS trial, which randomized patients within 6 hours, found no significant benefit of endovascular therapy over medical care for a modified Rankin score of 0 to 3 at 90 days, whereas the 2022 Chinese trial, which included patients up to 12 hours, reported a significant benefit with a higher rate of favorable outcomes in the thrombectomy group. [34010530](https://pubmed.ncbi.nlm.nih.gov/34010530/) · [36239644](https://pubmed.ncbi.nlm.nih.gov/36239644/)

</details>

<details>
<summary><b>Q9 · A 2/4 → R 3/4</b> · Did SIRT6 overexpression extend lifespan in the same sexes in the 2012 transgenic mouse study and the …</summary>

Did SIRT6 overexpression extend lifespan in the same sexes in the 2012 transgenic mouse study and the 2021 study in B6 mice? Describe the lifespan findings for males and females in each study. What difference in serum IGF1 did the 2012 investigators find in transgenic males compared with wild-type males? Which two substrates did the 2021 investigators link to the maintenance of hepatic glucose output in aged transgenic mice?

| Reference target | A | R | B |
| --- | --- | --- | --- |
| In 2012, male Sirt6 transgenic mice lived significantly longer than wild-type mice, while females showed no significant lifespan extension. | Yes | No | No |
| The 2021 study found that SIRT6 overexpression extended lifespan in both male and female B6 mice. | Yes | Yes | Yes |
| The 2012 study found lower serum IGF1 in male Sirt6 transgenic mice than in wild-type males. | Split | Yes | Yes |
| The 2021 study linked preserved hepatic glucose output in aged SIRT6 transgenic mice to improved use of lactate and glycerol for gluconeogenesis. | Split | Yes | Yes |

**R · S1 · full** SIRT6 overexpression extended median lifespan by 27% in males and 15% in females of C57BL/6JOlaHsd mice. [PMC8163764](https://pmc.ncbi.nlm.nih.gov/articles/PMC8163764/)

**R · S2 · full** Transgenic males had lower serum IGF1 levels than wild-type males. [22367546](https://pubmed.ncbi.nlm.nih.gov/22367546/)

**R · S3 · full** Aged SIRT6-transgenic mice preserved hepatic glucose output and glucose homeostasis by improving the utilization of lactate and glycerol. [34050173](https://pubmed.ncbi.nlm.nih.gov/34050173/)

**R · S4 · full** The 2021 study reported that SIRT6 overexpression extended median lifespan in both male and female C57BL/6 mice, whereas the 2012 study demonstrated a lifespan extension specifically in transgenic males while noting that the effect was not observed in females; additionally, the 2012 investigators found that transgenic males had lower serum IGF1 levels compared with wild-type males, and the 2021 investigators linked the maintenance of hepatic glucose output in aged transgenic mice to improved utilization of lactate and glycerol. [PMC8163764](https://pmc.ncbi.nlm.nih.gov/articles/PMC8163764/) · [22367546](https://pubmed.ncbi.nlm.nih.gov/22367546/)

</details>

<details>
<summary><b>Q10 · A 3/4 → R 3/4</b> · How did two single-motor studies place ATP binding and cleavage within a rotary step of F1-ATPase? In …</summary>

How did two single-motor studies place ATP binding and cleavage within a rotary step of F1-ATPase? In the 2001 high-speed imaging experiments, what approximate angular displacements made up a 120° step, and which movement did the authors attribute to ATP binding? In the 2003 experiments on F1 from thermophilic Bacillus PS3, how did slowing hydrolysis with a catalytic-site mutation or with ATPγS affect the pause between movements? When in the cycle did the authors place ATP cleavage, and on what timescale?

| Reference target | A | R | B |
| --- | --- | --- | --- |
| The 2001 high-speed imaging study resolved each 120° step into movements of roughly 90° and 30°, in that order. | Yes | Yes | Yes |
| The 2001 investigators attributed the first, roughly 90° movement of F1-ATPase to ATP binding. | Yes | Yes | Yes |
| In the 2003 Bacillus PS3 experiments, the interim dwell lengthened both in the catalytic-site mutant hydrolyzing ATP and in wild-type F1 hydrolyzing ATPγS. | No | No | No |
| The 2003 study placed ATP cleavage in an approximately 1 ms event during the pause between the rotational substeps. | Yes | Yes | Yes |

**R · S1 · full** Here we show by high-speed imaging that the 120 degrees step consists of roughly 90 degrees and 30 degrees substeps, each taking only a fraction of a millisecond. [11309608](https://pubmed.ncbi.nlm.nih.gov/11309608/)

**R · S2 · full** The authors attributed the 90° substep to ATP binding, while the 30° substep was probably driven by the release of a hydrolysis product. [11309608](https://pubmed.ncbi.nlm.nih.gov/11309608/)

**R · S3 · full** Interim dwells were extended in both the catalytic-site mutant F1 and wild-type F1 hydrolyzing ATP gamma S, confirming that ATP cleavage occurs during the interim dwell. [14657340](https://pubmed.ncbi.nlm.nih.gov/14657340/)

**R · S4 · full** ATP cleavage on F1 occurs within 1 ms during the interim dwell, which is designated as the catalytic dwell. [14657340](https://pubmed.ncbi.nlm.nih.gov/14657340/)

**R · S5 · partial** The 2001 study defined the 120° step as a rapid 90° substep driven by ATP binding followed by a 30° substep, whereas the 2003 study on thermophilic Bacillus PS3 identified an extended interim dwell where ATP cleavage occurs on a millisecond timescale, with the 2001 report not explicitly characterizing this catalytic dwell or the specific timing of the cleavage event relative to the substeps. [11309608](https://pubmed.ncbi.nlm.nih.gov/11309608/) · [14657340](https://pubmed.ncbi.nlm.nih.gov/14657340/)

</details>

<details>
<summary><b>Q11 · A 4/4 → R 4/4</b> · How did tumor findings compare between the 2007 mouse fibroblast reprogramming study that selected ind…</summary>

How did tumor findings compare between the 2007 mouse fibroblast reprogramming study that selected induced pluripotent stem cells for Nanog expression and the 2008 study that omitted the Myc retrovirus? For the Nanog-selected cells, how many clones produced adult chimeras and how many contributed to the next generation through the germ line? What fraction of the offspring developed tumors attributed to c-Myc reactivation? In the modified protocol, what happened to the yield of non-iPS background cells, and did any mice derived from the resulting iPS cells develop tumors during the study period?

| Reference target | A | R | B |
| --- | --- | --- | --- |
| In the 2007 study, seven Nanog-selected iPS cell clones produced adult chimeras and one clone showed germline transmission to the next generation. | Yes | Yes | Yes |
| The 2007 investigators attributed tumors in approximately 20% of the offspring to reactivation of the c-Myc transgene. | Yes | Yes | Yes |
| In the 2008 study, reprogramming without the Myc retrovirus yielded significantly fewer non-iPS background cells. | Yes | Yes | Yes |
| The 2008 investigators observed no tumors during the study period in mice derived from iPS cells generated without the Myc retrovirus. | Yes | Yes | Yes |

**R · S1 · full** Adult chimaeras were obtained from seven Nanog iPS cell clones, with one clone being transmitted through the germ line to the next generation. [17554338](https://pubmed.ncbi.nlm.nih.gov/17554338/)

**R · S2 · partial** One Nanog-selected iPS cell clone contributed to the next generation through the germ line. [17554338](https://pubmed.ncbi.nlm.nih.gov/17554338/)

**R · S3 · full** Approximately 20% of offspring developed tumours attributable to reactivation of the c-myc transgene. [17554338](https://pubmed.ncbi.nlm.nih.gov/17554338/)

**R · S4 · full** The modified protocol yielded significantly fewer non-iPS background cells. [18059259](https://pubmed.ncbi.nlm.nih.gov/18059259/)

**R · S5 · full** Mice derived from Myc(-) iPS cells did not develop tumors during the study period. [18059259](https://pubmed.ncbi.nlm.nih.gov/18059259/)

**R · S6 · full** The modified protocol that excludes the Myc retrovirus yielded significantly fewer non-iPS background cells and consistently produced high-quality iPS cells. [18059259](https://pubmed.ncbi.nlm.nih.gov/18059259/)

</details>

<details>
<summary><b>Q12 · A 0/4 → R 1/4</b> · Does suppressing PTBP1 convert resident mouse astrocytes into neurons in vivo? Compare the fate of mid…</summary>

Does suppressing PTBP1 convert resident mouse astrocytes into neurons in vivo? Compare the fate of midbrain astrocytes reported in the 2020 chemically induced Parkinson’s model with the fate of genetically traced resident astrocytes after PTBP1 knockdown in the 2021 study. In the 2022 study using Aldh1l1-CreERT2 lineage tracing after a 6-hydroxydopamine lesion, did reactive astrocytes give rise to dopaminergic neurons in the substantia nigra or striatum? What did the investigators observe about the viral vector that could complicate interpretation of a reporter signal?

| Reference target | A | R | B |
| --- | --- | --- | --- |
| The 2020 study reported that depleting PTB (PTBP1) converted midbrain astrocytes into dopaminergic neurons in a chemically induced mouse model of Parkinson’s disease. | No | Yes | Yes |
| The 2021 lineage-tracing study found no conversion of genetically traced resident mouse astrocytes into neurons despite efficient PTBP1 knockdown in vivo. | No | Split | Split |
| In the 2022 6-OHDA mouse model, lineage tracing found no dopaminergic neurons derived from reactive astrocytes in either the substantia nigra or the striatum after PTBP1 knockdown. | No | No | No |
| In the 2022 lineage-tracing experiment, the researchers observed leakage of the AAV vector into nearby neurons. | Split | No | No |

**R · S1 · full** Depleting the RNA-binding protein PTBP1 converts isolated mouse astrocytes into functional neurons in vivo, with midbrain astrocytes converting to dopaminergic neurons that innervate and repopulate endogenous neural circuits in a chemically induced Parkinson&#x27;s disease model. [32581380](https://pubmed.ncbi.nlm.nih.gov/32581380/)

**R · S2 · full** Despite efficient knockdown of PTBP1 in vivo, genetically traced resident astrocytes were not converted into neurons. [34582787](https://pubmed.ncbi.nlm.nih.gov/34582787/)

**R · S3 · full** No astrocyte-originated dopaminergic neurons were generated after effective and persistent knockdown of astroglial PTBP1 in the substantia nigra or striatum. [35535997](https://pubmed.ncbi.nlm.nih.gov/35535997/)

**R · S4 · partial** The investigators observed that the adeno-associated virus (AAV) used to deliver the reporter and PTBP1 repression tools could leak into endogenous dopaminergic neurons, complicating the interpretation of reporter-positive signals. [35535997](https://pubmed.ncbi.nlm.nih.gov/35535997/)

**R · S5 · partial** The 2020 study reported that depleting PTBP1 in a chemically induced Parkinson&#x27;s model converted midbrain astrocytes into functional dopaminergic neurons, whereas the 2021 study using genetically traced resident astrocytes found that despite efficient PTBP1 knockdown, no conversion into neurons occurred. [32581380](https://pubmed.ncbi.nlm.nih.gov/32581380/) · [34582787](https://pubmed.ncbi.nlm.nih.gov/34582787/)

</details>

### W16 · All 12 questions

Expand any question for target votes and the recorded C answer. Yes requires two votes. Split means one vote and earns no credit. Each support label comes from an independent sentence-level screen.

<details>
<summary><b>Q1 · A 2/4 → C 2/4</b> · In type 2 diabetes, did LEADER and EXSCEL agree on whether a GLP-1 receptor agonist was superior to pl…</summary>

In type 2 diabetes, did LEADER and EXSCEL agree on whether a GLP-1 receptor agonist was superior to placebo for preventing cardiovascular death, nonfatal myocardial infarction or nonfatal stroke as a composite? Identify the drug in each trial and give the hazard ratio, 95% confidence interval and P value for superiority. Did either drug significantly change the rate of hospitalization for heart failure?

| Reference target | A | C | D |
| --- | --- | --- | --- |
| In LEADER, liraglutide was superior to placebo for the primary cardiovascular composite in high-risk patients with type 2 diabetes (HR 0.87, 95% CI 0.78 to 0.97, P=0.01 for superiority). | No | No | No |
| In EXSCEL, once-weekly exenatide met the noninferiority criterion but did not establish superiority over placebo for the primary cardiovascular composite (HR 0.91, 95% CI 0.83 to 1.00, P=0.06 for superiority). | Yes | Yes | Yes |
| In LEADER, the rate of hospitalization for heart failure was numerically lower with liraglutide than with placebo, with no statistically significant difference. | Yes | Yes | Yes |
| In EXSCEL, hospitalization for heart failure did not differ significantly between once-weekly exenatide and placebo. | No | No | No |

**C · S1 · full** In the LEADER trial, the primary composite outcome of death from cardiovascular causes, nonfatal myocardial infarction, or nonfatal stroke occurred in significantly fewer patients in the liraglutide group (608 of 4668 patients [13.0%]) than in the placebo group (694 of 4672 [14.9%]) with a hazard ratio of 0.87 (95% CI, 0.78 to 0.97; P&lt;0.001 for noninferiority; P=0.01 for superiority). [27295427](https://pubmed.ncbi.nlm.nih.gov/27295427/)

**C · S2 · full** In this trial, liraglutide significantly reduced the composite of cardiovascular death, nonfatal myocardial infarction, or nonfatal stroke with a hazard ratio of 0.87 (95% CI, 0.78 to 0.97; P=0.01 for superiority). [27295427](https://pubmed.ncbi.nlm.nih.gov/27295427/)

**C · S3 · full** In this double-blind trial, the primary composite outcome of death from cardiovascular causes, nonfatal myocardial infarction, or nonfatal stroke occurred in significantly fewer patients in the liraglutide group (608 of 4668 patients [13.0%]) than in the placebo group (694 of 4672 [14.9%]) (hazard ratio, 0.87; 95% confidence interval [CI], 0.78 to 0.97; P&lt;0.001 for noninferiority; P=0.01 for superiority). [27295427](https://pubmed.ncbi.nlm.nih.gov/27295427/)

**C · S4 · full** The EXSCEL trial demonstrated that once-weekly exenatide was noninferior to placebo regarding safety (P&lt;0.001) but did not demonstrate superiority regarding efficacy (P=0.06) for the primary composite cardiovascular outcome. [28910237](https://pubmed.ncbi.nlm.nih.gov/28910237/)

**C · S5 · full** A primary composite outcome event occurred in 839 of 7356 patients (11.4%; 3.7 events per 100 person-years) in the exenatide group and in 905 of 7396 patients (12.2%; 4.0 events per 100 person-years) in the placebo group (hazard ratio, 0.91; 95% confidence interval [CI], 0.83 to 1.00), with the intention-to-treat analysis indicating that exenatide, administered once weekly, was noninferior to placebo with respect to safety (P&lt;0.001 for noninferiority) but was not superior to placebo with respect to efficacy (P=0.06 for superiority). [28910237](https://pubmed.ncbi.nlm.nih.gov/28910237/)

**C · S6 · full** The rates of nonfatal myocardial infarction, nonfatal stroke, and hospitalization for heart failure were nonsignificantly lower in the liraglutide group than in the placebo group. [27295427](https://pubmed.ncbi.nlm.nih.gov/27295427/)

**C · S7 · full** In the EXSCEL trial, the rate of hospitalization for heart failure was not significantly different between the exenatide and placebo groups overall. [PMC12374271](https://pmc.ncbi.nlm.nih.gov/articles/PMC12374271/)

**C · S8 · full** In the EXSCEL trial, the effect of exenatide on hospitalization for heart failure varied by left ventricular ejection fraction, with a hazard ratio of 1.52 (95% CI 0.95-2.43) in participants with LVEF &lt;40% and a hazard ratio of 0.74 (95% CI 0.55-1.01) in those with LVEF ≥40%. [39381950](https://pubmed.ncbi.nlm.nih.gov/39381950/)

**C · S9 · full** In the EXSCEL trial, the rate of hospitalization for heart failure was modified by baseline NYHA class, with a hazard ratio of 0.91 (95% CI 0.65-1.27) for NYHA class I/II and a hazard ratio of 1.84 (95% CI 0.95-3.59) for NYHA class III/IV. [39381950](https://pubmed.ncbi.nlm.nih.gov/39381950/)

**C · S10 · full** In the LEADER trial, liraglutide demonstrated a statistically significant superiority over placebo for the primary composite cardiovascular outcome with a hazard ratio of 0.87 (95% CI, 0.78 to 0.97; P=0.01), whereas in the EXSCEL trial, exenatide showed no statistically significant superiority for the same composite endpoint with a hazard ratio of 0.91 (95% CI, 0.83 to 1.00; P=0.06). [27295427](https://pubmed.ncbi.nlm.nih.gov/27295427/) · [28910237](https://pubmed.ncbi.nlm.nih.gov/28910237/)

</details>

<details>
<summary><b>Q2 · A 3/4 → C 3/4</b> · For initial rhythm control in paroxysmal atrial fibrillation, did EARLY-AF and STOP AF First favor the…</summary>

For initial rhythm control in paroxysmal atrial fibrillation, did EARLY-AF and STOP AF First favor the same treatment at one year? Compare cryoballoon ablation with antiarrhythmic drugs using the percentage in each arm with documented atrial tachyarrhythmia recurrence in EARLY-AF and the estimated percentage with treatment success in STOP AF First. For safety, give the serious adverse event percentages in both EARLY-AF arms and the estimated incidence of the primary safety endpoint in the STOP AF First ablation arm.

| Reference target | A | C | D |
| --- | --- | --- | --- |
| In EARLY-AF, documented atrial tachyarrhythmia recurred by one year in 42.9% with cryoballoon ablation versus 67.8% with antiarrhythmic drugs. | Yes | Yes | Yes |
| In STOP AF First, Kaplan-Meier estimates of treatment success at 12 months were 74.6% with cryoballoon ablation versus 45.0% with antiarrhythmic drugs. | Yes | Yes | Yes |
| In EARLY-AF, serious adverse events occurred in 3.2% of patients receiving cryoballoon ablation and 4.0% of patients receiving antiarrhythmic drugs. | Yes | Yes | Yes |
| In STOP AF First, the estimated 12-month incidence of the primary safety endpoint was 1.9% in the cryoballoon ablation arm, the only arm assessed for that endpoint. | No | No | No |

**C · S1 · full** At 1 year, a recurrence of atrial tachyarrhythmia occurred in 66 of 154 patients (42.9%) assigned to undergo ablation and in 101 of 149 patients (67.8%) assigned to receive antiarrhythmic drugs (hazard ratio, 0.48; 95% confidence interval [CI], 0.35 to 0.66; P&lt;0.001) in the EARLY-AF study. [33197159](https://pubmed.ncbi.nlm.nih.gov/33197159/)

**C · S2 · full** At 1 year, 67.8% of patients assigned to antiarrhythmic drugs had recurrence of atrial tachyarrhythmia. [33197159](https://pubmed.ncbi.nlm.nih.gov/33197159/)

**C · S3 · full** Serious adverse events occurred in 5 patients (3.2%) who underwent ablation and in 6 patients (4.0%) who received antiarrhythmic drugs in the EARLY-AF study. [33197159](https://pubmed.ncbi.nlm.nih.gov/33197159/)

**C · S4 · partial** Serious adverse events occurred in 4.0% of patients who received antiarrhythmic drugs. [33197159](https://pubmed.ncbi.nlm.nih.gov/33197159/)

**C · S5 · full** In the STOP AF First trial, among 203 randomized patients with paroxysmal atrial fibrillation who had not previously received rhythm-control therapy, the Kaplan-Meier estimate of treatment success at 12 months was 74.6% (95% CI, 65.0 to 82.0) in the cryoballoon ablation group compared to 45.0% (95% CI, 34.6 to 54.7) in the antiarrhythmic drug therapy group (P&lt;0.001). [33197158](https://pubmed.ncbi.nlm.nih.gov/33197158/)

**C · S6 · full** In the trial, 45.0% of patients in the drug-therapy group had treatment success at 12 months. [33197158](https://pubmed.ncbi.nlm.nih.gov/33197158/)

**C · S7 · full** In the STOP AF First trial, the primary safety end point of serious procedure-related or cryoballoon system-related adverse events occurred in 1.9% (95% CI, 0.5 to 7.5) of patients in the ablation group within 12 months. [33197158](https://pubmed.ncbi.nlm.nih.gov/33197158/)

**C · S8 · full** In the EARLY-AF study, cryoballoon ablation resulted in a lower rate of atrial tachyarrhythmia recurrence compared with antiarrhythmic drugs at one year, while the STOP AF First trial similarly demonstrated superior treatment success for cryoballoon ablation over drug therapy at 12 months, with both studies supporting ablation as the more effective initial rhythm control strategy for paroxysmal atrial fibrillation. [33197159](https://pubmed.ncbi.nlm.nih.gov/33197159/) · [33197158](https://pubmed.ncbi.nlm.nih.gov/33197158/)

</details>

<details>
<summary><b>Q3 · A 2/4 → C 2/4</b> · How consistent were the effects of dapagliflozin versus placebo across the ejection fraction ranges st…</summary>

How consistent were the effects of dapagliflozin versus placebo across the ejection fraction ranges studied in DAPA-HF and DELIVER? For each trial, specify the ejection fraction criterion and give the hazard ratios with 95% confidence intervals for the primary composite of worsening heart failure or cardiovascular death and for the worsening heart failure component separately.

| Reference target | A | C | D |
| --- | --- | --- | --- |
| In DAPA-HF, among patients with an ejection fraction of 40% or less, dapagliflozin reduced the hazard of worsening heart failure or cardiovascular death versus placebo (HR 0.74, 95% CI 0.65 to 0.85). | No | No | No |
| In DELIVER, among patients with an ejection fraction above 40%, dapagliflozin reduced the hazard of worsening heart failure or cardiovascular death versus placebo (HR 0.82, 95% CI 0.73 to 0.92). | No | No | No |
| In DAPA-HF, the hazard of a first worsening heart failure event was lower with dapagliflozin than with placebo (HR 0.70, 95% CI 0.59 to 0.83). | Yes | Yes | Yes |
| In DELIVER, the hazard of worsening heart failure was lower with dapagliflozin than with placebo (HR 0.79, 95% CI 0.69 to 0.91). | Yes | Yes | Yes |

**C · S1 · full** In the pooled analysis of DAPA-HF and DELIVER, there was no evidence that the effect of dapagliflozin differed by ejection fraction. [36030328](https://pubmed.ncbi.nlm.nih.gov/36030328/)

**C · S2 · full** Over a median of 18.2 months, the primary outcome of worsening heart failure or cardiovascular death occurred in 16.3% of patients in the dapagliflozin group compared to 21.2% in the placebo group (hazard ratio, 0.74; 95% CI, 0.65 to 0.85; P&lt;0.001) in the DAPA-HF trial. [31535829](https://pubmed.ncbi.nlm.nih.gov/31535829/)

**C · S3 · full** A first worsening heart failure event occurred in 10.0% of patients in the dapagliflozin group versus 13.7% in the placebo group (hazard ratio, 0.70; 95% CI, 0.59 to 0.83) in the DAPA-HF trial. [31535829](https://pubmed.ncbi.nlm.nih.gov/31535829/)

**C · S4 · full** Over a median of 2.3 years, the primary outcome of worsening heart failure or cardiovascular death occurred in 16.4% of patients in the dapagliflozin group compared to 19.5% in the placebo group (hazard ratio, 0.82; 95% CI, 0.73 to 0.92; P&lt;0.001) in the DELIVER study. [36027570](https://pubmed.ncbi.nlm.nih.gov/36027570/)

**C · S5 · full** Worsening heart failure occurred in 11.8% of patients in the dapagliflozin group versus 14.5% in the placebo group (hazard ratio, 0.79; 95% CI, 0.69 to 0.91), while cardiovascular death occurred in 7.4% versus 8.3% respectively (hazard ratio, 0.88; 95% CI, 0.74 to 1.05) in the DELIVER study. [36027570](https://pubmed.ncbi.nlm.nih.gov/36027570/)

</details>

<details>
<summary><b>Q4 · A 4/4 → C 4/4</b> · Did SWITCH 1 and SWITCH 2 agree on the effect of insulin degludec versus insulin glargine U100 on hypo…</summary>

Did SWITCH 1 and SWITCH 2 agree on the effect of insulin degludec versus insulin glargine U100 on hypoglycemia in adults with at least one risk factor for hypoglycemia? Match each trial to the type of diabetes studied. For the maintenance periods, give the percentage of patients with severe hypoglycemia on each insulin and the P value for that comparison, then report the rate ratio and 95% confidence interval for overall symptomatic hypoglycemia in each trial.

| Reference target | A | C | D |
| --- | --- | --- | --- |
| In SWITCH 1 in type 1 diabetes, fewer patients experienced severe hypoglycemia during maintenance with degludec than with glargine U100 (10.3% versus 17.1%, P=0.002). | Yes | Yes | Yes |
| In SWITCH 2 in type 2 diabetes, severe hypoglycemia during maintenance occurred in 1.6% with degludec and 2.4% with glargine U100, a nonsignificant difference (P=0.35). | Yes | Yes | Yes |
| In SWITCH 1, degludec reduced the rate of overall symptomatic hypoglycemia during maintenance versus glargine U100 (rate ratio 0.89, 95% CI 0.85 to 0.94). | Yes | Yes | Yes |
| In SWITCH 2, degludec reduced the rate of overall symptomatic hypoglycemia during maintenance versus glargine U100 (rate ratio 0.70, 95% CI 0.61 to 0.80). | Yes | Yes | Yes |

**C · S1 · full** In the SWITCH 1 trial involving adults with type 1 diabetes and at least one hypoglycemia risk factor, 10.3% of patients in the insulin degludec group experienced severe hypoglycemia during the maintenance period compared with 17.1% in the insulin glargine U100 group (McNemar P = .002). [28672316](https://pubmed.ncbi.nlm.nih.gov/28672316/)

**C · S2 · full** A lower proportion of patients in the insulin degludec than in the insulin glargine U100 group experienced severe hypoglycemia during the maintenance period (10.3%, 95% CI, 7.3%-13.3% vs 17.1%, 95% CI, 13.4%-20.8%, respectively; McNemar P = .002; risk difference, -6.8%; 95% CI, -10.8% to -2.7%). [28672316](https://pubmed.ncbi.nlm.nih.gov/28672316/)

**C · S3 · full** During the maintenance period in the SWITCH 1 trial, the rate ratio for overall symptomatic hypoglycemia was 0.89 (95% CI, 0.85-0.94) for insulin degludec versus insulin glargine U100. [28672316](https://pubmed.ncbi.nlm.nih.gov/28672316/)

**C · S4 · full** The trial enrolled adults with type 2 diabetes and at least one hypoglycemia risk factor in a randomized crossover trial. [28672317](https://pubmed.ncbi.nlm.nih.gov/28672317/)

**C · S5 · full** In the SWITCH 2 trial involving adults with type 2 diabetes and at least one hypoglycemia risk factor, the proportion of patients with severe hypoglycemia during the maintenance period was 1.6% for insulin degludec versus 2.4% for insulin glargine U100 (P = .35). [28672317](https://pubmed.ncbi.nlm.nih.gov/28672317/)

**C · S6 · full** The proportions of patients experiencing severe hypoglycemia during the maintenance period were 1.6% (95% CI, 0.6%-2.7%) for insulin degludec vs 2.4% (95% CI, 1.1%-3.7%) for insulin glargine U100 (McNemar P = .35; risk difference, -0.8% [95% CI, -2.2% to 0.5%]). [28672317](https://pubmed.ncbi.nlm.nih.gov/28672317/)

**C · S7 · full** In the SWITCH 2 trial, the rate ratio for overall symptomatic hypoglycemia during the maintenance period was 0.70 (95% CI, 0.61-0.80) for insulin degludec versus insulin glargine U100. [28672317](https://pubmed.ncbi.nlm.nih.gov/28672317/)

</details>

<details>
<summary><b>Q5 · A 2/4 → C 2/4</b> · In children with vesicoureteral reflux, how consistent were the effects of antibiotic prophylaxis on u…</summary>

In children with vesicoureteral reflux, how consistent were the effects of antibiotic prophylaxis on urinary tract infection and kidney scarring over two years? Compare the 2014 placebo-controlled trial after a first or second infection with the 2023 trial comparing prophylaxis with no treatment in infants with grade III to V reflux and no prior infection. Give the overall hazard ratio and 95% confidence interval for recurrent or first infection, respectively, and describe the scarring result in each trial. Include the scarring percentages by arm for 2014.

| Reference target | A | C | D |
| --- | --- | --- | --- |
| In the 2014 trial after a urinary tract infection, trimethoprim-sulfamethoxazole prophylaxis reduced the hazard of recurrence versus placebo (HR 0.50, 95% CI 0.34 to 0.74). | No | No | No |
| In the 2023 trial in infants with grade III to V reflux, continuous antibiotic prophylaxis reduced the hazard of a first urinary tract infection versus no treatment (HR 0.55, 95% CI 0.35 to 0.86). | No | No | No |
| In the 2014 trial, renal scarring occurred in 11.9% of children on prophylaxis and 10.2% on placebo, with no significant difference. | Yes | Yes | Yes |
| In the 2023 infant trial, the incidence of new kidney scars did not differ substantially between the antibiotic prophylaxis and untreated groups. | Yes | Yes | Yes |

**C · S1 · full** In this 2-year, multisite, randomized, placebo-controlled trial involving 607 children with vesicoureteral reflux that was diagnosed after a first or second febrile or symptomatic urinary tract infection, prophylaxis reduced the risk of recurrent urinary tract infection by 50% (hazard ratio, 0.50; 95% CI, 0.34 to 0.74) compared with placebo. [24795142](https://pubmed.ncbi.nlm.nih.gov/24795142/)

**C · S2 · full** The occurrence of renal scarring did not differ significantly between the prophylaxis and placebo groups in the RIVUR trial, with rates of 11.9% and 10.2%, respectively. [24795142](https://pubmed.ncbi.nlm.nih.gov/24795142/)

**C · S3 · full** In infants 1-5 months with high-grade reflux, prophylaxis reduced first UTI risk (HR 0.55; 95% CI, 0.35 to 0.86). [37702442](https://pubmed.ncbi.nlm.nih.gov/37702442/)

**C · S4 · full** In the PREDICT trial (NCT02021006), the incidence of new kidney scars at 24 months did not differ substantially between the prophylaxis and untreated groups. [37702442](https://pubmed.ncbi.nlm.nih.gov/37702442/)

**C · S5 · full** In the trial, 31 of 146 infants on prophylaxis had a first UTI compared to 52 of 146 in the untreated group. [37702442](https://pubmed.ncbi.nlm.nih.gov/37702442/)

**C · S6 · full** Infants 1 to 5 months with grade III to V vesicoureteral reflux and no prior UTIs were enrolled. [37702442](https://pubmed.ncbi.nlm.nih.gov/37702442/)

**C · S7 · full** There were no differences in scar severity at final dimercaptosuccinic acid scan (p=0.88) or change from baseline (p=0.53) between antibiotic prophylaxis and placebo. [31026216](https://pubmed.ncbi.nlm.nih.gov/31026216/)

**C · S8 · full** Among infants in the PREDICT trial, the incidence of new kidney scars and the estimated glomerular filtration rate at 24 months did not differ substantially between the prophylaxis and untreated groups. [37702442](https://pubmed.ncbi.nlm.nih.gov/37702442/)

</details>

<details>
<summary><b>Q6 · A 0/4 → C 4/4</b> · For acute Clostridium difficile infection, did two randomized trials agree on whether ten days of oral…</summary>

For acute Clostridium difficile infection, did two randomized trials agree on whether ten days of oral fidaxomicin was noninferior to oral vancomycin for clinical cure? Compare the 2011 phase 3 report in adults with the 2012 report from Europe, Canada and the United States. Give the cure percentage for each drug and the noninferiority finding in both the modified intention-to-treat and per-protocol analyses of each trial.

| Reference target | A | C | D |
| --- | --- | --- | --- |
| In the 2011 modified intention-to-treat analysis, clinical cure occurred in 88.2% with fidaxomicin and 85.8% with vancomycin, meeting the criterion for noninferiority. | No | Yes | No |
| In the 2012 modified intention-to-treat analysis, clinical cure occurred in 87.7% with fidaxomicin and 86.8% with vancomycin, meeting the criterion for noninferiority. | No | Yes | No |
| In the 2011 per-protocol analysis, fidaxomicin was noninferior to vancomycin for clinical cure, with rates of 92.1% and 89.8%, respectively. | No | Yes | No |
| In the 2012 per-protocol analysis, fidaxomicin was noninferior to vancomycin for clinical cure, with rates of 91.7% and 90.6%, respectively. | No | Yes | No |

**C · S1 · full** In the trial (a phase 3 trial in adults with acute C. difficile infection), fidaxomicin clinical cure was noninferior to vancomycin in the modified intention-to-treat analysis (88.2% vs 85.8%). [21288078](https://pubmed.ncbi.nlm.nih.gov/21288078/)

**C · S2 · full** In the trial (a phase 3 trial in adults with acute C. difficile infection), fidaxomicin clinical cure was noninferior to vancomycin in the per-protocol analysis (92.1% vs 89.8%). [21288078](https://pubmed.ncbi.nlm.nih.gov/21288078/)

**C · S3 · full** In the modified intention-to-treat population (a multicentre, double-blind, randomised, non-inferiority trial in Europe, Canada, and the USA), 87.7% (221 of 252) of patients treated with fidaxomicin achieved clinical cure compared to 86.8% (223 of 257) of patients treated with vancomycin, demonstrating non-inferiority with a one-sided 97.5% confidence interval of -4.9%. [22321770](https://pubmed.ncbi.nlm.nih.gov/22321770/)

**C · S4 · full** In the per-protocol population, 91.7% (198 of 216) of patients treated with fidaxomicin achieved clinical cure compared to 90.6% (213 of 235) of patients treated with vancomycin, meeting the non-inferiority criterion with a one-sided 97.5% confidence interval of -4.3%. [22321770](https://pubmed.ncbi.nlm.nih.gov/22321770/)

**C · S5 · full** The 2011 phase 3 trial in adults and the 2012 multinational trial both concluded that ten days of oral fidaxomicin was noninferior to oral vancomycin for clinical cure in both modified intention-to-treat and per-protocol analyses, with cure rates of approximately 88% versus 86% in the former and 92% versus 90% in the latter. [21288078](https://pubmed.ncbi.nlm.nih.gov/21288078/) · [22321770](https://pubmed.ncbi.nlm.nih.gov/22321770/)

</details>

<details>
<summary><b>Q7 · A 4/4 → C 4/4</b> · How consistent was the evidence that a single dose of nirsevimab prevented hospitalization for RSV-ass…</summary>

How consistent was the evidence that a single dose of nirsevimab prevented hospitalization for RSV-associated lower respiratory tract infection in infants? Compare the 150-day results versus placebo in the 2020 preterm and 2022 late-preterm and term infant trials with the overall result versus standard care in the 2023 pragmatic European trial. Report the efficacy estimate and 95% confidence interval in each trial and indicate whether each interval excludes no effect. Also give the efficacy and 95% confidence interval against very severe disease in the pragmatic trial.

| Reference target | A | C | D |
| --- | --- | --- | --- |
| In the 2020 preterm infant trial, nirsevimab reduced hospitalization for RSV-associated lower respiratory tract infection through 150 days by 78.4% versus placebo (95% CI 51.9% to 90.3%), excluding no effect. | Yes | Yes | Yes |
| In the 2022 late-preterm and term infant trial, estimated nirsevimab efficacy against hospitalization for RSV-associated lower respiratory tract infection through 150 days was 62.1% versus placebo (95% CI -8.6% to 86.8%), compatible with no effect. | Yes | Yes | Yes |
| In the 2023 pragmatic trial, overall nirsevimab efficacy against hospitalization for RSV-associated lower respiratory tract infection was 83.2% versus standard care (95% CI 67.8% to 92.0%), excluding no effect. | Yes | Yes | Yes |
| In the 2023 pragmatic trial, nirsevimab efficacy against very severe RSV-associated lower respiratory tract infection was 75.7% versus standard care (95% CI 32.8% to 92.9%). | Yes | Yes | Yes |

**C · S1 · full** Hospitalization for RSV-associated lower respiratory tract infection occurred in 0.8% (8 infants) of the nirsevimab group compared to 4.1% (20 infants) of the placebo group, a 78.4% reduction (95% CI, 51.9 to 90.3; P&lt;0.001) observed through 150 days after administration in the Single-Dose Nirsevimab for Prevention of RSV in Preterm Infants study. [32726528](https://pubmed.ncbi.nlm.nih.gov/32726528/)

**C · S2 · full** In the MELODY trial, hospitalization for RSV-associated lower respiratory tract infection occurred in 6 infants (0.6%) in the nirsevimab group and in 8 infants (1.6%) in the placebo group, with an efficacy of 62.1% (95% CI, -8.6 to 86.8; P = 0.07). [35235726](https://pubmed.ncbi.nlm.nih.gov/35235726/)

**C · S3 · full** In this trial, nirsevimab reduced hospitalization for RSV-associated lower respiratory tract infection by 83.2% (95% CI, 67.8 to 92.0) versus standard care. [38157500](https://pubmed.ncbi.nlm.nih.gov/38157500/)

**C · S4 · full** In the HARMONIE trial (NCT05437510), very severe RSV-associated lower respiratory tract infection occurred in 5 infants (0.1%) in the nirsevimab group and in 19 (0.5%) in the standard-care group, which represented a nirsevimab efficacy of 75.7% (95% CI, 32.8 to 92.9; P = 0.004). [38157500](https://pubmed.ncbi.nlm.nih.gov/38157500/)

**C · S5 · full** The 2020 trial in preterm infants reported a statistically significant 78.4% reduction in hospitalization for RSV-associated lower respiratory tract infection through 150 days with a confidence interval excluding no effect, whereas the 2022 trial in late-preterm and term infants found a 62.1% reduction through the same time window that was not statistically significant because the confidence interval included no effect. [32726528](https://pubmed.ncbi.nlm.nih.gov/32726528/) · [35235726](https://pubmed.ncbi.nlm.nih.gov/35235726/)

</details>

<details>
<summary><b>Q8 · A 3/4 → C 3/4</b> · How consistent was the effect of monthly erenumab 70 mg versus placebo on the frequency of episodic mi…</summary>

How consistent was the effect of monthly erenumab 70 mg versus placebo on the frequency of episodic migraine across three phase 3 trials? Give the change from baseline in monthly migraine days for each arm over months 4 to 6 in the 2017 report and at month 3 in both the 2018 trial testing only the 70 mg dose and the 2021 trial in Asia, the Middle East and Latin America. In the 2018 trial, how did monthly days of acute migraine-specific medication use change in each arm at month 3?

| Reference target | A | C | D |
| --- | --- | --- | --- |
| In the 2017 trial, monthly migraine days fell from baseline by 3.2 days with erenumab 70 mg and 1.8 days with placebo over months 4 to 6. | Yes | Yes | Yes |
| In the 2018 trial at month 3, monthly migraine days fell from baseline by 2.9 days with erenumab 70 mg and 1.8 days with placebo. | Yes | Yes | Yes |
| In the 2021 trial in Asia, the Middle East and Latin America, monthly migraine days fell from baseline by 4.2 days with erenumab 70 mg and 3.1 days with placebo at month 3. | Yes | Yes | Yes |
| In the 2018 trial at month 3, monthly days of acute migraine-specific medication use fell from baseline by 1.2 days with erenumab 70 mg and 0.6 days with placebo. | No | No | No |

**C · S1 · full** The mean number of migraine days per month at baseline was 8.3 in the overall population; by months 4 through 6, the number of days was reduced by 3.2 in the 70-mg erenumab group and by 3.7 in the 140-mg erenumab group, as compared with 1.8 days in the placebo group (P&lt;0.001 for each dose vs. placebo). [29171821](https://pubmed.ncbi.nlm.nih.gov/29171821/)

**C · S2 · full** In this phase 3 study, the change from baseline in monthly migraine days at month 3 was -2.9 days for erenumab 70 mg versus -1.8 days for placebo. [29471679](https://pubmed.ncbi.nlm.nih.gov/29471679/)

**C · S3 · full** At Month 3, change from baseline in monthly migraine days (primary endpoint) was -3.1, -4.2, and -4.8 days for placebo, erenumab 70 mg, and erenumab 140 mg, respectively, with a statistically significant difference for erenumab versus placebo (P = 0.002 [70 mg], P &lt; 0.001 [140 mg]). [34171973](https://pubmed.ncbi.nlm.nih.gov/34171973/)

**C · S4 · full** In the 2018 trial of adults with episodic migraine, erenumab 70 mg demonstrated a greater reduction in monthly migraine days compared with placebo at month 3, and the 2021 EMPOwER study in Asia, the Middle East, and Latin America confirmed this benefit with a statistically significant reduction in the same endpoint at month 3. [29471679](https://pubmed.ncbi.nlm.nih.gov/29471679/) · [34171973](https://pubmed.ncbi.nlm.nih.gov/34171973/)

</details>

<details>
<summary><b>Q9 · A 4/4 → C 4/4</b> · How did expression of the human telomerase catalytic subunit affect replicative lifespan in two cell c…</summary>

How did expression of the human telomerase catalytic subunit affect replicative lifespan in two cell culture studies? In the 1998 experiments with retinal pigment epithelial cells and foreskin fibroblasts, how did telomere length change in telomerase-expressing clones, and by how many population doublings had they exceeded their normal lifespan at the time of reporting? In the 2000 study of transient hTERT expression in BJ fibroblasts, how did telomere length change after Cre-mediated excision and over how many additional doublings? What percentage change in lifespan did the 2000 study report?

| Reference target | A | C | D |
| --- | --- | --- | --- |
| In the 1998 study of human retinal pigment epithelial cells and foreskin fibroblasts, telomeres lengthened in the telomerase-expressing clones. | Yes | Yes | Yes |
| By the time of the 1998 report, the telomerase-expressing clones had exceeded their normal lifespan by at least 20 population doublings. | Yes | Yes | Yes |
| After Cre-mediated excision of hTERT in the 2000 BJ fibroblast study, telomeres shortened over the next 50 population doublings. | Yes | Yes | Yes |
| The 2000 study reported a 50% increase in human fibroblast lifespan after transient hTERT expression. | Yes | Yes | Yes |

**C · S1 · full** In contrast to telomerase-negative control clones, which exhibited telomere shortening and senescence, telomerase-expressing clones had elongated telomeres, divided vigorously, and showed reduced straining for beta-galactosidase, a biomarker for senescence; notably, the telomerase-expressing clones have a normal karyotype and have already exceeded their normal life-span by at least 20 doublings. [9454332](https://pubmed.ncbi.nlm.nih.gov/9454332/)

**C · S2 · full** Following Cre-mediated excision of the hTERT gene at population doubling 92, all clones lost telomerase activity and exhibited telomere shortening over an additional 50 population doublings. [10891377](https://pubmed.ncbi.nlm.nih.gov/10891377/)

**C · S3 · full** Transient telomerase expression in human fibroblasts increased lifespan by 50%. [10891377](https://pubmed.ncbi.nlm.nih.gov/10891377/)

</details>

<details>
<summary><b>Q10 · A 3/4 → C 3/4</b> · Do the two 2020 mouse studies of osteocalcin deficiency agree on the effects of losing Bglap and Bglap…</summary>

Do the two 2020 mouse studies of osteocalcin deficiency agree on the effects of losing Bglap and Bglap2 on bone mass and mechanical strength? Give the findings for each outcome separately for the study that examined the alignment of apatite crystallites and for the CRISPR/Cas9 double-knockout study that used micro-CT and three-point bending.

| Reference target | A | C | D |
| --- | --- | --- | --- |
| The study of apatite alignment found reduced bone strength in mice lacking osteocalcin after deletion of Bglap and Bglap2. | Yes | Yes | Yes |
| In the CRISPR/Cas9 double-knockout study, three-point bending detected no difference in bone strength between homozygous knockout mice and wild-type littermates. | Yes | Yes | Yes |
| The investigators who studied apatite alignment concluded that osteocalcin did not regulate bone quantity in their knockout mice. | No | No | No |
| In the CRISPR/Cas9 double-knockout study, micro-CT detected no difference in bone mass between homozygous knockout mice and wild-type littermates. | Yes | Yes | Yes |

**C · S1 · full** In the study that examined the alignment of apatite crystallites using Ocn-deficient mice generated by deleting Bglap and Bglap2, the size of biological apatite crystallites was normal but the crystallographic orientation of the BAp c-axis was severely disrupted, resulting in reduced bone strength. [32463816](https://pubmed.ncbi.nlm.nih.gov/32463816/)

**C · S2 · partial** The crystallographic orientation of the biological apatite c-axis was severely disrupted in the Ocn-deficient bone, resulting in reduced bone strength. [32463816](https://pubmed.ncbi.nlm.nih.gov/32463816/)

**C · S3 · partial** In the CRISPR/Cas9 double-knockout study (Bglap/2p.Pro25fs17Ter) using μCT and three-point bending, bone mass and mechanical strength showed no differences compared with wild-type littermates. [32463812](https://pubmed.ncbi.nlm.nih.gov/32463812/)

**C · S4 · partial** μCT and 3-point bending tests found no differences from wild-type littermates regarding bone mass and strength in homozygous knockout mice. [32463812](https://pubmed.ncbi.nlm.nih.gov/32463812/)

**C · S5 · partial** The study examining apatite crystallite alignment in Ocn-deficient mice generated by deleting Bglap and Bglap2 concluded that disrupted crystallographic orientation leads to reduced bone strength, whereas the CRISPR/Cas9 double-knockout study using micro-CT and three-point bending found no differences in bone mass or mechanical strength compared with wild-type littermates. [32463816](https://pubmed.ncbi.nlm.nih.gov/32463816/) · [32463812](https://pubmed.ncbi.nlm.nih.gov/32463812/)

</details>

<details>
<summary><b>Q11 · A 3/4 → C 3/4</b> · How do the zebrafish experiments on Ascl1a and Sox2 fit together in explaining Müller glial proliferat…</summary>

How do the zebrafish experiments on Ascl1a and Sox2 fit together in explaining Müller glial proliferation during retinal regeneration? In the 2008 study, how soon after injury was ascl1a induced in Müller glia, and what effect did ascl1a knockdown have on their proliferation? In the 2017 study of light damage in adult zebrafish, what happened to the number of proliferating Müller glia after Sox2 knockdown, and was Sox2 required for ascl1a expression after damage?

| Reference target | A | C | D |
| --- | --- | --- | --- |
| The 2008 study detected ascl1a induction in Müller glia within four hours of retinal injury. | No | No | No |
| In the 2008 retinal injury study, ascl1a knockdown blocked Müller glial proliferation. | Yes | Yes | Yes |
| In the 2017 light damage study, Sox2 knockdown reduced the number of proliferating Müller glia. | Yes | Yes | Yes |
| The 2017 study found that ascl1a expression after retinal damage required Sox2 expression. | Yes | Yes | Yes |

**C · S1 · full** Following 31 h of light damage, Sox2 expression significantly increased in proliferating Müller glia, and morpholino-mediated knockdown of Sox2 expression resulted in decreased numbers of proliferating Müller glia. [28577895](https://pubmed.ncbi.nlm.nih.gov/28577895/)

**C · S2 · partial** Sox2 expression was also necessary for ascl1a (neurogenic) and lin28a (reprogramming) expression, but not stat3 expression following retinal damage. [28577895](https://pubmed.ncbi.nlm.nih.gov/28577895/)

**C · S3 · full** Knockdown of ascl1a blocks the induction of alpha1T and pax6 as well as Müller glial proliferation, consequently preventing the generation of retinal progenitors and their differentiated progeny. [18234889](https://pubmed.ncbi.nlm.nih.gov/18234889/)

</details>

<details>
<summary><b>Q12 · A 4/4 → C 4/4</b> · How consistent are the 2011 and 2017 findings on alternatively activated macrophages in adaptive therm…</summary>

How consistent are the 2011 and 2017 findings on alternatively activated macrophages in adaptive thermogenesis? How did IL-4 administration affect energy expenditure in the 2011 mouse study, and what role did macrophages play in that response? Compare this with the effect of chronic IL-4 treatment in wild-type mice in 2017. What did the 2011 investigators report about catecholamine secretion by adipose tissue macrophages during cold exposure, and what did the 2017 investigators observe for norepinephrine release by IL-4-stimulated bone marrow-derived macrophages?

| Reference target | A | C | D |
| --- | --- | --- | --- |
| In the 2011 mouse study, IL-4 administration increased energy expenditure in a macrophage-dependent manner. | Yes | Yes | Yes |
| In the 2017 study, chronic IL-4 treatment failed to increase energy expenditure in wild-type mice. | Yes | Yes | Yes |
| The 2011 study reported catecholamine secretion by adipose tissue macrophages activated by cold exposure in mice. | Yes | Yes | Yes |
| In the 2017 study, bone marrow-derived macrophages did not release norepinephrine in response to IL-4 stimulation. | Yes | Yes | Yes |

**C · S1 · full** IL-4 administration increased energy expenditure in mice in a macrophage-dependent manner. [22101429](https://pubmed.ncbi.nlm.nih.gov/22101429/)

**C · S2 · full** Absence of alternatively activated macrophages impaired metabolic adaptations to cold, whereas administration of IL-4 increased thermogenic gene expression, fatty acid mobilization and energy expenditure, all in a macrophage-dependent manner. [22101429](https://pubmed.ncbi.nlm.nih.gov/22101429/)

**C · S3 · full** Chronic IL-4 treatment failed to increase energy expenditure in wild-type mice. [28414329](https://pubmed.ncbi.nlm.nih.gov/28414329/)

**C · S4 · partial** Here we report that the deletion of Th in hematopoietic cells of adult mice neither alters energy expenditure upon cold exposure nor reduces browning in inguinal adipose tissue, and chronic treatment with IL-4 failed to increase energy expenditure in wild-type, Ucp1-/- and interleukin-4 receptor-α double-negative (Il4ra-/-) mice. [28414329](https://pubmed.ncbi.nlm.nih.gov/28414329/)

**C · S5 · full** Exposure to cold temperature rapidly promoted alternative activation of adipose tissue macrophages, which secrete catecholamines to induce thermogenic gene expression in brown adipose tissue and lipolysis in white adipose tissue. [22101429](https://pubmed.ncbi.nlm.nih.gov/22101429/)

**C · S6 · full** IL-4-stimulated bone marrow-derived macrophages did not release norepinephrine. [28414329](https://pubmed.ncbi.nlm.nih.gov/28414329/)

**C · S7 · partial** Bone marrow-derived macrophages did not release norepinephrine in response to stimulation with IL-4. [28414329](https://pubmed.ncbi.nlm.nih.gov/28414329/)

**C · S8 · full** Bone marrow-derived macrophages did not release norepinephrine in response to interleukin-4 stimulation, and conditioned media from interleukin-4-stimulated macrophages failed to induce expression of thermogenic genes such as uncoupling protein 1 (Ucp1) in adipocytes. [28414329](https://pubmed.ncbi.nlm.nih.gov/28414329/)

**C · S9 · full** The 2017 study by Fischer et al. found that IL-4 does not increase adipose thermogenesis and that activated macrophages do not synthesize catecholamines, which contrasts with the previously proposed pivotal role of IL-4-activated macrophages in cold-induced thermogenesis. [28683281](https://pubmed.ncbi.nlm.nih.gov/28683281/)

**C · S10 · full** The 2017 study observed that activated macrophages do not synthesize catecholamines. [28683281](https://pubmed.ncbi.nlm.nih.gov/28683281/)

</details>

## Earlier paired experiments · W9–W11

Each row uses different synthetic questions. Compare A and D **within** a row, not percentages across rows. Both AI readers had to credit a supported target. These are not official scores or clinician judgments.

| Study | Change | Questions | A (baseline) | D | Net targets | Wins / ties / losses |
| --- | --- | ---: | --- | ---: | ---: | ---: |
| [W11](results/2026-12-18-w11.md) | Report-level graphs and correction | 24 | W10 combined · 55/96 | 66/96 | +11 | 10 / 13 / 1 |
| [W10](results/2026-12-17-w10.md) | Paper-by-paper reading and merging | 12 | W8 S55 · 30/48 | 35/48 | +5 | 4 / 8 / 0 |
| [W9](results/2026-12-17-w9.md) | Selection and compression | 12 | W8 S55 · 13/48 | 16/48 | +3 | 4 / 6 / 2 |

## W11 · Historical study

The graph step added ten net targets. A correction pass added one more at higher cost, but also caused the only question-level regression. The next comparison needs equal generation budgets.

| Stage | Credited targets | Fully supported sentences | Generation tokens |
| --- | ---: | ---: | ---: |
| **A** · W10 combined | 55/96 | 68/75 | 1,539,579 |
| **B** · Supplement named reports | 55/96 | 68/75 | 1,544,854 |
| **G** · Extract and verify a graph per paper | 65/96 | 71/77 | 1,956,591 |
| **D** · Correct rejected candidates | 66/96 | 71/75 | 2,145,894 |

D vs A: 13 gains, 2 losses; paired sign test p = 0.0117. Each arm includes the shared prefix. The citation check tests the sentence against its excerpts, not whether the paper fits the question.

```mermaid
flowchart LR
  Q[Question] --> A[Retrieve and read]
  A --> B[Supplement reports]
  B --> G[Map each report]
  Q --> P[Select findings]
  G --> P --> V[Verify against quotes]
  V -->|Accepted| M[Merge by ID]
  V -->|Rejected| D[One correction]
  D --> C[Recheck]
  C -->|Accepted| M
  Q --> M --> F[Answer]
  F --> S[Citation support]
  F --> T[Target coverage]
```

### Q9 · A supported statement can answer the wrong question

The question specified **2024** screening studies. The merge still had the correct [2024 ECLIPSE report](https://pubmed.ncbi.nlm.nih.gov/38477985/) available. Instead it chose [a 2025 report](https://pubmed.ncbi.nlm.nih.gov/40455622/). The citation check accepted the new sentence, but coverage fell from 2/4 to 0/4. The merge saw the question and paper titles, not publication-year fields.

| Blood-test sensitivity | G · 2024 | D · 2025 |
| --- | ---: | ---: |
| Colorectal cancer | 83.1% | 79.2% |
| Advanced precancerous lesions | 13.2% | 12.5% |

## Explore all 24 W11 questions

Expand a question to compare target decisions and read the D answer with linked sources. **Yes** = both AI readers credited the target. **Split** = one reader only, no credit. [Frozen protocol](results/w11-protocol.md) · [Full paired table](results/w11/paired.csv) · [Evidence audit](results/w11/audit.json)

<details>
<summary><b>Q1 · 3 → 3 / 4</b> · How did diabetes eligibility differ between the ACCORD blood pressure trial and SPRINT?</summary>

How did diabetes eligibility differ between the ACCORD blood pressure trial and SPRINT? For intensive versus standard systolic pressure control, give the hazard ratio and 95% confidence interval for each trial’s primary cardiovascular composite in the original 2010 and 2015 reports, respectively.

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| The ACCORD blood pressure trial required participants to have type 2 diabetes. | Yes | Yes | Yes |
| In ACCORD the hazard ratio for the primary composite with intensive versus standard treatment was 0.88 (95% CI 0.73 to 1.06). | No | No | No |
| SPRINT enrolled people without diabetes. | Yes | Yes | Yes |
| In SPRINT the hazard ratio for the primary composite with intensive versus standard treatment was 0.75 (95% CI 0.64 to 0.89). | Yes | Yes | Yes |

**D · recorded answer**

The ACCORD trial enrolled participants with type 2 diabetes, whereas the SPRINT trial excluded patients with a history of diabetes. [Source 1](https://pubmed.ncbi.nlm.nih.gov/28947569/) [Source 2](https://pubmed.ncbi.nlm.nih.gov/37204788/)

In the ACCORD blood pressure trial, the hazard ratio for the primary cardiovascular composite outcome with intensive versus standard systolic blood pressure control was 0.74 (95% CI 0.55-1.00). [Source 1](https://pubmed.ncbi.nlm.nih.gov/24595629/)

In the SPRINT trial, which enrolled persons without diabetes, the hazard ratio for the primary cardiovascular composite outcome with intensive versus standard systolic blood pressure control was 0.75 (95% CI 0.64 to 0.89). [Source 1](https://pubmed.ncbi.nlm.nih.gov/26967236/)

</details>

<details>
<summary><b>Q2 · 3 → 3 / 4</b> · What benefits and tolerability findings did TEMPO 3:4 and REPRISE report for tolvaptan versus placebo in autosoma…</summary>

What benefits and tolerability findings did TEMPO 3:4 and REPRISE report for tolvaptan versus placebo in autosomal dominant polycystic kidney disease? Give both arms’ annual percentage increase in total kidney volume and discontinuation rate in TEMPO 3:4. For REPRISE, give the one-year change in estimated GFR and percentage with ALT above three times the upper limit of normal in each arm.

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| In TEMPO 3:4 total kidney volume grew by 2.8% per year on tolvaptan and 5.5% per year on placebo. | Yes | Yes | Yes |
| The discontinuation rate in TEMPO 3:4 was 23% with tolvaptan and 14% with placebo. | No | No | No |
| In REPRISE estimated GFR fell over one year by 2.34 mL/min/1.73 m² with tolvaptan and 3.61 mL/min/1.73 m² with placebo. | Yes | Yes | Yes |
| In REPRISE alanine aminotransferase exceeded three times the upper limit of normal in 5.6% on tolvaptan and 1.2% on placebo. | Yes | Yes | Yes |

**D · recorded answer**

In the TEMPO 3:4 trial, the annual increase in total kidney volume was 2.8% per year in the tolvaptan arm versus 5.5% per year in the placebo arm. [Source 1](https://pubmed.ncbi.nlm.nih.gov/28379536/)

In the REPRISE trial, the change from baseline in estimated glomerular filtration rate (GFR) over 1 year was -2.34 ml per minute per 1.73 m² (95% CI, -2.81 to -1.87) in the tolvaptan group compared with -3.61 ml per minute per 1.73 m² (95% CI, -4.08 to -3.14) in the placebo group, representing a difference of 1.27 ml per minute per 1.73 m² (95% CI, 0.86 to 1.68; P&lt;0.001). [Source 1](https://pubmed.ncbi.nlm.nih.gov/29105594/)

In the REPRISE trial, elevations in alanine aminotransferase levels to more than 3 times the upper limit of normal occurred in 38 of 681 patients (5.6%) in the tolvaptan group versus 8 of 685 patients (1.2%) in the placebo group. [Source 1](https://pubmed.ncbi.nlm.nih.gov/29105594/)

</details>

<details>
<summary><b>Q3 · 2 → 3 / 4</b> · Before patients with stable angina were randomized to PCI or a placebo procedure, how did ORBITA and ORBITA-2 han…</summary>

Before patients with stable angina were randomized to PCI or a placebo procedure, how did ORBITA and ORBITA-2 handle antianginal medication, and how long was each preparatory phase? Report the PCI-minus-placebo difference in exercise time improvement in seconds with its 95% confidence interval in ORBITA and the mean 12-week angina symptom score in each arm of ORBITA-2.

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| ORBITA optimized medication for six weeks before randomization. | Yes | Yes | Yes |
| ORBITA-2 stopped all antianginal drugs before a two-week symptom assessment preceding randomization. | No | No | No |
| In ORBITA the improvement in exercise time with PCI exceeded that with placebo by an estimated 16.6 seconds (95% CI −8.9 to 42.0 seconds). | Yes | Yes | Yes |
| In ORBITA-2 the mean angina symptom score at 12 weeks was 2.9 with PCI and 5.6 with placebo. | No | Yes | Yes |

**D · recorded answer**

In the ORBITA trial, patients with stable angina received 6 weeks of medication optimisation on maximal anti-anginal medications before randomisation to PCI or a placebo procedure. [Source 1](https://pubmed.ncbi.nlm.nih.gov/29103656/)

In the ORBITA trial, the difference in exercise time increment between the PCI and placebo arms was 16.6 seconds (95% CI -8.9 to 42.0). [Source 1](https://pubmed.ncbi.nlm.nih.gov/29103656/)

At the 12-week follow-up in the ORBITA-2 trial (NCT03742050), which included a 2-week preparatory phase where patients stopped antianginal medications, the mean angina symptom score was 2.9 in the PCI group and 5.6 in the placebo group. [Source 1](https://pubmed.ncbi.nlm.nih.gov/38015442/)

</details>

<details>
<summary><b>Q4 · 3 → 4 / 4</b> · In the delayed-start Parkinson’s disease trials, which daily dose of rasagiline met all three primary criteria in…</summary>

In the delayed-start Parkinson’s disease trials, which daily dose of rasagiline met all three primary criteria in ADAGIO, and which dose fell short on which comparison? In LEAP, what was the early-minus-delayed levodopa difference in UPDRS change at week 80 with its 95% confidence interval, and did rates of dyskinesia or motor fluctuations differ significantly?

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| In ADAGIO early treatment with rasagiline 1 mg per day met all three primary criteria. | No | No | Yes |
| ADAGIO’s 2 mg daily dose failed to show a significant difference between early and delayed starts in UPDRS change from baseline to week 72. | Yes | Yes | Yes |
| In LEAP the early-minus-delayed difference in UPDRS change from baseline to week 80 was +1.0 point (95% CI −1.5 to 3.5). | Yes | Yes | Yes |
| In LEAP neither dyskinesia nor levodopa-related motor fluctuations differed significantly in frequency between the early and delayed groups. | Yes | Yes | Yes |

**D · recorded answer**

Early-start treatment with rasagiline at a dose of 1 mg per day met all end points in the primary analysis, including less worsening in the Unified Parkinson&#x27;s Disease Rating Scale score between baseline and week 72 (2.82+/-0.53 points in the early-start group vs. 4.52+/-0.56 points in the delayed-start group, P=0.02), whereas all three end points were not met with rasagiline at a dose of 2 mg per day, since the change in the score between baseline and week 72 was not significantly different in the two groups (3.47+/-0.50 points in the early-start group and 3.11+/-0.50 points in the delayed-start group, P=0.60). [Source 1](https://pubmed.ncbi.nlm.nih.gov/19776408/)

In the trial, the difference in the mean change from baseline to week 80 in the total UPDRS score between the early-start and delayed-start groups was 1.0 point, with a 95% confidence interval of -1.5 to 3.5. [Source 1](https://pubmed.ncbi.nlm.nih.gov/30673543/)

Rates of dyskinesia and levodopa-related fluctuations in motor response did not differ significantly between the early-start and delayed-start groups. [Source 1](https://pubmed.ncbi.nlm.nih.gov/30673543/)

</details>

<details>
<summary><b>Q5 · 2 → 2 / 4</b> · For adults using insulin injections, how much did continuous glucose monitoring improve HbA1c compared with contr…</summary>

For adults using insulin injections, how much did continuous glucose monitoring improve HbA1c compared with control in the type 1 diabetes DIAMOND trial at 24 weeks and the type 2 diabetes MOBILE trial at eight months? Give adjusted differences in percentage points. Also compare the two arms’ median daily minutes below 70 mg/dL in DIAMOND and mean percentage of time at 70–180 mg/dL in MOBILE.

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| In DIAMOND the adjusted difference in HbA1c change at 24 weeks was −0.6 percentage points for continuous glucose monitoring versus usual care. | Yes | Yes | Yes |
| Median time below 70 mg/dL in DIAMOND was 43 minutes per day with continuous monitoring and 80 minutes per day with usual care. | Yes | Yes | Yes |
| In MOBILE the adjusted difference in HbA1c at eight months was −0.4 percentage points for continuous monitoring versus blood glucose meter monitoring. | No | No | No |
| In MOBILE the mean percentage of time at 70–180 mg/dL was 59% with continuous monitoring and 43% with meter monitoring. | No | No | No |

**D · recorded answer**

In the DIAMOND trial for adults with type 1 diabetes using insulin injections, the adjusted difference in mean change in HbA1c from baseline to 24 weeks was -0.6% (95% CI, -0.8% to -0.3%) favoring continuous glucose monitoring over control. [Source 1](https://pubmed.ncbi.nlm.nih.gov/28118453/)

In adults with type 1 diabetes using insulin injections, median hypoglycemia duration &lt;70 mg/dL was 43 min/d (CGM) vs 80 min/d (control). [Source 1](https://pubmed.ncbi.nlm.nih.gov/28118453/)

After 3 months, there was a greater reduction from baseline in mean HbA1c in the CGM group compared with the BGM group, from 9.1±1.0% (76±11 mmol/mol) to 8.0±1.2% (64±13 mmol/mol) in the CGM group and from 9.0±0.9% (75±10 mmol/mol) to 8.5±1.5% (69±16 mmol/mol) in the BGM group (adjusted difference, -0.6% (95% CI -0.9% to -0.3%); -6.6 mmol/mol (95% CI -10.2 to -2.9), p&lt;0.001). [Source 1](https://pubmed.ncbi.nlm.nih.gov/41192933/)

</details>

<details>
<summary><b>Q6 · 4 → 4 / 4</b> · For early Alzheimer’s disease, compare the change in CDR-SB with lecanemab in Clarity AD at 18 months and donanem…</summary>

For early Alzheimer’s disease, compare the change in CDR-SB with lecanemab in Clarity AD at 18 months and donanemab in TRAILBLAZER-ALZ 2 at 76 weeks. Give each reported treatment-minus-placebo difference in points, using the combined tau population for donanemab. What percentage of participants receiving each antibody had amyloid-related imaging abnormalities with edema or effusion?

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| In Clarity AD the 18-month difference in CDR-SB change was −0.45 points for lecanemab minus placebo. | Yes | Yes | Yes |
| In the combined population of TRAILBLAZER-ALZ 2 the reported difference in CDR-SB change at 76 weeks was −0.70 points for donanemab minus placebo. | Yes | Yes | Yes |
| In Clarity AD, 12.6% of lecanemab recipients experienced amyloid-related imaging abnormalities with edema or effusions. | Yes | Yes | Yes |
| In TRAILBLAZER-ALZ 2, 24.0% of donanemab recipients had amyloid-related imaging abnormalities with edema or effusion. | Yes | Yes | Yes |

**D · recorded answer**

In Clarity AD, lecanemab showed a -0.45 point difference in CDR-SB change versus placebo at 18 months. [Source 1](https://pubmed.ncbi.nlm.nih.gov/38365811/)

In Clarity AD, 12.6% of participants receiving lecanemab experienced amyloid-related imaging abnormalities with edema or effusion. [Source 1](https://pubmed.ncbi.nlm.nih.gov/38365811/)

In the TRAILBLAZER-ALZ 2 trial, the treatment-minus-placebo difference in CDR-SB change at 76 weeks for the combined tau population was -0.7 points (95% CI, -0.95 to -0.45). [Source 1](https://pubmed.ncbi.nlm.nih.gov/37459141/)

In the TRAILBLAZER-ALZ 2 trial, 24.0% of participants receiving donanemab had amyloid-related imaging abnormalities with edema or effusion compared to 2.1% in the placebo group. [Source 1](https://pubmed.ncbi.nlm.nih.gov/37459141/)

</details>

<details>
<summary><b>Q7 · 0 → 1 / 4</b> · Which LDL-lowering drug did each of CLEAR Outcomes, FOURIER and ODYSSEY OUTCOMES test, and what hazard ratio with…</summary>

Which LDL-lowering drug did each of CLEAR Outcomes, FOURIER and ODYSSEY OUTCOMES test, and what hazard ratio with 95% confidence interval did it achieve versus placebo for that trial’s primary cardiovascular composite? In CLEAR Outcomes, what percentage in each arm developed gout?

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| In CLEAR Outcomes bempedoic acid versus placebo had a hazard ratio of 0.87 (95% CI 0.79 to 0.96) for the primary composite. | No | No | No |
| In FOURIER the primary composite hazard ratio for evolocumab versus placebo was 0.85 (95% CI 0.79 to 0.92). | No | Yes | Yes |
| In ODYSSEY OUTCOMES the primary composite hazard ratio for alirocumab versus placebo was 0.85 (95% CI 0.78 to 0.93). | No | No | No |
| In CLEAR Outcomes gout occurred in 3.1% with bempedoic acid and 2.1% with placebo. | No | No | No |

**D · recorded answer**

In the FOURIER trial, evolocumab significantly reduced the risk of the primary composite endpoint of cardiovascular death, myocardial infarction, stroke, hospitalization for unstable angina, or coronary revascularization compared to placebo, with 9.8% of patients in the evolocumab group experiencing the event versus 11.3% in the placebo group (hazard ratio 0.85; 95% CI 0.79 to 0.92; P&lt;0.001). [Source 1](https://pubmed.ncbi.nlm.nih.gov/28304224/)

A composite primary end-point event occurred in 903 patients (9.5%) in the alirocumab group and in 1052 patients (11.1%) in the placebo group (hazard ratio, 0.85; 95% confidence interval [CI], 0.78 to 0.93; P&lt;0.001). [Source 1](https://pubmed.ncbi.nlm.nih.gov/30403574/)

The CLEAR Outcomes trial is investigating bempedoic acid, but cardiovascular outcome data are not yet available. [Source 1](https://pubmed.ncbi.nlm.nih.gov/35956226/)

The provided evidence does not report the percentage of patients who developed gout in either arm of the CLEAR Outcomes trial. [Source 1](https://pubmed.ncbi.nlm.nih.gov/35956226/)

</details>

<details>
<summary><b>Q8 · 1 → 3 / 4</b> · Did starting renal replacement therapy earlier significantly reduce mortality in critically ill patients with acu…</summary>

Did starting renal replacement therapy earlier significantly reduce mortality in critically ill patients with acute kidney injury? Compare the mortality percentages by strategy and the statistical conclusions at day 60 in AKIKI and day 90 in ELAIN and STARRT-AKI. Among STARRT-AKI survivors at day 90, what proportion in each group still depended on renal replacement therapy?

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| AKIKI estimated 60-day mortality at 48.5% with early initiation and 49.7% with delayed initiation, a nonsignificant difference. | No | No | No |
| ELAIN found significantly lower 90-day mortality with early initiation (39.3%) than with delayed initiation (54.7%). | No | Yes | Yes |
| In STARRT-AKI 90-day mortality was 43.9% with the accelerated strategy and 43.7% with the standard strategy, with no significant difference. | Yes | Yes | Yes |
| Among 90-day survivors in STARRT-AKI, 10.4% in the accelerated group and 6.0% in the standard group remained dependent on renal replacement therapy. | No | Yes | Yes |

**D · recorded answer**

Among 231 critically ill patients with acute kidney injury enrolled in The ELAIN Randomized Clinical Trial, early initiation of renal replacement therapy significantly reduced 90-day all-cause mortality to 39.3% (44 of 112 patients) compared with 54.7% (65 of 119 patients) in the delayed initiation group, with a hazard ratio of 0.66 (95% CI, 0.45 to 0.97) and an absolute difference of -15.4% (95% CI, -28.1% to -2.6%; P = .03). [Source 1](https://pubmed.ncbi.nlm.nih.gov/27209269/)

At 90 days, death occurred in 43.9% of the accelerated-strategy group and 43.7% of the standard-strategy group (P = 0.92). [Source 1](https://pubmed.ncbi.nlm.nih.gov/32668114/)

Among survivors at 90 days in the STARRT-AKI trial, continued dependence on renal-replacement therapy was observed in 10.4% (85 of 814 patients) of the accelerated-strategy group versus 6.0% (49 of 815 patients) of the standard-strategy group, with a relative risk of 1.74 (95% CI, 1.24 to 2.43). [Source 1](https://pubmed.ncbi.nlm.nih.gov/32668114/)

</details>

<details>
<summary><b>Q9 · 2 → 0 / 4</b> · How well can DNA tests detect advanced precancerous lesions compared with colorectal cancer itself?</summary>

How well can DNA tests detect advanced precancerous lesions compared with colorectal cancer itself? Use the separate 2024 screening studies that used colonoscopy as the reference. Report the sensitivity for each finding, to one decimal place, for both the blood test for cell-free DNA and the next-generation multitarget stool DNA test.

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| The blood test for cell-free DNA had 13.2% sensitivity for advanced precancerous lesions. | Yes | Yes | No |
| The blood test for cell-free DNA detected 83.1% of colorectal cancers found on screening colonoscopy. | Yes | Yes | No |
| The next-generation multitarget stool DNA test had 43.4% sensitivity for advanced precancerous lesions. | No | No | No |
| The next-generation multitarget stool DNA test had 93.9% sensitivity for colorectal cancer. | No | No | No |

**D · recorded answer**

In the prospective multicenter study (NCT04369053) using colonoscopy as the reference, the blood-based circulating tumor DNA test demonstrated a sensitivity of 79.2% (57/72; 95% CI, 68.4%-86.9%) for colorectal cancer and a sensitivity of 12.5% (321/2567; 95% CI, 11.3%-13.8%) for advanced precancerous lesions. [Source 1](https://pubmed.ncbi.nlm.nih.gov/40455622/)

In the VS cross-validation study, the next-generation mt-sDNA test detected advanced precancerous lesions with 57.2% sensitivity. [Source 1](https://pubmed.ncbi.nlm.nih.gov/38224564/)

</details>

<details>
<summary><b>Q10 · 3 → 3 / 4</b> · When interpreting the 2013 randomized trials of arthroscopic partial meniscectomy for symptomatic meniscal tears,…</summary>

When interpreting the 2013 randomized trials of arthroscopic partial meniscectomy for symptomatic meniscal tears, how did knee osteoarthritis eligibility differ in the sham surgery and physical therapy comparisons, including any imaging and severity requirements? In the intention-to-treat analyses, did meniscectomy significantly improve any primary outcome over sham surgery at 12 months or physical function over physical therapy at six months?

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| The sham surgery trial enrolled patients without knee osteoarthritis. | Yes | Yes | Yes |
| In the intention-to-treat analysis, meniscectomy showed no significant advantage over sham surgery on any primary outcome at 12 months. | Yes | Yes | Yes |
| The physical therapy trial required imaging evidence of mild-to-moderate knee osteoarthritis. | Yes | Yes | Yes |
| By intention to treat, surgery followed by physical therapy did not significantly improve physical function over physical therapy alone at six months. | No | No | No |

**D · recorded answer**

Patients in the trial had no knee osteoarthritis. [Source 1](https://pubmed.ncbi.nlm.nih.gov/24369076/)

In the intention-to-treat analysis, arthroscopic partial meniscectomy did not significantly improve any primary outcome over sham surgery at 12 months. [Source 1](https://pubmed.ncbi.nlm.nih.gov/24369076/)

Eligibility included patients with meniscal tear and mild-to-moderate osteoarthritis on imaging. [Source 1](https://pubmed.ncbi.nlm.nih.gov/23506518/)

In the intention-to-treat analysis of the MeTeOR trial, arthroscopic partial meniscectomy did not significantly improve physical function over physical therapy at 6 months. [Source 1](https://pubmed.ncbi.nlm.nih.gov/23506518/)

</details>

<details>
<summary><b>Q11 · 0 → 0 / 4</b> · Two cohort reports published in 2013 examined stopping smoking in midlife. Among UK women who quit permanently at…</summary>

Two cohort reports published in 2013 examined stopping smoking in midlife. Among UK women who quit permanently at ages 35–44, what were the relative risks of death from all causes and from lung cancer compared with never-smokers? In the US analysis of adults interviewed in 1997–2004, how many years of life were gained compared with continued smoking by quitting at ages 35–44 and at ages 45–54?

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| UK women who quit smoking permanently at ages 35–44 had an all-cause mortality relative risk of 1.20 compared with never-smokers. | No | No | No |
| UK women who quit smoking permanently at ages 35–44 had a lung cancer mortality relative risk of 3.34 compared with never-smokers. | No | No | No |
| US adults who quit smoking at ages 35–44 gained about nine years of life compared with those who continued smoking. | No | No | No |
| US adults who quit smoking at ages 45–54 gained about six years of life compared with those who continued smoking. | No | No | No |

**D · recorded answer**

These findings indicate that quitting smoking at younger ages, specifically before 40 years, yields large reductions in mortality risk and avoids the majority of years otherwise lost due to smoking. [Source 1](https://pubmed.ncbi.nlm.nih.gov/32207405/) [Source 2](https://pubmed.ncbi.nlm.nih.gov/38936681/)

</details>

<details>
<summary><b>Q12 · 2 → 3 / 4</b> · For latent tuberculosis infection, what was the difference in treatment completion in percentage points for four …</summary>

For latent tuberculosis infection, what was the difference in treatment completion in percentage points for four months of rifampin versus nine months of isoniazid in the 2018 randomized trials in children and adults? Use the adjusted estimate for children. How many children in each arm developed active tuberculosis, and did the adult trial establish noninferiority or superiority of rifampin for prevention?

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| Among children, the adjusted treatment completion rate was 13.4 percentage points higher with four months of rifampin than with nine months of isoniazid. | Yes | Yes | Yes |
| No children receiving rifampin and two children receiving isoniazid developed active tuberculosis. | No | Yes | Yes |
| Among adults, treatment completion was 15.1 percentage points higher with four months of rifampin than with nine months of isoniazid. | No | No | No |
| In adults, rifampin met the noninferiority criterion for preventing active tuberculosis but did not demonstrate superiority to isoniazid. | Yes | Yes | Yes |

**D · recorded answer**

In the pediatric trial, the adjusted difference in treatment completion rates was 13.4 percentage points (95% CI, 7.5 to 19.3), with 85.3% (360 of 422) of children in the 4-month rifampin arm completing therapy compared to 76.4% (311 of 407) in the 9-month isoniazid arm. [Source 1](https://pubmed.ncbi.nlm.nih.gov/30067928/)

Active tuberculosis was diagnosed in 2 children in the isoniazid group during 542 person-years of follow-up, compared with no cases in the rifampin group during 562 person-years, yielding a rate difference of -0.37 cases per 100 person-years (95% CI, -0.88 to 0.14). [Source 1](https://pubmed.ncbi.nlm.nih.gov/30067928/)

The adult trial established noninferiority of the 4-month rifampin regimen compared with the 9-month isoniazid regimen, but did not establish superiority. [Source 1](https://pubmed.ncbi.nlm.nih.gov/30067931/)

In the adult trial, 4 patients in the rifampin group and 4 patients in the isoniazid group developed confirmed active tuberculosis. [Source 1](https://pubmed.ncbi.nlm.nih.gov/30067931/)

</details>

<details>
<summary><b>Q13 · 3 → 4 / 4</b> · What were the benefits and risks of freezing embryos before transfer in separate randomized IVF trials in women w…</summary>

What were the benefits and risks of freezing embryos before transfer in separate randomized IVF trials in women with polycystic ovary syndrome and in ovulatory women? Consider first IVF cycles with up to two cleavage-stage embryos transferred. For each population, did freezing significantly improve the live birth rate after the first transfer, and what were the ovarian hyperstimulation syndrome rates with frozen and fresh transfer?

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| In women with polycystic ovary syndrome, frozen embryo transfer significantly increased live birth after the first transfer compared with fresh transfer. | Yes | Yes | Yes |
| In women with polycystic ovary syndrome, ovarian hyperstimulation syndrome occurred in 1.3% with frozen transfer and 7.1% with fresh transfer. | Yes | Yes | Yes |
| Among ovulatory women, the live birth rate after the first transfer did not differ significantly between frozen and fresh embryo transfer. | No | Yes | Yes |
| Among ovulatory women, ovarian hyperstimulation syndrome occurred in 0.6% with frozen transfer and 2.0% with fresh transfer. | Yes | Yes | Yes |

**D · recorded answer**

In women with polycystic ovary syndrome undergoing their first IVF cycle with up to two cleavage-stage embryos, frozen-embryo transfer resulted in a higher frequency of live birth after the first transfer than fresh-embryo transfer (49.3% vs. 42.0%; rate ratio, 1.17; 95% CI, 1.05 to 1.31; P=0.004). [Source 1](https://pubmed.ncbi.nlm.nih.gov/27509101/)

For women with polycystic ovary syndrome, frozen-embryo transfer was associated with a lower frequency of ovarian hyperstimulation syndrome (1.3% vs. 7.1%; rate ratio, 0.19; 95% CI, 0.10 to 0.37; P&lt;0.001) but a higher frequency of preeclampsia (4.4% vs. 1.4%; rate ratio, 3.12; 95% CI, 1.26 to 7.73; P=0.009) compared to fresh-embryo transfer. [Source 1](https://pubmed.ncbi.nlm.nih.gov/27509101/)

In the multicenter randomized trial involving 2157 women undergoing their first in vitro fertilization cycle, the live-birth rate did not differ significantly between the frozen-embryo group and the fresh-embryo group (48.7% and 50.2%, respectively; relative risk, 0.97; 95% confidence interval, 0.89 to 1.06; P=0.50). [Source 1](https://pubmed.ncbi.nlm.nih.gov/29320646/)

Among ovulatory women, frozen-embryo transfer resulted in a significantly lower risk of ovarian hyperstimulation syndrome than fresh-embryo transfer (0.6% vs. 2.0%; relative risk, 0.32; 95% CI, 0.14 to 0.74; P=0.005). [Source 1](https://pubmed.ncbi.nlm.nih.gov/29320646/)

</details>

<details>
<summary><b>Q14 · 2 → 4 / 4</b> · How quickly did oral JAK1 inhibitors relieve itch compared with dupilumab in the 2021 trials for moderate-to-seve…</summary>

How quickly did oral JAK1 inhibitors relieve itch compared with dupilumab in the 2021 trials for moderate-to-severe atopic dermatitis? For upadacitinib 30 mg and its comparator, give the mean percentage improvement in worst itch at week 1 and identify which arm had the higher rate of serious infections. In the trial with two abrocitinib doses, which doses showed superior itch response to dupilumab at week 2, and how frequent was nausea with each dose?

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| At week 1 the mean improvement in Worst Pruritus Numerical Rating Scale score was 31.4% with upadacitinib 30 mg and 8.8% with dupilumab. | Yes | Yes | Yes |
| Serious infections occurred at a higher rate with upadacitinib than with dupilumab. | No | Yes | Yes |
| At week 2, abrocitinib 200 mg showed superior itch response to dupilumab, whereas 100 mg did not show superiority. | Yes | Yes | Yes |
| Nausea occurred in 11.1% of those taking abrocitinib 200 mg and 4.2% of those taking 100 mg. | No | Yes | Yes |

**D · recorded answer**

At week 1, mean percentage improvement in worst itch was 31.4% for upadacitinib 30 mg vs 8.8% for dupilumab. [Source 1](https://pubmed.ncbi.nlm.nih.gov/34347860/)

Rates of serious infection, eczema herpeticum, herpes zoster, and laboratory-related adverse events were higher in the upadacitinib group compared to the dupilumab group in the Heads Up trial. [Source 1](https://pubmed.ncbi.nlm.nih.gov/34347860/)

The 200-mg dose of abrocitinib was superior to dupilumab with respect to itch response at week 2, while the 100-mg dose was not, as reported in the JADE COMPARE trial. [Source 1](https://pubmed.ncbi.nlm.nih.gov/33761207/)

Nausea occurred in 11.1% of patients in the 200-mg abrocitinib group and 4.2% of those in the 100-mg abrocitinib group, while acne occurred in 6.6% and 2.9% respectively in the JADE COMPARE trial. [Source 1](https://pubmed.ncbi.nlm.nih.gov/33761207/)

</details>

<details>
<summary><b>Q15 · 1 → 3 / 4</b> · Which of three randomized intensive care strategies for acute respiratory distress syndrome significantly reduced…</summary>

Which of three randomized intensive care strategies for acute respiratory distress syndrome significantly reduced mortality? Give mortality percentages for both arms of each comparison, keeping the endpoints separate. Use death before discharge home breathing unassisted for lower versus traditional tidal volumes, 28-day mortality for prone sessions of at least 16 hours versus supine positioning, and 90-day in-hospital mortality for early cisatracurium with deep sedation versus usual care with lighter sedation. Also compare mean ventilator-free days through day 28 in the tidal volume trial.

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| Mortality before discharge home breathing unassisted was significantly lower with lower tidal volumes than with traditional volumes, at 31.0% versus 39.8%. | No | Yes | Yes |
| During the first 28 days, patients averaged 12 ventilator-free days with lower tidal volumes and 10 with traditional tidal volumes. | Yes | Yes | Yes |
| In severe acute respiratory distress syndrome, 28-day mortality was significantly lower with prolonged prone positioning than with supine positioning, at 16.0% versus 32.8%. | No | No | Yes |
| In-hospital mortality by day 90 was 42.5% with early cisatracurium and deep sedation versus 42.8% with usual care and lighter sedation targets, with no significant difference. | No | No | No |

**D · recorded answer**

The trial was stopped after the enrollment of 861 patients because mortality was lower in the group treated with lower tidal volumes than in the group treated with traditional tidal volumes (31.0 percent vs. 39.8 percent, P=0.007). [Source 1](https://pubmed.ncbi.nlm.nih.gov/10793162/)

In the same trial, the mean number of ventilator-free days through day 28 was greater with lower tidal volumes (12) than with traditional tidal volumes (10). [Source 1](https://pubmed.ncbi.nlm.nih.gov/10793162/)

In the PROSEVA trial, 28-day mortality was 16.0% in the prone group compared to 32.8% in the supine group (P&lt;0.001). [Source 1](https://pubmed.ncbi.nlm.nih.gov/23688302/)

In this multicenter, prospective, randomized, controlled trial (PROSEVA; NCT00527813) involving 466 patients with severe ARDS (defined as a ratio of the partial pressure of arterial oxygen to the fraction of inspired oxygen of less than 150 mm Hg, with an FiO2 of at least 0.6, a positive end-expiratory pressure of at least 5 cm of water, and a tidal volume close to 6 ml per kilogram of predicted body weight), the 28-day mortality was 16.0% in the prone group (sessions of at least 16 hours) versus 32.8% in the supine group. [Source 1](https://pubmed.ncbi.nlm.nih.gov/23688302/)

</details>

<details>
<summary><b>Q16 · 0 → 0 / 4</b> · What hazard ratios for gastric cancer did randomized trials of Helicobacter pylori eradication therapy report in …</summary>

What hazard ratios for gastric cancer did randomized trials of Helicobacter pylori eradication therapy report in three settings? Compare treatment assignment with control in infected first-degree relatives of gastric cancer patients, in patients monitored for metachronous cancer after endoscopic resection of early gastric cancer or high-grade adenoma, and in a Chinese village trial of quadruple therapy. For the relatives, also report the separate hazard ratio comparing confirmed eradication with persistent infection.

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| Among infected first-degree relatives of patients with gastric cancer, the hazard ratio for gastric cancer was 0.45 for assignment to eradication therapy versus placebo. | No | No | No |
| Among first-degree relatives, the hazard ratio for gastric cancer was 0.27 for those with successful H. pylori eradication compared with those with persistent infection. | No | No | No |
| After endoscopic resection of early gastric cancer or high-grade adenoma, the hazard ratio for metachronous gastric cancer was 0.50 with H. pylori eradication therapy versus placebo. | No | No | No |
| In the Chinese village trial, the intention-to-treat hazard ratio for incident gastric cancer was 0.86 for quadruple H. pylori treatment versus control. | No | No | No |

**D · recorded answer**

In the Chinese village trial, H pylori eradication reduced gastric cancer incidence versus placebo with a hazard ratio of 0.57 (95% CI, 0.33-0.98). [Source 1](https://pubmed.ncbi.nlm.nih.gov/35364066/)

In the same trial, confirmed eradication reduced gastric cancer incidence versus persistent infection with a hazard ratio of 0.46 (95% CI, 0.26-0.83). [Source 1](https://pubmed.ncbi.nlm.nih.gov/35364066/)

In patients with early gastric cancer, H pylori eradication reduced metachronous carcinoma incidence versus control with a hazard ratio of 0.339 (95% CI, 0.157-0.729). [Source 1](https://pubmed.ncbi.nlm.nih.gov/18675689/)

</details>

<details>
<summary><b>Q17 · 4 → 4 / 4</b> · In Drosophila, how did replacing arginine 54 in the Bicoid homeodomain affect RNA and DNA binding, and could the …</summary>

In Drosophila, how did replacing arginine 54 in the Bicoid homeodomain affect RNA and DNA binding, and could the mutant proteins still activate transcriptional targets? In an in vivo sensor for caudal translation, what happened to Bicoid repression when the miR-2 site in the 3′ UTR was mutated? How fully could a compensatory microRNA restore repression?

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| Replacing Bicoid homeodomain arginine 54 altered RNA binding while leaving DNA binding intact. | Yes | Yes | Yes |
| Bicoid mutants with arginine 54 replaced retained the ability to activate transcriptional target genes. | Yes | Yes | Yes |
| Mutation of the miR-2 target site in the caudal 3′ UTR abolished repression by Bicoid in the sensor assay. | Yes | Yes | Yes |
| A microRNA engineered to bind the mutated caudal target restored Bicoid-mediated repression only partially. | Yes | Yes | Yes |

**D · recorded answer**

Replacement of arginine 54 in the Bicoid homeodomain alters RNA binding properties but does not affect DNA binding properties. [Source 1](https://pubmed.ncbi.nlm.nih.gov/10882080/)

Bicoid mutants with the arginine 54 replacement fail to repress cad mRNA translation, whereas transcriptional target genes are still activated. [Source 1](https://pubmed.ncbi.nlm.nih.gov/10882080/)

Mutating the miR-2 site in the 3′ UTR abolishes Bicoid-mediated repression of caudal translation. [Source 1](https://pubmed.ncbi.nlm.nih.gov/23910663/)

Mutating the site abolishes repression, which is partly reversed by expressing a compensatory microRNA. [Source 1](https://pubmed.ncbi.nlm.nih.gov/23910663/)

</details>

<details>
<summary><b>Q18 · 4 → 4 / 4</b> · Can yeast Hsp104 lacking its N-terminal domain (Hsp104Δ147) support propagation of [PSI+], and does overproducing…</summary>

Can yeast Hsp104 lacking its N-terminal domain (Hsp104Δ147) support propagation of [PSI+], and does overproducing this variant cure [PSI+]? For the [URE3] prion, compare the effects of overproducing Hsp104 itself and the Hsp40 chaperone Ydj1p. Describe the time course and extent of any [URE3] loss.

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| Hsp104Δ147 supported propagation of [PSI+] despite deletion of the N-terminal domain. | Yes | Yes | Yes |
| Overexpression of Hsp104Δ147 failed to cure yeast of [PSI+]. | Yes | Yes | Yes |
| Overproduction of Hsp104 left [URE3] stability unchanged. | Yes | Yes | Yes |
| Overproduction of Ydj1p led to gradual and ultimately complete loss of [URE3]. | Yes | Yes | Yes |

**D · recorded answer**

Hsp104Δ147 lacking the N-terminal domain supported [PSI+] propagation in yeast cells. [Source 1](https://pubmed.ncbi.nlm.nih.gov/16582428/)

Overexpressing Hsp104Δ147 failed to cure [PSI+] in yeast, unlike wild-type Hsp104. [Source 1](https://pubmed.ncbi.nlm.nih.gov/16582428/)

We find that an insertion mutation or deletion of HSP104 results in inability to propagate the [URE3] prion. However, overproduction of Hsp104 does not affect the stability of [URE3], in contrast to what is found for the [PSI(+)] prion, which is known to be cured by either overproduction or deficiency of Hsp104. We find that overproduction of Ydj1p results in a gradual complete loss of [URE3]. [Source 1](https://pubmed.ncbi.nlm.nih.gov/11073991/)

</details>

<details>
<summary><b>Q19 · 4 → 4 / 4</b> · How did the pupillary light reflex of melanopsin knockout mice compare with wild type at low and at high irradian…</summary>

How did the pupillary light reflex of melanopsin knockout mice compare with wild type at low and at high irradiance? When investigators instead selectively ablated Brn3b-positive intrinsically photosensitive retinal ganglion cells, how severely was the pupil response affected, and what happened to circadian photoentrainment?

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| At low irradiance, melanopsin knockout mice had a pupillary light reflex indistinguishable from wild type. | Yes | Yes | Yes |
| At high irradiance, the pupillary light reflex in melanopsin knockout mice was incomplete. | Yes | Yes | Yes |
| Selective ablation of Brn3b-positive intrinsically photosensitive retinal ganglion cells severely disrupted the pupillary light reflex. | Yes | Yes | Yes |
| Circadian photoentrainment was preserved after selective ablation of Brn3b-positive intrinsically photosensitive retinal ganglion cells. | Yes | Yes | Yes |

**D · recorded answer**

In melanopsin-knockout mice, the pupillary light reflex was indistinguishable from wild type at low irradiances but was incomplete at high irradiances. [Source 1](https://pubmed.ncbi.nlm.nih.gov/12522249/)

Selective ablation of Brn3b-positive intrinsically photosensitive retinal ganglion cells severely impaired the pupillary light reflex while leaving circadian photoentrainment intact. [Source 1](https://pubmed.ncbi.nlm.nih.gov/31387875/)

</details>

<details>
<summary><b>Q20 · 3 → 3 / 4</b> · What links the environment of Vibrio cholerae to its HapR quorum-sensing system?</summary>

What links the environment of Vibrio cholerae to its HapR quorum-sensing system? Compare biofilms with planktonic cultures for CAI-1 concentration and the timing of quorum-sensing induction measured through HapR. During passage through mucin, what flagellar event triggers release of which anti-sigma factor, and in what direction does FliA regulate hapR expression?

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| Vibrio cholerae biofilms had higher concentrations of the quorum-sensing signal CAI-1 than planktonic cultures. | Yes | Yes | Yes |
| HapR expression and activity indicated earlier induction of quorum sensing in biofilm-associated V. cholerae than in planktonic cultures. | No | No | No |
| As V. cholerae penetrated mucin, flagellar breakage triggered secretion of the anti-sigma factor FlgM. | Yes | Yes | Yes |
| The alternative sigma factor FliA repressed hapR expression in V. cholerae. | Yes | Yes | Yes |

**D · recorded answer**

The concentration of the quorum-sensing signal molecule CAI-1 is higher in biofilms than in planktonic cultures, resulting in earlier expression of the quorum sensing regulator HapR. [Source 1](https://pubmed.ncbi.nlm.nih.gov/17074850/)

Passage through mucin triggers the breaking of flagella, which causes the secretion of the anti-sigma factor FlgM, and FliA regulates hapR expression in a repressive direction. [Source 1](https://pubmed.ncbi.nlm.nih.gov/18606988/)

</details>

<details>
<summary><b>Q21 · 3 → 4 / 4</b> · Quantify the acute and sustained responses of rat collecting ducts to vasopressin signaling. At 20 minutes after …</summary>

Quantify the acute and sustained responses of rat collecting ducts to vasopressin signaling. At 20 minutes after intravenous DDAVP, what fold changes did immunoblots show in the ratio of plasma membrane to intracellular vesicle AQP2 in rats without pretreatment and in rats water-loaded for 12 hours? After five days of vasopressin infusion in Brattleboro rats, by what factors did AQP-CD protein expression and inner medullary collecting duct osmotic water permeability change relative to vehicle?

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| In rats without water loading, DDAVP increased the plasma membrane to intracellular vesicle AQP2 ratio twofold at 20 minutes. | Yes | Yes | Yes |
| In rats water-loaded for 12 hours, DDAVP increased the plasma membrane to intracellular vesicle AQP2 ratio 2.9-fold at 20 minutes. | No | No | Yes |
| Five days of vasopressin infusion increased collecting duct AQP-CD protein expression nearly threefold in Brattleboro rats relative to vehicle. | Yes | Yes | Yes |
| Inner medullary collecting duct osmotic water permeability rose threefold in Brattleboro rats infused with vasopressin for five days compared with vehicle. | Yes | Yes | Yes |

**D · recorded answer**

In rats without pretreatment, immunoblots showed a 2.0-fold increase in the ratio of plasma membrane to intracellular vesicle AQP2 20 minutes after intravenous DDAVP treatment. [Source 1](https://pubmed.ncbi.nlm.nih.gov/7573395/)

After five days of vasopressin infusion in Brattleboro rats, AQP-CD protein expression increased by nearly 3-fold relative to vehicle-infused controls, and inner medullary collecting duct osmotic water permeability increased by 3-fold relative to vehicle. [Source 1](https://pubmed.ncbi.nlm.nih.gov/7522327/)

Immunoblotting revealed that, compared with untreated controls, DDAVP treatment significantly increased the fraction of AQP2 protein associated with the plasma membrane fraction relative to intracellular vesicles, with this increase averaging 2.0-fold in untreated rats and 2.9-fold in rats water loaded for 12 h. [Source 1](https://pubmed.ncbi.nlm.nih.gov/7573395/)

</details>

<details>
<summary><b>Q22 · 1 → 2 / 4</b> · How is the flowering signal transmitted in Arabidopsis and read out at the rice shoot apex?</summary>

How is the flowering signal transmitted in Arabidopsis and read out at the rice shoot apex? In Arabidopsis ft-10 mutants, what effect did grafting one wild-type cotyledon have on late flowering, and how many days after grafting was a tagged FT protein seen crossing the graft junction? In rice shoot apical cells, which proteins act as intracellular receptors for Hd3a, and which gene does the resulting florigen activation complex induce?

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| A single wild-type cotyledon graft strongly suppressed the late flowering phenotype of Arabidopsis ft-10 mutants. | Yes | Yes | Yes |
| Tagged FT protein was detected moving across the cotyledon graft junction six days after grafting. | No | No | No |
| In rice shoot apical cells, 14-3-3 proteins serve as intracellular receptors for Hd3a. | No | Split | Split |
| The rice florigen activation complex induced transcription of OsMADS15. | No | Yes | Yes |

**D · recorded answer**

In Arabidopsis ft-10 mutants, grafting a single wild-type cotyledon strongly suppressed the late flowering phenotype, whereas Y-grafting shoots or butt-grafting roots did not result in comparably accelerated flowering. [Source 1](https://pubmed.ncbi.nlm.nih.gov/23204014/)

An FT protein with a T7 tag was transported from a donor scion to the apical region of recipient stock plants and became detectable within a day or two after grafting. [Source 1](https://pubmed.ncbi.nlm.nih.gov/18849573/)

The rice FT homologue Hd3a interacts with 14-3-3 proteins in the apical cells of shoots to form a complex that translocates to the nucleus and binds to the OsFD1 transcription factor, inducing OsMADS15 transcription and flowering. [Source 1](https://pubmed.ncbi.nlm.nih.gov/21804566/)

</details>

<details>
<summary><b>Q23 · 3 → 3 / 4</b> · How did cGAS knockdown affect IRF3 activation after DNA transfection?</summary>

How did cGAS knockdown affect IRF3 activation after DNA transfection? In a cell-free assay with mammalian cytosolic extracts, which two nucleotide substrates were used to make cGAMP, and how did DNA and RNA compare as triggers for its synthesis? During Mycobacterium tuberculosis infection, what effect did cGAS have on autophagic targeting of the bacteria?

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| Knocking down cGAS inhibited activation of IRF3 in response to transfected DNA. | Yes | Yes | Yes |
| Mammalian cytosolic extracts synthesized cGAMP from ATP and GTP in vitro. | Yes | Yes | Yes |
| DNA triggered cGAMP synthesis in mammalian cytosolic extracts, whereas RNA did not. | Yes | Yes | Yes |
| Sensing cytosolic DNA through cGAS promoted autophagic targeting of Mycobacterium tuberculosis. | No | No | No |

**D · recorded answer**

Knockdown of cGAS inhibited IRF3 activation and interferon-β induction by DNA transfection or DNA virus infection in mammalian cells. [Source 1](https://pubmed.ncbi.nlm.nih.gov/23258413/)

In a cell-free assay with mammalian cytosolic extracts, cGAMP was synthesized from adenosine triphosphate and guanosine triphosphate in the presence of DNA but not RNA. [Source 1](https://pubmed.ncbi.nlm.nih.gov/23258412/)

During Mycobacterium tuberculosis infection of macrophages, cGAS activated cell-intrinsic antibacterial defenses by promoting autophagic targeting of the bacteria. [Source 1](https://pubmed.ncbi.nlm.nih.gov/26048136/)

</details>

<details>
<summary><b>Q24 · 2 → 2 / 4</b> · What distances did individual motor heads travel in single-molecule experiments?</summary>

What distances did individual motor heads travel in single-molecule experiments? Give the mean step of a Cy3-labeled kinesin head on a microtubule and the step of a myosin V head tracked with two colors of quantum dots on actin. How far apart were the myosin V heads during pauses? For cytoplasmic dynein with one active and one inactive head, could movement remain processive, and what became of the inactive head?

| Provisional target | A | G | D |
| --- | --- | --- | --- |
| An individual Cy3-labeled kinesin head took steps averaging 17.3 nm. | No | No | No |
| An individual quantum dot-labeled myosin V head advanced 72 nm per step on actin. | Yes | Yes | Yes |
| The two myosin V heads were separated by 36 nm during pauses. | Yes | Yes | Yes |
| Cytoplasmic dynein could move processively with one active head dragging its inactive partner forward. | No | No | No |

**D · recorded answer**

Kinesin takes uniform 8-nm steps. [Source 1](https://pubmed.ncbi.nlm.nih.gov/18083906/)

In single-molecule experiments, a myosin V head tracked with two colors of quantum dots took 72-nm steps on actin. [Source 1](https://pubmed.ncbi.nlm.nih.gov/15764654/)

During pauses in motion, the two myosin V heads were separated by 36 nm. [Source 1](https://pubmed.ncbi.nlm.nih.gov/15764654/)

</details>

## Expert calibration

The [expert review hub](calibration/README.md) separates candidate verification, citation support, target coverage and study scope. Send only the blind review form to reviewers. Do not post completed reviews in this repository.

[Dashboard maintenance](dashboard/README.md) · Generated with `python3 docs/dashboard/github_view.py`.
