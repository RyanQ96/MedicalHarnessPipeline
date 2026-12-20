# One delivery track: condition-preserving full-answer Writer

## Context

The deliverable is a component in the competition harness that produces a coherent answer without giving up supported scientific results. A newly observed failure is a regression case for this component, not a new experiment by default. Only this component is in active competition development. The owner of the competition worktree owns its implementation and initial paired readings. The coordinator checks the integration path, baseline, failure accounting and promotion evidence independently. No changes to the default, no new questions, external review, training, push or merge under this contract.

## Q&A & references

**Has it improved the competition run?** Not demonstrated. [P7](../p7/protocol.md) freezes a component diagnostic. The P7 A/B contrast only changes the order of the sentence fields. Its R_post is the single-report selection after a common check; it is not an unmodified pipeline. Keep its tests, budgets, ballots and order decision intact. Do not insert new controls into that reading.

**What did the prior pipeline actually deliver?** [Locked original exports](original.json) give the ordered baseline for the six repeated development cases. Live `export.render` reproduced all six archived complete answer objects, including metadata, text, passage union, references and sentence-to-publication links. The historical originals contain 34 sentences, not 31. W16 07, W14 03 and W12 05 each have an additional sentence connecting two publications. These may be supported or wrong. They must not be silently removed from the comparator or treated as three points. These are three historical configurations, not one new run of the current default.

**Which control will a connected Writer have to beat?** Use `configs/w15_recheck.toml` on the `d8a4e38` development baseline with the Writer disabled. The merged configuration SHA-256 is `5de175be42e770007b9799cee10be552e49ca172f4893763a6d41a53d7979d79`. The CLI has no universal default and this is not an official result. Preserve `scope_synthesis` view G, its original comparisons or fallback and subsequent `reconsider` check/confirm. Capture the comparison after all late actions inside `Harness.run`, immediately before normal export, not at `scope_merge`. Keep the original intact if the opt-in delivery path fails, and count each such fallback as a failed Writer attempt.

**What counts as progress?**

1. **Component.** Keep one lineage, a fixed question manifest, the original calls, the full first attempts and the same safety metrics. Track A and B against one another and R_post under the P7 protocol. Inspect exact new and lost grounded targets, full support, comparison validity, wrong attribution, overreach, empty answers, reader preference and actual usage. A passing field, export, test or count of links is not a quality improvement. Field order may be inconclusive even if both full Writers beat R; in that case there is no order winner. Do not choose a winner on a tie.
2. **Connection.** In an isolated, default-off branch, use the same candidate implementation and its deterministic source bindings. Run the unmodified route and opt-in route from the same eligible state. Confirm the final result reaches the normal CLI export after all configured late actions. Require exact off-path parity, identical upstream inputs and no drift between the offline and integrated candidate requests, admitted sentences, ordered source bindings and exported answers when replaying the same calls. A failed candidate stays failed in the diagnostic. If a later delivery version permits fallback, report the pre-fallback failure and delivered fallback separately, never as a Writer win. Distinguish a replay, an entry-point integration test and an actual question-to-answer execution.
3. **Answer.** Preserve an untouched contemporary full-pipeline comparator including any original comparison sentence and fallback. Freeze its configuration and cost limits before paired execution. Separately keep the historical six as regression anchors. Do not compare reader totals across batches: use a new, masked, same-session paired evaluation for full outputs, including the unchanged baseline, all empty responses and failures. Require no lost grounded baseline targets, at least one newly supported target requiring new prose, no increase in empty answers, misassignment, overreach or missing comparison sides, and more joint whole-answer wins than losses. Inspect agreement and disagreement claims independently. Record latency and tokens alongside quality. A development pass is evidence for replication only, not an official Grounded Nugget F1 or CCA result.

## When a version fails

Find the first broken handoff on a concrete same-question loss: was the source absent, was a condition lost in the input mapping, did the Writer omit or misbind it, did admission erase it, or did the final export change it? Freeze the minimal input, required fact and observable assertion; show a failing test or locked counterexample before a single bounded fix. Require both the case and the unchanged regression set to be checked. No prompt sweep or best-of retries. Cap at two fix-and-retest cycles on the same component before an explicit keep, rollback or blocker review. No new mainline unless a reproducible upstream limit or irreducible safety trade-off is documented. Keep first-pass outcomes and repaired versions separate; the same retired set is not independent validation.

## Delivery candidate selection, before P7 unmasking

Keep the six question IDs in `original.json` and all responses, including no-card, malformed, rejected and fallback cases. If exactly one order passes every frozen P7 criterion, carry it forward. Otherwise there is no P7 winner: use the prespecified `uses_first` design as the component under repair for the development regression only, not as a claimed winner. Never route per question or pick among repeated outputs. Record the original attempt, independently observed loss and one corresponding change before each of at most two repair passes. No learned or heuristic selector may view assessment labels during delivery. These six questions measure development progress and cannot establish generalization.

### Integration boundary

`[full_writer] enabled = true` and `order = "uses_first"` or `"text_first"` enable one arm in an isolated development configuration. The `full-writer` optional dependency is required. No tracked config is enabled. The harness applies one sweep after late actions, logs original and attempted bindings, retains the complete baseline if admission fails, and exports through `cli.cmd_run`. Model costs are charged even when the answer falls back, with missing usage indicated separately. Only an approved locally managed service may run live. Offline tests use stubs. Neither contract parity nor an offline CLI path amounts to a new scored run.

## Reproduce the original control lock

From this worktree with the project interpreter, `ARCHIVE` is the original `data` folder containing the W16/A, W14/B2 and W12/G archives, and `DATA` is the competition branch's `data` with P1–P3 checkpoints and the pre-inference P7 inputs. No model output, key or reader ballot is needed.

```bash
CUDA_VISIBLE_DEVICES='' python -B -m scripts.writer_delivery_baseline --archive "$ARCHIVE" --data "$DATA" --check
```
