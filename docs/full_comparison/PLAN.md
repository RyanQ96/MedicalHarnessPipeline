# Can repeated report statements be replaced by one supported comparison?

Design and CPU-only falsification checks. Parent 6d9774ebdaf24347eefc82c35b791f2218102350.
No change to the generation pipeline, service or default. No study data, runs or grades.

## First possible difference

Preserve the entire current Writer, including the original first draft and all checks. Compare to
the actual, unmodified, fully admitted ordinary answer from that same run. Fork only after
`pipeline.py:579–582`, before returning the State. Keep that State as the rollback checkpoint.
Do not take a second sample of it. A failed new attempt costs its actual calls even on rollback.
An uncertain transport outcome stops the batch. Never present rollback as model success.

* `full_writer.py:36–87,257–312` projects single-report units, expands their ordered links,
  and records first_draft, candidate, kept, final_indices and admitted. Earlier findings are
  **not** the admitted Writer answer. A first draft may be unsupported.
* `comparison_completion.py:57–98` makes facts explicit within each position. The schema requires
  one string per original position. apply copies the position's source IDs unchanged.
  It cannot turn two single-report positions into one two-report sentence.
* `relation_completion.py:27–99` requires one eligible copied summary, with distinct anchors
  among all remaining positions. It can add direction witnesses to that sentence, not create
  a sentence or remove repeated positions. Preserve this branch unchanged.
* `_writer_contract.py:98–165` checks support and safety. Neither check audits what was lost.
  Whole can accept a residual after deletion. Empty Writer admission leaves the upstream answer,
  not a certified earlier draft. A different Complete plus usual fallback cannot protect the core.

## Bounded edit, only if eligible

1. Require the ordinary comparison_fidelity branch, global_checked, no fallback, no filtering,
   exact candidate/answer equality, intact ordered U and source bindings from draft to delivery.
   Rebuild the projection from the same event's original rows. All positions stay on the old
   contiguous D index space until the candidate is built. No using old votes to pass a new answer.
2. Examine the maximal consecutive suffix of single-report repeats. Each must have exactly one
   earlier single-report anchor whose ordered spans contain that entire path as a subsequence.
   At least two suffix reports, all distinct, all anchors before the cut. No picking a convenient
   subset, no joining disjoint rows to make an anchor, no swapping reports. Two IDs do not prove
   independent studies. The condition is a **structural ceiling**, not a duplicate detector.
3. Only one edit is representable. Keep the entire prefix verbatim and replace the suffix by
   one self-contained descriptive comparison, or abstain. Bind each side to its own retained
   anchor's complete ordered path in suffix order. Do not add evidence or let the model choose
   new links. Reject irrelevant or missing links. The summary must answer the requested relation
   without relisting every number. No relation already expressed, no padding. Every previous
   span has already appeared in the unchanged prefix. Thus reference numbering, ordered excerpts,
   bibliography and the prefix's inline citations must be identical. Recheck actual render.
4. Compare both versions of each dropped row (first draft and completed) **against its retained
   anchor and the exact proposed last sentence together**. A missing condition in either version,
   an unsupported addition or uncertainty about a mapping is a veto. No moving a lost scientific
   observation to another report, no use of the question or a bibliography as factual support.

## Two nested information bounds, one possible edit

Define the following per matched report under human inspection, not by matching strings.
K contains the supported propositions stated in the retained anchor. T contains all supported
propositions from its trailing draft and completed versions. Split T into scientific facts
and required identifiers according to their role in the evidence. Any uncertain role stops.
The complete proposed comparison is J, with an explicit attribution for each report.

* **P (pure removal)** requires T to be contained in K, including every required identifier.
  Even then J must add an appropriate, directly supported comparison, preserve attribution,
  and cover counterevidence. A shorter answer alone is no benefit.
* **I (identity carried forward)** requires every scientific fact of T in K. Only an identifier
  of that exact analysis as a whole may move. Each missing name, place or population label
  must be unambiguously stated on that side of J and directly documented in that report's
  bound lines. Require a one-to-one link from the old report and its own source to the actual
  wording of J. Mere co-occurrence in J is insufficient. If the label narrows a population,
  changes a denominator, picks a subgroup, analysis or time window, repairs an overbroad K,
  or is a setting only mentioned in the background, it cannot move.
* P is contained in I. I is contained in the structural ceiling. Neither P nor I is calculable
  from the source graph alone. Distinguish original structural exposure, unique matching,
  semantic eligibility, proposed edits, accepted edits and actual improvements. No claim of
  real-world reach. A repeated path can report a different supported result.

## Necessary vetoes before publishing any different answer

For a future test only, use one abstain-or-propose step followed by an independent loss review
that sees the full draft, original delivered answer, exact proposed answer and bound excerpts.
It must check each pair, the new comparison and the complete requested scope. No proposer rationale,
upstream verdict or historic score. Require one unambiguous decision per fixed pair. Reject if
any fact in the first draft was already lost in the ordinary answer and still missing. Protect
effect and comparator orientation, arms, endpoint, analysis, population, period, units, magnitude,
precision, significance, negative results and exceptions separately. Reject disagreement,
implicit shared scope, duplicate reporting as replication, mismatched metrics, methods as results,
missing sides, and selective omission of an opposing report. A difference in significance
does not identify different effects, interaction, a driver or reversal. Common direction cannot
establish equal size or a pooled trend. An uncertain estimate is not a null finding.
Only explicitly scoped descriptive statements are in bounds.

Then precheck **every** row using the original static gate. Require fresh Local on every row and
fresh Whole on that exact complete combination. Reject on any missing/duplicate vote, any
deletion (even a safe residual), unsafe residual, invalid reply, limit or export drift.
Check old/new State and rendered output before committing on a copy. No changes to the original
evidence list, no new retrieval, no retry. Mechanical tests cannot prove a semantic reviewer
will notice a swapped identity or two missed qualifiers.

Without an eligible suffix, zero follow-up calls. A future single bounded attempt at the original
caps would reserve at most 2048 (proposal) + 3072 (loss) + 3072 (Local) + 3072 (Whole) = 11264
extra output tokens. The existing four Writer calls reserve 10240, so at most 8 calls / 21504
for both Writer portions, excluding upstream. Verify actual tokenized input + reserve <= 32768
before each send. Do not truncate. Such a run is neither implemented nor authorized here.

## Stop

Stop with the baseline when structural evidence is absent. Before considering any experiment,
ask whether real cases can satisfy I, not just whether span keys recur. Keep the baseline if
no genuinely missing comparison can be stated while preserving all requested content, or if
the effective check would require guessing. In a future paired test one new unsupported claim,
lost condition, misattribution, obscured exception or damaged prefix vetoes adoption. Treat a
one-example gain as limited to that example. Do not choose treatments per question.
