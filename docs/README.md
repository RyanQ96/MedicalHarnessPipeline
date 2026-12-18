# MedHarness · Research dashboard

**NIH SPARK · PubMed/PMC Task 2** &nbsp; | &nbsp; [Challenge notes](rules.md) · [Research plan](SPARK_v02.md) · [All experiments](results/) · [Expert calibration](calibration/README.md)

**Read here on GitHub** for paired results and cases. For the interactive workflow, prompt inspector and run explorer, open [dashboard/index.html](dashboard/index.html), choose **Download raw file**, then open the saved file in a browser. No server or installation is required.

## Paired experiments

Each row uses different synthetic questions. Compare A and D **within** a row, not percentages across rows. Both AI readers had to credit a supported target. These are not official scores or clinician judgments.

| Study | Change | Questions | A (baseline) | D | Net targets | Wins / ties / losses |
| --- | --- | ---: | --- | ---: | ---: | ---: |
| [W11](results/2026-12-18-w11.md) | Report-level graphs and correction | 24 | W10 combined · 55/96 | 66/96 | +11 | 10 / 13 / 1 |
| [W10](results/2026-12-17-w10.md) | Paper-by-paper reading and merging | 12 | W8 S55 · 30/48 | 35/48 | +5 | 4 / 8 / 0 |
| [W9](results/2026-12-17-w9.md) | Selection and compression | 12 | W8 S55 · 13/48 | 16/48 | +3 | 4 / 6 / 2 |

## W11 · What changed?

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

The [offline pilot](calibration/README.md) separates candidate verification, citation support, target coverage and study scope. Send only the blind review form to reviewers. Do not post completed reviews in this repository.

[Dashboard maintenance](dashboard/README.md) · Generated with `python3 docs/dashboard/github_view.py`.
