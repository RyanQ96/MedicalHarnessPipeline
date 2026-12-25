# Daily quality record

This is the results record, not a generation recipe or an evaluation prompt. It contains anonymous counts and final-file hashes, not answers, held-out cases, target text or review notes. The [interactive view](https://artifacts.internalmeta.com/a/40915383811409595) displays the actual clinical exports separately. Do not use that view for blind review.

## December 24 decision

[Recomputed results](2026-12-24.md) · [Aggregate-only input](2026-12-24.json)

Keep **S** as the scientific working baseline; no change to the default. Four previously used clinical development questions, not the 12-question panel, a confirmation split or an official estimate. Same provisional reference version, two independent staged AI reads of each distinct final presentation, not formally isolated IR1 or human ground truth. The mean absolute F1 difference can be small when precision is zero. Only 29/32 target decisions agree on S and F together. No reliable ranking claim.

- **S** is the historical complete workflow with the actually delivered replacement suffixes in A1 and A3. The recorded token and call counts are logical totals, not a fresh cold execution. `parent_core` is the historical parent query clock before these substitutions, not the latency of the changed suffix.
- **F** is the archived Fast R2 experiment, not the new default. It retains planning and screening. `incremental` measures only the new inference from reading onward, with token counts for those new calls. Grounded recall fell by 28.125 percentage points despite retaining 21/22 numerical roles. Never confuse these roles with the 16 provisional targets or with scientific synthesis.
- **C** is a new complete workflow changing the ordinary comparison-completion prompt. A1, A3 and A4 were delivered from the question through export. A2 stopped during Result Memory. Two unresolved records remain excluded from the known token bill; neither has been retried. The second shard only started the previously unstarted A3 and A4. All its answers were sealed before the supervisor's first idle check failed; later independent cleanup did not replace the first result. No promotion, substitution, per-question selection or four-case mean.

On the three common deliveries, the count of positive reads for each target is the same on S and C. The strict F1 difference comes from A3: C repeats already stated results rather than making the three-study comparison. A4 is easier to compare by outcome, but neither version explicitly frames both disagreements. A difference in statistical significance does not prove an interaction, an opposing direction or equivalence. A1 misses a vetted relative estimate at selection. These upstream changes confound a causal attribution to one prompt.

**Limits.** At the frozen split and bidirectional matching, perfect citation support alone would not raise S's strict F1; three answers have no reverse credit before support is consulted. An alternative allowance for verified incidental details changes the readings, not the generated document. The separate context and acronym export experiments changed zero of four actual S files each. First-draft navigation changed one of seven reconstructed requests (old A2 only); it has not been scored as a new answer. The service-orchestration simulation provides no production throughput evidence.

## Append the next day

Use one new `YYYY-MM-DD.json` per frozen comparison. Preserve the exact same baseline, question order, population digest and reading protocol for longitudinal comparisons. If any changes, declare a separate series and re-establish the control. Keep failed slots in their original position with `status=failed`, a reason and no answer, reads or agreement. Never convert a failure to an all-zero read. Only compare scores of common complete cases; the derived intersection can change across days.

For each actual answer record `claims`, `matched`, `semantic`, `grounded`, `unsupported`, `tp`, `fp`, `fn`, and `direct` separately for each reading. `direct` counts matched conflict events with linked evidence. Agreement counts the targets for which the two grounded-support decisions agree. Lock and verify the staged source packets before this reporting step; this small calculator cannot authenticate their provenance or judge entailment.

Run from this directory with standard Python 3.10+:

```sh
python3 -IBS report.py 2026-12-24.json
python3 -IBS report.py 2026-12-24.json --check
python3 -IBS test_daily.py
```

The first command emits Markdown only; `--check` compares it to its dated sibling. Precision is matched/claims, recall is grounded/targets. Compute harmonic F1 per reading first, average the two readings, then take the unweighted mean across questions. Clock types, hardware, attempted versus known usage, first cleanup status and failures must remain separate. A complete batch with valid deliveries is required to assess the actual competition throughput target.
