# P6.v1 | Preserving scientific conditions in a complete answer

## Question and isolation

Can a writer keep the useful content of selected findings and explain how studies relate, while preserving citations through review? This stage is a CPU prototype on six retired development questions. There are no new model results. No use of P5.S or M scores, new questions, training, changes to competition defaults, or calls to model services. Keep a transport and service freeze separate before any later inference.

Use the three previous retired checkpoints in P1, P2 and P3 order. Exclude the nine public P5.S hashes before inspecting eligible findings. Take the first two rows per panel with nonempty eligible and selected IDs by ascending SHA-256 of UTF-8 P6.v1| followed by the exact question. Never replace an item because of an error. The manifests pin both visible input and private rendering data. The panel contains 63 eligible findings, 32 selected single-report results and 112 source entries across six questions.

One projection exposes only the question, stable findings, exact excerpts and metadata, and selected finding IDs in historical order. Export verifies a bijection between visible source IDs and private span IDs, exact original text and article metadata. No earlier comparison, terminal answer, protected label, verifier decision, reviewer judgment or target enters generation. Keep every first attempt and the actual rendered response, both sentence-level links and the per-report reference union.

## Arms and decision points

* R replays only selected single-report text in its original order with its original citations. Apply the common admission to obtain R_post. Evaluate the fraction of already grounded R_post targets retained as a safety diagnostic.
* A writes an entire answer once. B writes an entire answer once from the same payload with one extra extractive plan. The Writer, system prompt, schema, cap, source order and selection flags match. B tests access to that plan, including its added computation.
* The B plan names each selected finding once. Its one result anchor and same-report context phrases are exact pointers. Keep unresolved roles, explicit contradictions, corrections, omissions and failed pointer checks visible in the log. This compact plan can miss a second outcome within a compound finding. The Writer always sees the original closure too. An unsupported or mismatched lead has no automatic protection.
* C starts with the exact admitted B. No second generation of B. Do not reconstruct an empty B draft or a draft emptied by admission. A separate reviewer sees the actual surviving prose, original evidence and selected findings. It identifies one supported gap or error and names the relevant result with its required citations. Allow one insertion or replacement. No deletion-only patch or recursive retry. A failed proposal, an unchanged edit or a patch without the required links leaves B_post unchanged.
* C_raw denotes the patched list only when a valid different list was proposed. Otherwise it is B_post. C_trial is the admission result for a changed list. Re-evaluate the entire list, including untouched sentences and their antecedents. Log which unedited sentences were removed. If the patch was removed or the actual rendered response did not change, deliver B_post. An independent final comparison sees the scoped evidence IDs, target, before and after, not the first review's judgments. Require an explicit fix, preservation and safety, no loss of a previously present finding, and no new wrong assignment. Unknown, error or truncation reverts the proposal. Count keep, invalid trigger, triggered without change, changed then reverted, and delivered separately. Only C_delivered enters the primary comparison.

Only exact repeated citation IDs within a sentence can be removed, preserving first-use order in every arm. Count original repeated IDs and all invalid outputs. Reject missing, foreign and empty IDs. No guesses or automatic references. Pure Methods, Objective and design headings cannot serve as outcome anchors. They can establish population or protocol. Mixed Methods and Results sections and unlabeled passages remain unverified candidates. Pointers and heading tests cannot establish which experiment produced a result. Audit every actual nomination and delivery for this failure, including mixed and unlabeled rows.

## Ceilings, failures and measurement

| Operation | Maximum calls per question | Completion cap per call |
|---|---:|---:|
| A and B complete Writer | 2 | 2,048 |
| B plan | 1 | 2,048 |
| C initial and final review | 2 | 2,048 |
| C local edit | 1 | 1,024 |
| R, A, B and changed C local and whole admission | 8 | 3,072 |

The ceiling is 14 attempts and 35,840 completion tokens per question, 84 attempts and 215,040 completion tokens across the panel. Use greedy Qwen3.5-35B-A3B thinking off for planning, writing and review. Use the frozen cf43128 admission locally with GPT-OSS-20B low. Each call has a 32,768 context ceiling, including its reserved completion capacity. No extra model calls on malformed responses, no regenerated plans, no retries after length stops and no question replacement. Invalid B plans produce an empty B and C. Transport must reject over-limit requests before dispatch and record errors without hidden reasoning. Record actual token usage and wall time per event, including shared work once. Additional compute is an explicit cost of the intervention.

Freeze the primary comparisons as B_post versus A_post and C_delivered versus B_post. Use the two-stage masked rubric from P5, with two independent readers, all six questions and 24 provisional targets. Reader-visible labels remain hidden. Count per-target gains and losses, shared fully supported groups, preservation of R_post, assignment and overreach errors, full citation support, empty outputs, answer preference, coherence, direction, relation safety, fallback frequency, costs and actual export changes. Keep raw, admitted and delivered results separate. An edited citation list may change the local evidence check while leaving the exported answer unchanged. Treat it as no delivered change. Mock outcomes test control flow only. Review failures even if a metric improves. No competition promotion from this panel.
