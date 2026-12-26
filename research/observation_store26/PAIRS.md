# S25 · Optional report routes before W1

The hypothesis is that seeing the available one-card paths for each side
helps the Writer answer a requested comparison while keeping both sides
checkable. This arm changes only the first Writer input. It makes no calls,
changes no defaults and leaves Local, Whole and the output schema intact.

## Replay

Use the existing `choices.offer(state, native)` once for the review. Retain
the exact local request bytes and its decoded reply together. With the same
pre-W1 state and original `full_writer.project(state)` triple, call

```python
from research.observation_store26 import pairs

writer = pairs.render(state, native, sent, reply)
diagnostics = pairs.audit(state, native, sent, reply)
```

Both functions independently replay S24e.1. Pass the actual decisions and
labels object, including an empty labels array when appropriate. Keep the
S24e.1 caller checks for completion, transport and duplicate JSON keys.
The byte check rejects a stale offer. A reply from another offer that also
passes every current check is indistinguishable without caller provenance.

## What reaches W1

On success the original system text gains a guide and the original data gains
one `routes` key. Under `across`, each original report ID groups selected S
addresses. Each S retains its `result_pointer` and/or `lead` entries as
`[one-based occurrence ID within S, selected U]`. Equal printed values can
have different IDs. The unchanged anchors contain offsets and any labels.

For each S, `context_by_U` lists every U with a replayed result role for
that S, each with its own ordered context addresses. A context-only U
cannot substitute for the result path. A lead stays a lead even when a
different U checked the same S. Only selected checked results can supply
the two sides. The Writer must verify the meaning and scope in each chosen
card. A result role alone cannot establish that the selected number is the
requested outcome.

The original `relation_witnesses.index` must cover both reports and
`distinct` must find no shared identity key. This excludes missing or
ambiguous registrations and can miss routes when the original map lacks
an eligible nomination. It cannot prove independence. The registry and
index supply no Writer facts. As a conservative duplicate guard, any shared
selected checked line after case folding and whitespace normalization
blocks the report pair, even if other lines differ. Paraphrases can escape
this check. Only report conflicts among otherwise routable groups need
`except_pairs`. Other selected reports stay under `separate`. No card
pairs are enumerated and no target alignment is inferred.

## No-op and audit

An unavailable or stale offer, invalid input, abstention, any rejected row,
lack of two eligible reports or insufficient space returns exactly
`choices.render`, including any surviving anchors, or `None` if unavailable.
The entire addition must fit the existing serialized Writer byte check.
No excerpts are shortened. Token fit remains unmeasured.

Inspect `status`, `reason`, `invalid` and `selected` first. On a matching offer,
`offered_checked` counts menu entries with a checked path. `offered_reports`,
`unknown_identity` and `conflicts` describe that opportunity even on abstention.
`alternatives` and `dual_role` describe the original paths. `shared_lines`,
`leads`, `checked_reports`, `repeated_results` and `routable_reports` describe
surviving selections before the final gate. When serialized, `original_bytes`
and `proposed_bytes` show the cost even on `route_budget`. Audit data never
enters the prompt.

## Fictional loom controls

```sh
python3 -B -S -m unittest research.observation_store26.test_pairs research.observation_store26.test_choices research.observation_store26.test_anchors
```

The four-entry loom menu has 144 legal decision combinations with empty
labels. Exactly 40 supply both sides and 104 preserve the original request.
These checks measure routing and byte parity only. The effect on Writer
answers remains unmeasured.
