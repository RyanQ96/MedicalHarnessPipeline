# V2-A100 — competition track 00

`competition/v2-a100-base` is the untouched b1c5eb94 reference (runtime identical to 485eaa8b). `competition/v2-guarded-evidence` is the independent development worktree. Do not commit to or start jobs on the other v2 session's checkout. No merge to main, training or submission. A100 uses local Qwen3.5-35B-A3B BF16; the H100 reports used FP8. Neither quality nor speed is portable by assumption.

## First experiment: G1, destructive verification

A comparison can be present in the original passage, cards and draft but lost when the verifier asks a single sentence to answer both halves of a cross-study question. The v2 resolver can then choose just one card. G1 tests whether this loss can be prevented without trusting the draft unconditionally.

- Off by default. `python -m spark2.run ... --cfg '{"guarded_revision":true}'` runs it after ordinary verification and identity filtering, before `to_submission`. It does not expose the question to the local recheck. No prompt changes upstream; no changes to the evaluator.
- Trigger: a v2 revision or card fallback loses numeric tokens, or a retained sentence has a verifier error. A trigger is not a judgment. Never resurrect removed sentences without a surviving replacement. Refuse ambiguous provenance, number drops and identity mismatches. Only consider the actual draft with its original links; never write a new claim. No gold or inferred card labels in the recheck.
- Require an affirmative local check with resolvable original source IDs per paper, numeric coverage in the selected witnesses, then an affirmative in-context check of all proposed changes. Neither a time-out nor a missing field is a yes. Roll back failed restorations. Quarantine retained verifier errors unless the checks succeed. An empty fallback cannot count as verified. Do not hide incomplete questions.
- Controlled runner: `python -m spark2.guarded_pair --run A0 --questions clinical8.jsonl --seal SHA256_OF_SETTLED_JSON --out NEW_DIRECTORY --port LOCAL_PORT`. Requires an externally pinned A0 result with source hashes, exact roster and matching re-export for every question. Reports incremental requests, costs, failures and actual export changes, not end-to-end runtime. Use the guarded local job wrapper on the experiment host; do not resubmit spent or uncertain requests.
- Development baseline: eight previously seen clinical questions only. Keep 30 reader target, follow-up, normal map, writer and verify. Use the same final-answer U / M / E protocol for both arms and separate matching from support; include unsupported, contradiction and conflict outcomes. No promotion on unit tests, numeric coverage or tail replay. Require a new full run and a separate generalization check before accepting a new default.

## Transfer ledger

| Finding from earlier work | Status on this branch | Next acceptance check |
|---|---|---|
| Correct paired estimates can disappear at fallback; errors can bypass verification | G1 integrated, opt-in; test with the same frozen draft | Actual linked final comparisons recovered across questions; no new unsafe restores, scope expansion, lost valid facts or degraded conflict identification |
| Result identity is narrower than trial identity | Next independent ablation; not part of G1 | Keep primary report vs secondary analysis, first vs recurrent events, time, population, analysis set, effect direction and ratio reference bound through cards and writing |
| A pair of correct numbers is not a cross-study synthesis | Separate relationship-card trial after G1 | Require supported explicit agreement/disagreement with both sources; no causal inference from significance alone |
| Support judge can borrow identity from gold | Parallel evaluation control only | Freeze outputs, separate excerpt-only evidence from bibliography-assisted identity and from reference matching; keep disagreements, report every arm under the same rubric |

The original dev34 and reused validation40 are not fresh tests. Do not mix the H100 scores with A100 measurements. Keep the original eight-question roster, source hashes, service configuration and cost ledger outside Git; do not include run or judge material in code backups.
