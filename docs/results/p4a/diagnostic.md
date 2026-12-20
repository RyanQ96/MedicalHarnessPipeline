# P4a | A question phrase rarely recovers the condition in full

**Stop.** In the first and only pass, 167 of 268 positions were flagged. Just three flagged phrases fully located the required missing detail, covering four of 23 direct targets. Even under the generous assumption that every flag on a direct position could select its intended field, only 21 targets could be reached. The result fails each of the three numerical gates. No answers, votes, verifier rules, thresholds or model weights changed.

## Frozen design and interpretation

The control audit was sealed at dd5e294. The detector and anonymous inputs were sealed at d152bb1 and the 268 outputs at 2208c36 before the join. I designed this retrospective test after reading the same development panels. It has no holdout claim. The original questions and team targets are provisional. No new reader, support judge or expert assessment was used. All phrase interpretations here are my retrospective assessments.

The primary rule chooses at most one question-linked phrase in a sentence's own non-title excerpts. Alternative proposals may help identify the phrase when the declared result IDs overlap. The inputs exclude historical decisions and reference labels. The report highlights exactly the emitted substring. It is easy to silently fill in the rest of the sentence when inspecting a flag. I required the missing condition itself to be present in the flagged material and applicable to this result. The pre-existing sentence supplies the result. Seeing the necessary words somewhere nearby earns no credit.

| Population | Broad eligibility | Primary trigger |
| --- | ---: | ---: |
| Sentence positions | 206/268 | 167/268 |
| Questions with any flag | 47/48 | 45/48 |
| Retrospective local positions | 31/34 | 29/34 |
| Retrospective local targets | 32/35 | 30/35 |
| Direct positions reached | 20/22 | 20/22 |
| Direct targets at these positions | 21/23 | 21/23 |
| Complete direct positions | No phrase | 3/22 |
| Complete direct targets | No phrase | 4/23 |
| Individually necessary sentences touched | 51 | 38 |
| Existing grounded targets dependent on at least one such sentence | 48/88 | 36/88 |
| Existing grounded targets with all alternatives touched for one or both readers | 65/88 | 48/88 |

The two sets of flagged sentences overlap in 159 positions. The broad criterion uses only report count and number of non-title lines. It does not claim to identify a missing condition. The 20 direct positions reached by each method are position counts. No assumption of equivalent edits is warranted. The primary trigger left 101 positions silent. The 167 flags include 29 local positions, 20 of them direct. The remaining 138 flags have no local label. Some add context. A performance precision estimate for arbitrary improvements would require additional labels.

## Exact-field audit

| First-pass panel | All positions | Flags | Complete direct targets | Partial | Wrong field | Unsafe | Silent |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| P1 · W16 A | 73 | 53 | 3/7 | 1 | 2 | 1 | 0 |
| P2 · W14 B2 | 104 | 57 | 1/9 | 1 | 5 | 0 | 2 |
| P3 · W12 G | 91 | 57 | 0/7 | 4 | 2 | 1 | 0 |
| Total | 268 | 167 | 4/23 | 6 | 9 | 2 | 2 |

Three positions account for the four complete field matches. W16 Q3 S2 locates the inclusive ejection fraction boundary. W16 Q9 S1 locates both cell types for two findings. The cell types distinguish the experiment without proving a publication date. W14 Q6 S4 locates the subgroup restriction on the C-reactive protein measurement. These are field matches. None was tested as a revision or awarded a point.

* W16 Q3 S4 selects only “ejection fraction” and leaves out “more than 40%”. The adjacent text is visible to the analyst. It falls outside the returned offsets.
* W14 Q9 S3 selects “exclusively or predominantly” and misses the definition of treatment success. The exact outcome condition and the feeding population live on different lines.
* W12 Q7 S4 selects “chemotherapy alone” for a denominator restricted to those who underwent surgery. W12 Q12 S2 says only “low risk” without disambiguating risk of death from risk of bleeding. I treated that latter label as partial. It is a borderline interpretation and does not affect the decision.
* W16 Q6 S2–S4 swap analysis names. W14 Q11 S4 selects the 110 mg phrase for the 150 mg result. W14 Q12 S4 selects the recruitment period for a six-week result. W14 Q5 S2 selects the KCCQ least-squares mean for the median walk-distance difference. The same paper, even the same line, can contain several experiments, populations or measurements. W12 Q14 S3 risks copying the original fly strain's expression system onto the new strain. No actual answer was changed.
* W14 Q2 S4 and W14 Q16 S5 are silent on the two missed direct targets, metastatic disease and the in vivo setting respectively. A qualifier can be present in an excerpt without matching a permitted phrase.

## All flags and costs

Every flag has one leading classification. Three are complete, six partial, 13 wrong-field, 25 present a scientific binding risk, 38 are redundant or uninformative, 49 provide other context and 33 remain uncertain. The last two groups have no demonstrated incremental credit. Eighteen groups repeat the same question, line and offsets across multiple sentences, accounting for 22 excess appearances. Repeated evidence may be appropriate on multiple results. The duplicate count cannot be converted to a cost saving.

Of 88 phrases also present in an alternative proposal, three are complete, six partial and 14 present a binding risk. The remaining 79 source-only phrases have zero complete matches and 11 risks. This descriptive split depends on the policy ranking, the report and the available proposals. It cannot identify a causal advantage for a proposal. The 25 risk flags are cautions, not observed model errors in a revised answer.

The unit of risk here is an archived sufficient group. A sentence is individually necessary when some reader's every fully supported group for a grounded target contains that sentence. The joint count also includes cases where separate flags together affect all the alternatives. Exposure does not imply that any target would actually be lost. The rule added zero model calls. Acting once on every flag would open up to 167 actions. We have no latency or scoring measurement for such a policy.

## Decision

The detector located four targets against the required twelve. It completed three flags against the required 84, and touched 38 individually necessary sentences against a limit strictly below three. Keep it disabled. I would pause final-sentence repair. The stronger hypothesis is to preserve a typed condition while extracting a result, with an explicit link to the same comparison arm, analysis, endpoint and time window. The system would still have to demonstrate that these links survive verification and do not distort already supported statements. This remains an untested design question.

## Verification

The frozen rule, synthetic tests and data checksums are in freeze.sha256. The first output digest is in outputs.sha256. The separate review.txt contains one record per flag. Keys encode panel, question number and sentence letter starting at A. The score join validates the lookup, source offsets and existing scores against STOP. The private explorer includes every control question, its original answer and paper links. The report contains labels and must remain separate from blinded expert calibration.
