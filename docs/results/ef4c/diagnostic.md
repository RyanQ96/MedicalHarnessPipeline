# EF4C | Where a missing observation can be recovered

The [bounded protocol](protocol.md) simulated 24 decisions on four retired questions. The [counts](summary.json) use the same pre-answer checkpoint and reference lines throughout. The recorded paths reproduce the exact source sets seen in EF3B. Every alternative preserves earlier lines. No model generated a new answer.

| Path | Questions with extra reading | First window | After same-paper read | Plus two in old pool order | Plus two by reranking | New lines before / after filtering |
| --- | --- | --- | --- | --- | --- | --- |
| Original gap decisions | 2 | 10 | 12 | 12 | 12 | 61 / 61 |
| Reopen all linked requests | 4 | 10 | 12 | 12 | 12 | 142 / 140 |
| Reopen an explicit time disagreement | 3 | 10 | 12 | 12 | 14 | 110 / 94 |

The columns for old order and reranking are alternatives. Counts out of 16 measure source access. The archived result line and the entire designated source group had identical reach counts on this panel. Other conditions can still be absent, including explicit formulation and confidence level. Fixed per-question limits led to different actual costs. No new competition credit, latency measurements or independent generalization estimates follow from this replay.

## Reconsider excluded candidates before adding more reading

In EF1 A Q1, the candidate C5 about six months of therapy passed study check 84. In EF2 D Q3, RENOIR candidates C6 and C8 passed checks 85 and 89. All three subsequently failed to enter the eligible list and are absent as exact sentence-and-source pairs in the final answers. These examples come from historical runs distinct from the EF3B replay. Reconsidering a candidate could avoid new reading. Each retained sentence would still need its own scope, attribution and context checked. No prior answer or adjudication enters a live policy.

## The role of the question

W17 Q1 asks whether both studies found increased bleeding. Direction is an answer variable. The planner placed “increase” in the request. The independent reader surfaced the correct Caravaggio line, 32223112#a8. The checker called its direction incompatible. It also left population and intervention unresolved. Removing the direction test alone would not have closed this request. A hazard ratio of 0.82 with a 95% interval from 0.40 to 1.69 does not establish a reduction. This result is relevant to the question. Hokusai PMID 29231094 falls outside this 30-paper pool. A broader search may help but was not performed.

## One recovery trace

EF2 Q6 requested the SKYLIGHT 2 week 12 findings. The archived checker linked a different trial's week 24 sleep result. All facets had links and no reading occurred. The exploratory trigger reopened the time facet, preserving both week 24 results. The initial pool placed PMID 36734148 sixth. It ranked first among previously unopened papers under that request. With a two-paper limit, the original order missed the report. The new reading schedule exposed 49 additional lines, of which 33 survived the unchanged pooled-report filter. The 12 lines of the target abstract included a2, a7 and a8.

| Reopened facet | Dose | SKYLIGHT 2 week 12 | Frequency | Severity | Sleep | Unsuitable population | All six |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Report rank among unopened papers | 2 | 1 | 2 | 2 | 17 | 15 | 3 |

Four of the six individual actions succeeded. The time trigger was chosen after examining this case. Only this question changed. The parser misses W4 and W12 and cannot disambiguate every compound interval or separate age from duration. The 45 mg severity estimate is −0.29 at both visits, with standard errors 0.06 and 0.08 respectively. A matching time mention cannot authorize closure. An absent time alone cannot establish contradiction.

## Decision

Keep the working single-draft control. No new question panel was opened. The narrowest next comparison would keep retrieval fixed and examine the loss of previously checked findings in scope selection, separately from question parsing. Do not spend another round before reviewing these results.

## Offline reproduction

Use the isolated worktree, its saved traces, the original read-only W17 reference panel and the corpus checkout's Python environment. The following checks do not call a model.

```sh
sha256sum --quiet -c docs/results/ef4c/{freeze,outputs,score}.sha256
python -m scripts.ef4c_score --w17 "$MH/data/w17/locked/gold.jsonl"
python -m scripts.ef4_report --check
```

For a separate reconstruction, run `python -m scripts.ef4c_pool --out data/ef4c/reconstructed.json` with a fresh path. Compare that file to the saved `pool.json` before grading.
