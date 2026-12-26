# Question-only demand map before W1

This opt-in V1 module connects question planning to answer generation. The
hypothesis is that separating requested results from study locators and
incidental detail before drafting helps the writer cover multiple comparisons
while keeping their scientific conditions. Retrieval, evidence selection,
verification, native W1 output and defaults are unchanged. This module prepares
requests only. Clinical replay and admission remain with 00.

## One independent question review

`offer(question)` returns an `adapter.Review` with the native local GPT
low-effort wire. The only inputs in its data are the complete unmodified
question and its ordered `id=text` menu. IDs start at 1. Word groups keep
internal decimal points, hyphens and apostrophes, and trailing percent or
per mille signs. Other punctuation and symbols get addresses too. Source
slices retain the original spelling and intervening whitespace. There is
no card, report inventory, topic or reference answer in this request.

Supply one decoded object. Every field is required and extra fields are
forbidden. The singleton `menu` enum binds positions to the exact question
using the first 16 hex digits of its UTF-8 SHA-256. The example below uses
the enum directly for the synthetic question “Compare gloss and tilt at day 7.”

```python
from research.observation_store26 import demand_map as dm

q = "Compare gloss and tilt at day 7."
review = dm.offer(q)
sent = review.wire
reply = dict(
    menu=review.schema["properties"]["menu"]["enum"][0],
    decision="map",
    shared=[dict(role="time", at=[6, 7])],
    units=[dict(target=[2, 2], cues=[]), dict(target=[4, 4], cues=[])],
)
audit = dm.validate(q, sent, reply)
assert audit["plan"]["shared"]["time"] == [[6, 7, "day 7"]]
```

For plumbing tests only, `test_demand_map.neutral_reply(q)` supplies a valid
dummy reply for any offered question. It points to the first alphanumeric
group regardless of meaning and returns `None` when unavailable. Keep this
helper out of actual planning and fallback.

- Use `decision="unknown"` with both arrays empty when unsure. For a map,
  use 1–8 result units. Each `target` is an outcome or requested analysis.
  Each cue has a closed `role` and an `at` address. Both address forms use
  inclusive integer pairs of up to 16 positions with some alphanumeric text.
- Share conditions globally or repeat them in a subset of units. A repeated
  target can have different populations, comparisons, times, studies or analyses.
  Preserve question order within comparison phrases. No arm assignment follows.
  Group requests for statistics, uncertainty and significance about one result
  in that unit. Include at most 16 cues per array and 40 in all.
- `identity` locates a study. `background` is incidental. `across` marks a
  request for cross-report interpretation. All roles describe question wording.
  Omitted roles remain unspecified. The writer still needs evidence for every
  claim and must preserve essential conditions even if absent from the question.
- The caller checks completion and rejects duplicate JSON keys before decoding
  (e.g. `json.loads(text, object_pairs_hook=full_writer._unique)`). Keep the
  original sent bytes. Pass no reply on transport or decoding failure.

## Validation and writer behavior

`validate(question, sent, reply)` rebuilds the offer and compares bytes. A
stale menu, shape error, overlapping spans within a unit including shared
cues, conflicting roles at one position, or duplicate result invalidates
the entire map. Reordering cues, splitting adjacent same-role spans or adding
background or statistical detail cannot distinguish otherwise identical
units. The returned dict has `status`, `reason` and `plan`. A `no_op` has a
null plan. A `proposed` plan groups exact `[first,last,excerpt]` triples
by role in `shared` and `units`. It contains no model-authored prose.

`dm.render(state, native, selection_wire, selection, sent, reply)` first calls
`choices.render` with the first four arguments. It retains that exact S24e.1
request, including any anchors, or its absence. It revalidates the question
reply independently from the W1 question. A valid map adds only
`data["demand"]` and a fixed system suffix. The original schema, U paths,
sources, cards and all native rules remain intact. No menu reaches W1.
The map can apply even when there are no numeric anchors.

Both wires use the existing limit of 32,768 bytes including the respective
output allowance and 1,024 reserve. Questions over 8,192 characters or 256
groups, unusable questions and oversized local requests get no offer.
Abstention, invalid plans and oversized augmented requests return the original
W1 bytes without truncation. A proposed audit alone cannot predict W1 fit.
Check for `demand` on the actual returned request.

## Synthetic checks and limits

From the pinned worktree root, run the CPU controls with

```sh
python3 -B -S -m unittest research.observation_store26.test_demand_map research.observation_store26.test_choices
```

All 16 demand controls and 12 S24e.1 controls passed on base
`4f07a091e7942c3dee72cb08bbe78c7e2add94cb` with the three local additions.
The two-report `Writer.setUp` fixture with `_shared_reply()` produced these
serialized request sizes and SHA-256 digests.

| Request | Bytes | SHA-256 |
| --- | ---: | --- |
| Question review | 3516 | `2ff03a3f6bbcf14863597cfa0a027ba2eb0eace45ebadee48d5b915c0ed0253a` |
| Original W1 | 4454 | `6179bafd3c938857ae086c79eda5ace07e9d46500e3896cb1c4ca9a0d7ba1b6e` |
| W1 with demand | 5628 | `f09504c2d18d395397a2f08cf1ff4a38dc2f1123bec182ac0e267134b0e2fa64` |

These checks exercise hand-built replies, byte parity and budget boundaries.
A legal interval can still misclassify a year, miss a qualifier or point at
adversarial text. The system treats all excerpts as untrusted data. Structural
checks cannot establish intent, resolve co-reference, prove comparability
or guarantee prompt-injection resistance. Overlapping or implicit requests
may require abstention. No inference, clinical replay or quality measurement
was performed.
