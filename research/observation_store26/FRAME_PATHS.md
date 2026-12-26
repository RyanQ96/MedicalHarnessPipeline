# S44 result frames on existing paths

This is an opt-in repair to the reader before W1. Use the original payload from
`medharness.full_writer.project(state)[0]` for both calls. `result_frame.py` stays
the S43 control. The module has no I/O and makes no inference calls.

```python
from medharness import _writer_contract as wc
from research.observation_store26 import frame_paths as rf

instruction, body, schema = rf.request(payload)
wire = wc.wire("local", instruction, body, schema)
# The bridge supplies the decoded reader object as value.
new_payload, audit = rf.apply(payload, value)
```

## Reader contract

The wire specifies one GPT reader, low reasoning effort and 3,072 output tokens.
Only the question and the original projected sources are visible. The control's
source fields, aliases, text and ordering are preserved. Card IDs, paths, card
text, answers and extra metadata are excluded. The question guides selection,
including contrary and null observations. It supplies no evidence.

The closed schema allows up to eight rows. Each row names a single observation
through an `anchor` and a possibly empty `fields` array using the control's roles.
A synthetic reply might be

```json
{"rows":[{"anchor":{"s":"S3","q":"output stayed flat"},"fields":[{"role":"time","s":"S3","q":"At noon"}]}]}
```

## From literal spans to one path

1. Reject the entire response on malformed structure, including an extra `u`.
   Locate each quote in its named `sources[s].text` before choosing a path.
   Require one exact occurrence, counting overlaps, with 1–128 Unicode code
   points and some nonblank text. Only `study` may use a title, and the reader
   must identify an explicit study there. An invalid anchor loses the row.
2. Check both edges of the unique quote against the original numeric tokens.
   For instance, `18.9` cannot stand for part of `18.92`. Multiple raw occurrences
   remain ambiguous even if only one passes the boundary check. Never expand,
   normalize, round, relocate or replace a quote. Drop invalid optional fields
   independently and all copies of a duplicate role. If intervention and
   comparator use the same source span, omit both. Comparator and reference
   may share a span.
3. Consider only original, single-report paths containing the anchor source.
   Ignore paths with missing sources or mixed record IDs. Restrict to paths
   covering **all** remaining field sources when possible. Otherwise reconsider
   every anchor-compatible path and keep only fields present on every one.
   A field unique to a favored branch cannot break a tie.
4. Require an existing source set contained in all candidates. Their intersection
   identifies the only possible such set. Without an original path equal to it,
   reject the row, even when one incomparable path has fewer sources. Never
   synthesize the intersection or union. For equal sets, use the first U in
   original card order, regardless of the order of sources on that card.
   Alias equality for linkage establishes no observation identity or independence.

For example, paths `{S3, S1}` and `{S3, S2}` both contain an S3 anchor. A valid
S1 field alone selects the first path. Fields from both S1 and S2 leave no
common path. With an additional `{S3}` path, only S3 witnesses survive on it.
Without it, the row is rejected. Repeated observations remain separate rows.

## Output and audit

When no rows survive, `apply` returns the identical payload object. Otherwise
it adds only `result_frames = {guide, rows}` to a shallow copy. The guide is
unchanged. Each row has `u`, `anchor` and any retained roles as `[S, literal]`
pairs. Original input objects remain untouched. Keep the audit outside W1.
No Writer, source access or verification logic changes.

The audit preserves `malformed`, `rows_in`, `rows_out`, `fields_in`, `fields_out`,
`row_rejections`, `field_rejections` and `trace`. For a structurally valid reply,
each zero-based trace entry has `index` and either `rejected` or `u`, `spans`
and `omitted`. Each `(S, start, end)` span indexes the original text with an
exclusive end. Optional fields count separately from anchors. `fallback_rows`
counts attempts where no anchor path covers every valid field, including
subsequent rejections. `alias_ties` counts rows resolved using the first of
multiple aliases for the chosen set.

## Limits and offline checks

A source path and a unique phrase establish an address only. Several events can
share a line. Scope, time, study identity, negation, arm assignment and whether a
number describes that observation still require semantic review against the full
excerpts. Boundary protection is lexical. It covers signs, decimals, grouped
digits, percentages, attached units and common separated symbols. It can reject
ambiguous punctuation or miss unfamiliar unit conventions and mathematical
notation. Conservative fallback can lose correct fields or whole rows.

The tests use invented nonclinical excerpts, including the S43 clipping regression,
a positive W1 comparison and 4,096 combinations of path families, field subsets
and card order. They measure neither reader quality nor end-to-end performance.
Run from the repository root with

```sh
python3 -IBS -c 'import sys, unittest; sys.path.insert(0, "."); unittest.main(module=None)' \
  research.observation_store26.test_frame_paths research.observation_store26.test_result_frame
```
