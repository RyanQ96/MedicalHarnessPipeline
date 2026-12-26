# S44 targeted estimate lookup

This optional step runs between `frame_access.apply` and the original first Writer
request (W1). It proposes links for gaps in accepted observations. Both functions
are pure. The caller handles decoding and any transport.

```python
from medharness import _writer_contract as wc
from research.observation_store26 import frame_access, frame_targets

def prepare_writer(payload, first_value, decoded_value_for, arm):
    # payload is the unchanged full_writer.project(state)[0].
    s44, first_audit = frame_access.apply(payload, first_value)
    frames = s44.get("result_frames")
    triple = frame_targets.request(payload, frames)
    value = None if triple is None else decoded_value_for(wc.wire("local", *triple))
    out, audit = frame_targets.apply(payload, frames, value)
    writer_bytes = wc.wire("write", wc.WRITE, out, wc.schema(payload, arm))
    return writer_bytes, first_audit, audit
```

Use the same snapshot throughout. Keep the original Writer order (A or B),
expansion, citation and verification rules. Keep both audits outside W1.
No new retrieval path, citation, card, evidence or S44 role is created.

## Input and offer

* Pass the native question, cards and sources. Each card must have a distinct
  U ID and a nonempty path of distinct known S aliases in one report. The
  module replays the retained literals through S44 locally and requires exact
  agreement with the supplied guide, 1–8 rows, roles and ordered `via` lists.
  This checks unique, unclipped source quotes and all alternative paths.
  A title may only supply a study field.
* `None` frames mean no S44 rows. Invalid projections, conflicting keys and
  existing `frame_targets` receive no offer and leave the input payload alone.
  With valid frames the baseline is a shallow copy adding `result_frames=frames`.
  A payload already carrying that same object is itself the baseline.
  All original values, including the entire frames object, stay shared.
* Only rows **without** an `estimate` key and with a usable menu are shown.
  `R2` always refers to the second original row, including when R1 is omitted.
  Each row has its exact `fields` (anchor and retained roles), anonymous
  `paths` (distinct sorted source sets, each independently sufficient) and
  `menu`. The body also carries the question and the full sources on those
  paths with only `record_id`, `title`, `year`, `view`, `section` and `text`.
  Card names, leads, extra metadata, answers and votes stay out of this pass.
* No menu means no request. The local wire keeps its 3,072 output tokens
  and W1 keeps 2,048. Both use the existing conservative check of wire bytes
  plus output cap plus 1,024 at most 32,768. Skip if even the smallest link
  cannot fit W1. Check the actual combined W1 again and fall back as a whole
  on overflow. Never truncate sources or drop original rows to make space.

## Selection and validation

For the invented excerpt `Yield 6% versus 8%.`, a response might be
`{"R1":"R1S1V1+2"}`. Every offered key is required exactly once. Its closed
string enum permits one listed ID, `abstain` (no relevant result), or
`uncertain` (any doubt about scope, membership, arms, direction or relevance).
Choose the explicit effect of the whole observation. A value on the same
line can belong to a different result. Never align lists or infer a reference.

1. V numbers are one-based ordinals from `_anchor_spans.occurrences` on the
   row's anchor S before filtering. Equal values at different offsets stay
   distinct. Each menu item shows the number with any recognized unit and
   its addresses. All offsets are zero-based half-open Unicode character
   ranges into the original `sources[s].text`. `at` is the scanner's number,
   `unit` covers a recognized suffix including its separating space and
   `adjacent` maps contiguous `ci` and/or `p` expressions to their own ranges.
   The response cannot supply text, offsets or independent statistics.
2. Require a letter in the anchor and reject a bare quantity. Use the existing
   clause boundaries, preserving punctuation inside an attached statistic. A comma, “and” or
   “or” after the last value before another anchor can also split results.
   Exclude clipped quantities, recognized time points and numbers overlapping
   retained estimate, time, study, statistic or uncertainty fields. Choices
   must include any catalogued number inside the anchor and owners of
   automatic statistics overlapped by this row's statistic or uncertainty.
3. Single occurrences are alternatives. An atomic pair requires consecutive
   eligible ordinals in print order and an explicit comparison connector
   (possibly with short printed labels or a retained arm literal), or
   “and” followed by the second value and “respectively”. Position conveys
   no arm assignment. IDs belong to one row and source in this request.
4. `apply` rebuilds the menu. A missing, extra, mistyped or unlisted decision
   invalidates the whole reply. Decode with duplicate JSON key rejection.
   If rows select the same (S, start, end), discard **all** affected links,
   including whole pairs. Keep independent decisions in original row order.

Only surviving links add `frame_targets = {guide, rows}` to the baseline.
Each entry contains `row`, anchor `s` and `effects` in printed order with only
the offsets above. The guide requires independent review of the full source.
If nothing survives, the baseline stays unchanged.

The audit counts `rows_in`, `missing`, `offered` and `choices` before capacity
rejection of the local wire. `abstained`, `uncertain` and `conflicts` count
rows in valid replies. `changed_rows`, `occurrences` and the detached address
`trace` describe only emitted links. `status` is `no_opportunity`, `invalid_input`,
`capacity`, `malformed`, `no_change` or `proposed`. No reply or excerpt is logged.

## Limits and CPU checks

The filters are lexical. They can miss nonlocal links, unfamiliar notation
and complex pairs, or leave plausible but unrelated choices. An in-menu
selection can still be wrong. Adjacency cannot verify statistic ownership,
study identity, arms or meaning. IDs are request-local and cannot authenticate
a stale reply from another snapshot. The size check cannot predict token use.

Run the invented machine examples from the worktree root under the offline
environment with

```sh
python3 -IBS -c 'import sys, unittest; sys.path.insert(0, "."); unittest.main(module=None)' \
  research.observation_store26.test_frame_targets
```
