# Do ES4–6 identify a learning signal for marginal actions?

**Zero strict positive/negative action pairs. Zero evaluated preferences against STOP.** This remains true even with the generous definition of equal budget as one added line, and even if an explicit conflict were treated as a bad read. In reality, discovering an incompatibility may be a good read.

This is a recount of six sealed reader files and three source mappings at `f5134e4`, not a new review. [Definitions](counting.md) · [aggregate audit](audit.py) · [counts](counts.json). No training rows, synthetic cases, new evidence or model outputs.

## Denominator audit

ES4 and ES5 use the **same** 11 targets; ES6 contributes 11 different, context-stripped states. Never pair across states, outcomes or questions. The alternative sets have different meanings across studies. Counts below audit availability, not pooled performance.

* Across these 22 states there are 99 unordered nominal comparisons: 11 × choose(4,2) for ES4/5's N,Q,E,F and 11 × choose(3,2) for ES6's N,Q,M. Remove eight comparisons of an action with itself and 14 repeated contrasts induced by aliased arms. Of 77 distinct comparisons, **38 differ in added-line budget**. None of the remaining 39 matches exactly on added characters. Actual model cost was not measured.
* The 39 one-line contrasts cover 21 states, ten questions and 17 nominal report/registry clusters. They come from 55 arm slots → 52 distinct state/action observations → **48 distinct source lines**. Joint signs across those 52 observations: 10 supported (S), 34 unresolved (U), six explicit mismatches (C), two reader disagreements (X). Repeated evidence is not repeated independent support.

| Same-state, distinct one-line pairs | S/S | U/U | C/C | U/X | S/U | S/C |
|---|---:|---:|---:|---:|---:|---:|
| ES4 | 3 | 5 | 0 | 2 | 0 | 0 |
| ES6 | 0 | 17 | 6 | 0 | 6 | 0 |
| Total | 3 | 22 | 6 | 2 | 6 | **0** |

## Why the apparent positives are not demonstrations

**ES4:** all six distinct S observations were already S without the extra line. The two disputed packets concern the same report and are not negatives. The swapped-product control changes the request. Its U→C result under Q is useful refutation, not a negative action paired with the original target.

**ES5:** five E/F pairs are identical and six differ in budget. The five previously unresolved targets supported somewhere in E/F span only three papers and two questions. The two post-hoc methods-line witnesses reuse the same sentence. Nobody judged that isolated action. A sufficient group cited after seeing a full packet is not an observed one-line outcome.

**ES6:** the six S/U contrasts collapse to **four clusters in three questions**. The S line was already carried in two comparisons, the U line in two others. Only two comparisons have both lines outside the original context, and those share a single anchor in one question. Across all 31 distinct ES6 actions, 12 were previously carried. All 11 starting states had been stripped. Even the two novel-line comparisons do not tell us what either addition would do *with the original context restored*. U does not mean wrong, useless or worse than STOP.

A zero-extra-line packet is not a decision to stop, a final answer, or a measurement of the value of spending budget. The studies did not independently judge all available actions against an observed no-action answer. No defensible hard-negative preference follows for SFT, reward fitting or RLVR. This is not evidence that additional information cannot help.

## One small next experiment

Freeze **six independent trial families, one complete pre-action state and one fixed target each** before reading outcomes. Require two previously absent same-paper lines selected by frozen, label-free rules at a common budget. Preserve all carried evidence. Replay each line and STOP through the same frozen answer/update procedure, keeping everything else fixed. Two blinded domain reviewers independently compare the resulting answers to the pre-action state and a separate authoritative source, distinguishing a new supported finding, correct refutation, no change, unsupported assertion and unresolved. That is 18 outcomes and 36 first-pass ratings, not 36 independent trials. Keep unresolved cases for adjudication. Report how many states actually yield a supported preference, including ties and adverse changes, before considering any training.

Reproduce from the worktree root: `CUDA_VISIBLE_DEVICES="" /home/qiurui96/MedicalHarness/.venv/bin/python -B research/action_identifiability/audit.py --check`. The script authenticates the locked result manifests and recomputes joint signs from the readers. Only aggregates are exported.
