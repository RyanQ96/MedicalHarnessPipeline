# ES4 — One more line identified the study, not necessarily the result's scope

**No additional complete finding was supported by both readers.** A question-guided line supplied the six missing identities and exposed one deliberately wrong attribution. The nearest line did neither. The six identity gains came from **three lines in three papers**, not six independent replications. The predeclared preference criterion failed.

[Protocol and bounds](protocol.md) · [shared rubric](rubric.md) `c682871` · [35 masked packets](packets.json) and [locked assignment](mapping.json) `18fccfa` · [Reader A](reader_a.json) `92e56c7` · [Reader B](reader_b.json) · [paired results](results.json).

## What was actually compared

Four retired EF4B questions, 16 audited targets. Four had no exposed direct result (1.1, 1.3, 6.1, 6.3). One direct line was exposed but never nominated (11.1). We kept **11 nominated findings** from six same-report batches. Freeze the first nomination event, then take the shortest submitted context in it, not the shortest across later reads. This mixes old readers; it is not an available single-reader baseline. Four candidates carried no context, four carried one line, two carried two, one carried four. Two had failed blind binding (11.2, 11.3); three mapped to discontinuous requests (3.2–3.4). Only six had continuous, bound comparisons. The audit measures an upstream opportunity, not what would pass the old pipeline.

B keeps the result and context. N adds the nearest unused line in exposed order. Q scans that already available batch and adds one line maximizing new question identifiers, then other question words. Neither sees the target mapping or evaluation prompt. No paper was opened. The 84 available line incidences were **not** exhaustively judged. For 11.2 an extra line also exceeds the old four-context cap. Per-target one-line budgets are equal; characters and computational work are not.

| 11 main targets | B · local | N · nearest | Q · question cues |
|---|---:|---:|---:|
| Complete, Reader A / Reader B | 3 / 3 | 3 / 3 | **5 / 3** |
| Both support identity | 5 | 5 | **11** |
| Both support result tuple or qualitative observation | 10 | 10 | 10 |
| Both support remaining scientific binding | 3 | 3 | 3 |
| Both support all three | 3 | 3 | 3 |
| Added lines / distinct lines | 0 / 0 | 11 / 11 | 11 / 7 |
| Added characters, counting each exposure | 0 | 2,280 | 2,059 |

The three already complete cases stayed complete. Both readers started with eight unresolved cases. N left all eight unresolved. Q left six jointly unresolved by both individual readings and two disputed (not jointly established); zero concordant gains or losses. No main target received an explicit conflict. **This does not test false-closure rates on a representative negative panel.**

## Where action choice mattered

The actions chose different lines on 10/11 targets, including at least one per question. Seven of those ten were initially open. Shared lines count once per unique package for agreement. The negative control is separate from the 11.

| Question | Different / same | Local evidence and remaining gap |
|---|---:|---|
| W17 Q1 | 2 / 0 | `32223112#a10` names Caravaggio for both estimates. The six-month course in `#a4` does not by itself establish the observation period. The bleeding direction is an answer variable. |
| W17 Q11 | 3 / 0 | The lineage and two Myc-omitted findings already met the local rubric. Extra context yielded no new closure; two versions had been rejected upstream. |
| EF2 Q3 | 4 / 0 | `37018468#a12` supplies RSVpreF and age, not bivalency or one dose. `38091530#a14` supplies mRNA-1345, one dose, age and placebo for two results. Whether these are shown to be **original trial data** was disputed. |
| EF2 Q6 | 1 / 1 | For 6.2 both picked `39557487#a11`. For 6.4 Q added `#a15` (unsuitable population) but still lacked randomized regimen and explicit sleep CI level. N added `#a10`; its 95% CI belongs to frequency, not sleep. |

**Same anchor, wrong request:** the control asked for mRNA-1345 with the RSVpreF lower-respiratory result. B and N were U for both readers. Q's `37018468#a12` turned this into an explicit product conflict for both. The very same line *confirmed* identity under the correct request but did not establish all conditions. One selected counterexample is not a specificity estimate.

## Independent judgments, not clinical gold

Two research sessions with prior exposure to these questions independently recorded the 35 packages before exchanging judgments. Arm names, target codes and scoring keys were withheld; overlap, length and source familiarity could reveal condition. Agreement: identity **35/35**, result **35/35**, scientific binding and joint status **33/35** each. Reader B's transferred file matches the sealed SHA256 `fcae9700c0ab6d8a032668ea0acbd8e2f5d4514175fba1ef2b8d7ecd3d7d25a1`.

At `30ab6b4616` and `8e0a9f2db6`, A accepted an endpoint-specific result plus a matching trial conclusion as evidence of a primary comparison. B required evidence that these were the authors' own data. Both cases use the same conclusion and both old requests were discontinuous. Neither reading was revised. The registered conservative tally counts no disputed gain. No clinical adjudication, held-out effect or improvement in answer quality follows.

**Next test:** ask reviewers to define what establishes primary-study provenance. Compare a methods/design line against a conclusion on still-incomplete cases, fixing the existing evidence and limiting the test to independently available, pre-action alternatives. Do not spend another line merely because identity was resolved.

## Reproduce

From the worktree root, using only archived reader batches, same-report source spans and the sealed judgments:

```sh
D=research/local_read
A=../wt-evidence-first-97478af1/data
PY=/home/qiurui96/MedicalHarness/.venv/bin/python
CUDA_VISIBLE_DEVICES="" "$PY" -B "$D/pack.py" "$A" --check
CUDA_VISIBLE_DEVICES="" "$PY" -B "$D/score.py" "$A" --check
```

`pack.py` uses the existing ES1 input manifest and an additional pinned EF4B batches hash. Its check reuses the frozen masking salt. The [local requests](requests.json) are manual audit prompts, not runtime inputs. The [score](score.py) preserves both sets of signs. Zero new model calls, tokens, searches or competition changes.
