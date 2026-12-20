# STOP audit | Where did the missing evidence go?

**Keep the existing answers.** This is a retrospective audit of all 48 retired controls. P1 used W16 A, P2 used W14 B2 and P3 used W12 G. Their different code, panels, voting batches and runtime conditions rule out a direct performance comparison. The 192 targets are provisional development annotations. The audit required no generation, new scoring or additional retrieval.

## Two routes to a missed target

| Panel | Neither reader | One reader | Both credited but support failed | Grounded | Total |
| --- | ---: | ---: | ---: | ---: | ---: |
| W16 A | 22 | 3 | 5 | 18 | 48 |
| W14 B2 | 25 | 2 | 9 | 36 | 72 |
| W12 G | 32 | 1 | 5 | 34 | 72 |
| All | 79 | 6 | 19 | 88 | 192 |

A grounded target has a fully supported sufficient group for each reader. For each of the 104 failures I read the recorded judgments and examined the relevant evidence. I used the original recorded decisions even for apparent inconsistencies, such as a favorable-sounding rationale paired with an empty group on W12 Q2.1. The labels below describe where the missing information can be inspected. They cannot establish whether a replacement will be correct or receive credit.

| Main obstacle among 85 without joint credit | Targets | Example |
| --- | ---: | --- |
| Missing detail in a selected result's own cited lines | 35 | W16 Q3 has both ejection fraction boundaries in the corresponding methods. |
| A different finding inside the citations | 3 | W16 Q11 reports the effect of knockdown. The four-hour induction is separate. |
| Additional line on another answer sentence from the same article | 3 | W12 Q9 needs the enrollment criteria on the adverse event. |
| Material in unselected candidate citations | 10 | W16 Q6 has the multinational enrollment locations in C1 and C2. |
| Needed element outside the final and candidate citations | 22 | Thirteen have the indicated material in prior reader inputs, two elsewhere in the trace, six with only the article recorded at that level and one with the article absent. |
| Uncertain, ambiguous or requiring extra inference | 12 | W14 Q7 has trial identity in a candidate title. A title alone does not prove all study conditions. |

The other 19 targets received both votes but failed support. Eleven involve a disputed comparison, six point first to a possible screen issue and two have mixed interpretation issues. For W16 Q1.3 the heart failure sentence cites a line that explicitly reports the finding, while the screen refers to the primary composite. For W14 Q6 the comparison overstates how closely two composite endpoints agree. An automatic relaxation would treat distinct cases alike. No screen decisions were reversed.

Independently of these labels, all designated reference IDs occurred among final citations for 72 of the 104 misses. Candidate citations supplied another eight. The actual needed field may occur elsewhere. A reference hit neither proves that a missing qualifier was stated nor identifies the stage that lost it.

## Which local losses matter?

The 35 targets point to 34 different single-report sentences on 24 questions. Each sentence has at least one designated result ID and the specified condition evidence in its own citations. Every one has recorded exposure of those lines together at both report_read and study_map. Of the 35 target instances, 34 are attached to sentences screened as full. The exception is W12 Q7.3, where the omitted surgical denominator changed the claim. By exact text and ordered citations, 24 targets match study_check, four report_check, and seven claim_decision. Identical earlier outputs do not uniquely establish causal origin.

Only **23** targets on 22 sentences in 18 questions are marked as directly requested. This includes a requested dimension whose value must come from the article. Eight cases combine implied, mixed or incompletely specified expectations. Four are extra details such as high cardiovascular risk in W16 Q1, exclusive safety assessment in W16 Q2, the antibiotic name in W16 Q5 and larval stage in W12 Q18. The question wording must never supply the answer. These distinctions are analyst judgments made after reading the panel.

I also traced alternative proposals for the same result. For 20 targets I could locate a concrete proposal carrying the missing content and the designated local context. Fourteen were rejected, including two targets on one proposal. Six passed, of which five were eligible and none selected. For the other 15 I did not establish such a proposal. Within the 23 direct cases the corresponding counts are 12 rejected, one accepted and ten unresolved. These are positive witnesses of wording. They are neither a census of all possible alternatives nor endorsements of entire sentences.

* W16 Q3 events 85 and 87 have the correct ejection fraction boundaries and hazard ratios. Each encountered a percentage outside the result line and separate study-name flags. Events 106 and 108 passed with the estimates and omitted the thresholds. The guard expects percentages on result lines even when a threshold defines eligibility. Removing one flag would leave other concerns.
* W14 Q9 event 90 names the feeding population and the 50% response definition. It also mentions a year and was rejected on multiple grounds. S3 cites the population, definition and result. Treating a response definition as an observed response rate would be an error.
* W12 Q2 event 105 already attached the mortality estimate to repair plus medical therapy versus medical therapy alone. C1 was eligible but did not survive selection. This is an opportunity to preserve a complete result, with all other checks still required.

## Selection risk and resources

Across 268 sentences, 236 cite one report. A broad rule that considers any single-report sentence with at least two non-title excerpts selects 206. This includes 31 of the 34 retrospectively highlighted sentences and 20 of the 22 with direct requests. It also touches 51 sentences that are individually necessary in every fully supported group of at least one reader for 48 distinct grounded targets. Only two of those sentences overlap the retrospective 34. Jointly touching the 34 exposes W16 Q5.3 and W12 Q18.4. Exposure describes a dependency in the recorded groups. It does not predict a lost score. The retrospective marks are unavailable to a deployed policy.

The 48 archived runs used 6,164,821 logical tokens. The 528 report reads and 528 study maps account for 1,238,526 tokens together. A retrospective subset of 62 calls containing the local sources used 78,634. The latter subset depends on the audit labels. Neither cost is a forecast of additional latency, tokens needed or savings. The STOP audit added zero model calls.

## Reproduction

Run `python -m scripts.stop_audit --check` from the private study worktree with the archived W12, W14 and W16 inputs. The script verifies checkpoint, trace, reference and score hashes, reconstructs the recorded grounded sets, checks the cited positions and regenerates both JSON files. The first digit of each four-digit key in notes.txt and requirements.txt identifies P1, P2 or P3, the next two give the question number and the last gives the target. The latter file records supporting event indices where available and exact question snippets. All interpretations are retrospective. No medical expert has adjudicated the audit.
