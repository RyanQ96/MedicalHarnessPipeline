# EF4B | Reading more findings moves the cost downstream

The [protocol](protocol.md) fixes the input batches and maximum budgets. The [source review](reader-review.md) checks 54 distinct off-list anchors. [Machine counts](summary.json) separate extraction from matching.

| Reader | Direct results | First reply per exact request | Unique anchors | Off list | Read tokens | Verification tokens |
| --- | --- | --- | --- | --- | --- | --- |
| D · Direct | 9/12 | 9/12 | 12 | 3 | 26,611 | 64,156 |
| S · Study Map | 10/12 | 10/12 | 60 | 50 | 27,912 | 281,534 |
| I · Independent | 10/12 | 8/12 | 34 | 24 | 15,677 | 161,509 |

Each method saw 34 archived batches. D received the question and remaining original facets, including a narrow follow-up on W17 Q11. S and I read numbered lines only. These compare strategy packages under the old reading schedule. All three readers stayed within the generation budget. The observed costs vary with how many candidates each offered to the same checker. Totals exclude the shared archived planner, retrieval, answer writing and offline review.

## Where the result stops

| Method | Distinct candidates including context | Coherent | Direct targets after bind | Field checks | Discontinuous requests | Two-study requests | Continuous single-study pairs | Incomplete checks | Closed edges |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| D | 12 | 11 | 8 | 52 | 21 | 4 | 27 | 3 | 1 |
| S | 64 | 57 | 9 | 250 | 46 | 11 | 193 | 4 | 1 |
| I | 34 | 33 | 10 | 138 | 35 | 3 | 100 | 3 | 1 |

Continuous single-study pairs are structurally eligible. They include wrong studies and endpoints, so they cannot serve as a recall denominator. Identical ordered candidates share a recorded verification, charged once per arm. Incomplete checks are counted per arm. A candidate can appear in several arms.

The D and I closures were two distinct Myc-omitted protocol findings. S incorrectly linked the edoxaban result in `PMC8918974:11.s1` to the Caravaggio recurrence requirement. Its context `PMC8918974:30.s0` compares multiple trials and explicitly associates Caravaggio with apixaban. An exact quote inside the same review cannot establish that a result belongs to the requested trial. The study slot cited a phrase that did not identify Caravaggio. This error alone rules out promotion.

The planner also classified “original 2023 reports” as a study. No indexed-year check fired for that phrase. Field-level negatives cannot distinguish every conflict from absent evidence. Keep the papers available for other requirements.

No method earned a live test. S consumed 3.41 times the combined reader and check tokens of D. I consumed 1.95 times the tokens and lost its extraction advantage after discounting repeated identical requests. A bounded replay will trace protection and source availability without claiming answer credit.
