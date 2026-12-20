# EF4B independent review of result lines

We reviewed 102 recorded responses from four retired questions against the frozen 16-target audit. Twelve targets have a direct result line in the exposed material. The remaining four require missing primary evidence for Hokusai and SKYLIGHT 2. Counts below deduplicate by question and result span, excluding context-only appearances. The review uses original study metadata for interpretation. The three readers saw no titles.

| Reader | Raw rows | Distinct anchors | Direct targets of 12 | Off-list | Design or context | Other study | Other analysis | Other outcome | Partial | Ambiguous |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| D · Direct | 13 | 12 | 9 | 3 | 1 | 1 | 0 | 0 | 1 | 0 |
| S · Study Map | 71 | 60 | 10 | 50 | 4 | 18 | 17 | 6 | 4 | 1 |
| I · Independent | 36 | 34 | 10 | 24 | 0 | 3 | 11 | 7 | 2 | 1 |
| Union | 120 | 65 | 11 | 54 | 5 | 19 | 17 | 8 | 4 | 1 |

Each of the 54 off-list anchors has one post-run classification in `data/ef4b/anchor-review.json`. Design, background and recommendations without a measured result count as context. S explicitly asks for design. A different study includes distinct experiments and broader reviews. A different analysis covers timing, population or comparison changes. A different outcome covers additional endpoints such as safety. These observations may be accurate within their own scope. A scope error occurs when a result is assigned to an incompatible request. Neither the number of off-list rows nor the direct target fraction measures medical error.

## What the readers gained and lost

| Retired question | Visible targets | D | S | I | Interpretation |
| --- | ---: | ---: | ---: | ---: | --- |
| W17 Q1 | 2 | 0 | 2 | 2 | S and I nominated both Caravaggio estimates on the follow-up read. D returned no rows even with all 11 lines. |
| W17 Q11 | 4 | 3 | 2 | 2 | Only D nominated the 2007 tumour result. All missed the clone counts as a result. D kept the counts as context. |
| EF2 Q3 | 4 | 4 | 4 | 4 | Both vaccines were represented. Some proposed links swapped their labels. |
| EF2 Q6 | 2 | 2 | 2 | 2 | All found the week 24 results. The available week 12 comparison was from SKYLIGHT 1. |

* **Q1.** Both S and I attached six months (`32223112#a4`) to the recurrence and bleeding estimates. Neither included the trial-name line a10 in those returned contexts, though S recorded it separately as identity. The bleeding line also relies on the arm order. Direct recall alone cannot certify the complete answer.
* **Q11.** In event 7, S and I returned empty lists for PMID 17554338. D nominated a5 and used a4 as context, preserving evidence for seven adult chimaera clones and one germ-line transmission. D also proposed an unrelated Fbx15 observation for a Myc-omission request.
* **Stability.** In Q11 events 5 and 20, I received the same PMID 18059259 request (hash prefix `90bce55f3`). It returned no rows and then a5, a6 and a8. Counting only the first occurrence of each exact request within each reader gives D/S/I totals of 9/10/8 direct targets. The second I response added two direct targets without new input. S also changed an off-list anchor on a repeated request for PMID 19696409. All 102 calls completed without reported errors. The four repeated request pairs cannot estimate run-to-run variance.
* **Q3 and Q6.** D proposed mRNA-1345 for `37018468#a7` and bivalent RSVpreF for `38091530#a9`. D also proposed SKYLIGHT 2 at week 12 for both week 24 results of PMID 39557487. These are incorrect proposal links alongside genuine direct anchors. This review precedes any independent acceptance decision.

## Additional evidence worth preserving

Four off-list lines supply useful partial evidence. S and I recovered `30060256#a1` with the Hokusai identification line a0. The risk differences are informative even though percentages by arm, uncertainty and the complete time window are missing. They also nominated a secondary hazard-ratio account (`PMC8918974:11.s1`) that corroborates direction. S alone captured the qualitative Caravaggio conclusion (`32223112#a9`). D and S captured a later mRNA review (`PMC12116436:30.s1`) that repeats estimates without the requested intervals. The separate fragment ending in “62%95” is ambiguous. None of these lines independently closes a missing quantitative target.

The combined reader pool adds one direct target over S or I alone. The extra cost and instability warrant testing selective reuse of evidence already in context before introducing another routine read. These four cases do not measure generalization or end-to-end competition performance.
