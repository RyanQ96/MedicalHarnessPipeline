# P3 | How much can changing the final comparison recover?

**Keep the original policy.** The two new readers credited the same 39 targets in every arm. The sentence checks left the same 34 grounded targets out of 72. The expanded view improved one local citation judgment and impaired another. On one of the four rewritten questions it turned complementary evidence into an apparent disagreement. The proposed rewrite fails the coverage, scientific preservation, overreach and edit stability requirements.

## Scope and control

We kept all 18 retired W12 G questions. Each had four provisional targets written for development. None is a new competition test. P3 changed only the last accepted comparison. It preserved all preceding sentences, source documents, ordered article identifiers, reference numbering and the pooled excerpts in the exported answer. Replaying the archived inputs and both passes with recorded replies and calling export.render confirmed these constraints. A change in internal citations alone could never count as an edit.

Nine questions had an eligible pair of findings and nine had no such final comparison. Thirteen of 18 endpoints matched earlier accepted checks with exact text and ordered excerpts. Six pairs had such checks on both sides. Q13 S10 contributes a tenth multi-paper sentence to the safety denominator without an eligible final pair. In earlier feasibility checks across P0–P2, reattaching previously selected same-paper excerpts alone changed 18 of 24 local screen inputs and zero exported answers. That observation motivated testing visible changes to the sentence.

STOP preserved the archived answer. N exposed the two endpoint findings and their 65 source lines across nine pairs, including four titles. E added 11 different non-title lines already cited in those answers from the same two articles. Only six pairs had any new material. Neither writer saw the old comparison. A separate verifier saw the proposed relationship and evidence with the question withheld. Both arms used the same generator, check, fallback and limits. The three pairs with identical inputs reused matching requests within each pass. No diagnostic relied on an invisible change of references to claim a competition gain.

## First pass

| Measure | STOP | N | E |
| --- | ---: | ---: | ---: |
| Visible changes from STOP | 0/18 | 4/18 | 4/18 |
| Both readers credited | 39/72 | 39/72 | 39/72 |
| Both readers had fully supported groups | 34/72 | 34/72 | 34/72 |
| Split votes | 1 | 2 | 2 |
| Fully supported sentences | 77/91 | 76/91 | 77/91 |
| Full support and both papers contributing | 7/10 | 6/10 | 7/10 |
| Same check for eligible comparisons | 6/9 | 5/9 | 6/9 |
| Overreach flags | 3 | 5 | 4 |
| Sentences with attribution flags from either reader | 5 | 5 | 5 |
| Empty answers | 0 | 0 | 0 |

Two fresh masked AI readers from the same model family each saw one remasked repeat. The repeat retained credit decisions for all four targets for each reader. A separate Qwen3-30B screen checked 97 distinct sentence and ordered excerpt combinations using 47,703 tokens. Each reader needed a sufficient sentence group with full support for every sentence. Across the multi-paper sentences all 20 article links contributed in each arm, including links in sentences with partial support. A relevant citation can support a detail while leaving a proposed relationship unjustified.

Every paired comparison had 18 ties on grounded coverage, with zero gains and zero losses even at target level. The first pass changed Q2, Q5, Q7 and Q18 under both policies. Only Q2 and Q7 differed between N and E in the exported answer. No identical exports concealed different local evidence between N and E on either pass. The exploratory contrast gives very little leverage to isolate the value of extra evidence. Keeping the recorded groups fixed, at least one reader needed the final comparison for two grounded targets in each arm, Q5.1 and Q6.3. This exercise says nothing about how a reader would rescore a shortened answer.

## Scientific review of the four edits

* **Q2 · MITRA-FR and COAPT.** Both edits retain mortality estimates and intervals. The additional E line concerns funding and registration. E calls the contrast a genuine difference despite different follow-up and no formal interaction comparison. Its final sentence omits the COAPT primary endpoint definition. N's wording about no mortality benefit is stronger than saying the observed difference was not statistically significant. Both passed the screen. Neither added grounded coverage. The medical-therapy-only comparator remained an issue for one reader.
* **Q5 · ATHENA and PALLAS.** Both policies retained the direction of the comparison and supplied interval and population details. The final sentence no longer named placebo explicitly. This did not create an additional credited target. The earlier findings and their supporting materials remained unchanged.
* **Q7 · DESKTOP III and GOG-0213.** STOP gave 75.5% and 67% complete resection without the relevant lines in the local comparison. E included 34874631#a8 and 31722153#a6, already used in S2 and S4. Both percentages concern patients who actually underwent surgery. The screen changed from partial to full. E left the denominator and the distinction between demonstrated survival benefit and lack of a significant difference less explicit. N suggested an advantage for chemotherapy even though the confidence interval of 0.97–1.72 for the hazard ratio included 1. This introduced an overreach flag. Since E changed both prose and local excerpts, the reason for its screen improvement cannot be isolated. The pooled article excerpts were already present in STOP.
* **Q18 · Hair-cell tip links.** The zebrafish perturbation and rodent localization experiments addressed complementary questions. Both arms saw identical evidence here. They characterized the results as a genuine difference, weakening the original synthesis. The independent screen went from full to partial and flagged overreach. This canceled E's one local support gain.

## Costs and repeatability

| Additional work | Model calls | Tokens | Model seconds |
| --- | ---: | ---: | ---: |
| First pass N alone | 13 | 14,389 | 6.179 |
| First pass E alone | 14 | 16,501 | 8.754 |
| First pass shared execution | 22 | 25,381 | 11.982 |
| Reverse pass shared execution | 22 | 25,082 | 11.195 |

The archived baseline cost was 2,139,183 logical tokens. N added 0.67% and E added 0.77% when costed separately. Recorded model seconds exclude other parts of the pipeline. The repeat and offline assessment are separate from deployment cost. Both passes stayed below the 36-call protocol cap and had no output truncations. On the first pass N abstained three times. E failed verification once, returned one invalid form and abstained once. Both policies fell back on two unresolved report dates and kept the nine paths without a comparison.

The reverse run touched the same questions. N reproduced 16/18 exports and 2/4 edited exports exactly. E reproduced 15/18 and 1/4, with only Q18 stable among the edited answers. The unchanged cases conceal sensitivity to repeated generation. We did not score the second pass or relax the predeclared thresholds. No competition default changed. These results concern a small retired panel with provisional targets, correlated AI readers and a fallible support screen.
