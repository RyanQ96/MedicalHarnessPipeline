# S24b · Numeric reading pointers before W1

Opt in by importing `research.observation_store26.anchors`. The original S24
entry points and the production pipeline are unchanged. This module builds
requests in memory. It has no transport, model, persistence or delivery path.

## Caller contract

Keep one original pre-W1 state with its ordered events and one native triple
throughout. The caller can send one local review and one W1.

```python
from medharness import full_writer
from research.observation_store26 import anchors

native = full_writer.project(state)
review = anchors.offer(state, native)
w1 = anchors.render(state, native)
if review is not None:
    sent = review.wire
    # Caller supplies the decoded JSON object from this exact request as reply.
    audit = anchors.validate(state, native, sent, reply)
    w1 = anchors.render(state, native, sent, reply)
```

- `offer` returns the original `Review(system, data, schema)` type or `None`.
  Its native `local` wire uses GPT, seed 0 and cap 3072. The caller owns
  duplicate-key, finish, transport and token checks. On failure use baseline W1.
- `validate` returns a detached audit. `render` independently replays the offer
  and checks the exact sent bytes. It returns a `writer_lineage26.Request`.
  An invalid native triple, prior Writer event or no native cards means no W1.
  Missing, stale, unusable, abstaining and oversized reviews yield the original
  W1 bytes. Both requests must fit `len(wire) + wc.CAP[tag] + 1024 <= 32768`.
  The review covers one to ten cards without truncation.
- Only the first write request gains an `anchors` list and reading guidance.
  Keep the original triple and `writer_lineage26.BASELINE` for all downstream
  work. Native cards, paths, aliases, ordering, uncut excerpts, uses-first
  schema B, comparisons, completion and admission are unchanged.

## Review format

The closed reply has one `observations` array of up to 16 rows. An empty
array abstains. Every row has the following fields.

| Field | Selection |
| --- | --- |
| `card`, `result` | An existing U and an S on that exact path. When replay supplies original roles, only a result on that U qualifies. |
| `estimate` | The integer ID in `numbers[result]`. Entries read `id=value` in source order, restarting at 1 per S after filtering. Identical printed numbers have distinct IDs. |
| `endpoint`, `analysis`, `time`, `measure` | Short, case-sensitive source literals. Use an exact longer label to disambiguate a repeated one, or `""` when unsure. |
| `arms` | Zero, one or two literal labels in printed order. Use two only with an explicit comparison and its own measure. Use separate rows for absolute outcomes. |
| `need` | A short exact question phrase or `""`. This audit-only cue is discarded individually if invented. |

No rewritten result, clause, numeric string, interval, P value, direction or
inferred reference is requested. A useful partial row can keep all labels empty.

## What survives validation

**Mechanical checks** locate each selected occurrence at zero-based half-open
character offsets `at` in its native S. The audit retains the ID and literal
`estimate`. A `result_pointer` records the original card's replayed source
role. A `lead` has no such partition. Neither certifies a result. Titles and
sources known only as context have no IDs. A source that also serves as a
result elsewhere still cannot be selected on its context-only card.

Complete labeled CI and P expressions can follow a value across punctuation,
including a semicolon. Only contiguous syntax in the same excerpt enters
`adjacent`, with exact text and offsets in the audit. Intervening prose,
another value or a count breaks attachment. Statistic attribution stays unknown.

**Unverified co-location** is separate. A literal must be unique in the
structural window of its occurrence. A unique opening endpoint or an explicit
heading can provide shared cues. W1 receives nonlocal cues as `opening`
without an assigned role. An explicit ordered pair can span intervening
counts or displayed rates next to a separate effect. The original labels
remain in text order. They cannot establish pairing, a reference, a subgroup
or a direction. A report may contain several studies and reports may overlap.
Study identity, independence, bias and evidence quality remain unknown.

The audit lists `bindings` in native card, path and occurrence order, and
`invalid` issues by one-based reply row or field. Bad rows are isolated.
Duplicate nominations of the same S and ID are all withheld, even across
cards. An invalid envelope fails the entire review. An edited audit has
no effect on rendering.

## Limits and offline checks

The scanner handles signed point and middle-dot decimals, percentages,
inequalities and e-notation. It withholds recognizable sample counts, ratios
of counts, years, time points, units of dose, ranges, limits and tests.
Ambiguous comma notation, unsupported statistics, unlabeled counts, complex
lists, nonlocal definitions and qualitative outcomes can be missed or
misclassified. No lexical test establishes relevance, meaning or ownership
of a nearby label or statistic. W1 must check the original evidence and
consider unindexed results. Byte bounds cannot predict runtime or token use.

Run in the requested CPU-only offline environment from the checkout root.

```sh
python3 -B -S -m unittest research.writer_lineage26.test_lineage \
  research.observation_store26.test_store research.observation_store26.test_anchors
```

For a reproducible fictional check, use `state_for(SHARED)` and
`dict(observations=[shared(1), shared(2)])` from `test_anchors`. The two
identical values have offsets `[44,49)` and `[88,93)`. The wire SHA-256
digests below cover serialization only.

| Request | Bytes | SHA-256 |
| --- | ---: | --- |
| Review | 2941 | `a6e393a4fd8d63beed1f19943a3d7799bdbaa160785b65ec1cdfeb678f6496e4` |
| Baseline W1 | 3219 | `254fe4e8d6d4af821581c764cf945595a7d0533da01445f173387c91d7e8e0ad` |
| W1 with pointers | 4579 | `c4d2c5da1088ee1e02278ff3a118dc0a2000147e71b557f613b508276cd862a2` |
