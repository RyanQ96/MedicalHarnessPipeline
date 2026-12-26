# S24 · Observation proposals before W1

This optional adapter prepares **one review per question** between the original
`full_writer.project` and the first Writer request. It has no backend, model,
persistence or delivery path. Importing it does not enable a pipeline change.
Use an original pre-W1 state with its event prefix. Do not pass a delivered
state, a draft, uses, a reference or a later Writer summary.

## API

```python
from medharness import full_writer
from research.observation_store26 import offer, render, validate

native = full_writer.project(state)
request = offer(state, native)
w1 = render(state, native)                     # unchanged baseline, or None
if request is not None:
    sent = request.wire                        # retain these exact bytes
    # The caller supplies one decoded JSON value in reply.
    audit = validate(state, native, sent, reply)
    w1 = render(state, native, sent, reply)     # revalidates, never trusts an audit
```

- `offer` returns `Review(system, data, schema)` or `None`. Its wire is
  `wc.wire("local", *request)` with native GPT, seed 0 and cap 3072. The caller
  owns transport, finish and usage checks and duplicate-key rejection before
  decoding. A transport failure can use the unchanged baseline.
- `validate` rebuilds the projection and request. Supply bytes in `sent` and
  the decoded reply object, without a transport envelope. A stale request,
  malformed shape, invented key or invalid need table invalidates the reply.
  Within a well-formed reply, failed bindings are isolated. No rejected field
  is silently replaced by a different value.
- `render` returns a detached native `writer_lineage26.Request` with
  `.system`, `.data`, `.schema` and `.wire`. Only a changed W1 receives
  `proposals` and verification guidance. It preserves the exact original cards,
  text, source paths, source aliases, U order and uses-first schema B.
  Missing, abstaining, invalid, expired or oversized reviews leave W1 bytes
  unchanged. An invalid native triple, a Writer event or no original single-report
  card means no request. Keep the pre-W1 snapshot fixed through render.
- Use only the prepared W1 request at the existing write boundary. Keep the
  original native triple and `writer_lineage26.BASELINE` for the rest of
  `full_writer` (`uses_first`, `preserve_explicit`, `relation_completion`,
  outcome map off). Native duplicate-use handling, expansion, completion,
  static checks and local/global admission remain untouched. No new sources,
  paths, checked findings or citation IDs are created.

## What the review can propose

The adapter uses `writer_lineage26.project(state, native=native)` to compare
the entire triple and replay original source roles. Each review report groups
only W1-visible excerpts with their original record ID, title and year. Titles
are metadata. An original card is always a fallible lead. With direct proof,
the result/context partition applies **only on that card**. Without it, the
original non-title path remains a lead. No map-only finding, unselected source,
check reason or private document field is sent.

The closed schema in `request.schema` requires two arrays.

1. `needs` has up to eight entries. Each has an exact question `endpoint` and
   a list of requested `conditions`. Reuse its one-based index for that question
   endpoint across arms and reports. These phrases describe the request and
   cannot substantiate any result field.
2. `observations` has up to sixteen rows. Each chooses `need`, `card`, `result`
   and `kind` (`arm`, `single` or `contrast`). Supply a short, verbatim
   `clause`, or `""` for the whole short, unambiguous excerpt. Copy the source
   `endpoint`, `estimate` and applicable `study`, `population`, `analysis`,
   `time`, `arm`, `reference`, `measure` and `uncertainty`. Use `""` for
   unknown optional literals and `[]` for no context. Abstain with empty
   observations. A separate `context` cue gives `source`, `role` and `quote`
   on this same card for a missing definition. It must repeat the known scope
   labels and remains a pointer for verification, leaving the field missing.

For the fictional line **sparkle: Dawn 14%; Dusk 14%.**, an arm proposal can
use `Dawn 14%` and another can use `Dusk 14%` on the same U and S. Both use
the literal source heading `sparkle` and the same requested endpoint. The
two occurrences have different offsets. Neither yields a calculated effect.
An inseparable contrast needs a directly printed ordered pair such as
`Dawn versus Dusk` and its own effect, including a measure for numeric effects.
Never supply the opposite orientation.

The audit separates `bindings`, `missing` and `invalid`. Missing need numbers
and missing fields by binding position are one-based. Invalid row numbers
refer to the reply order. Proposals are sorted by native card, source path
and estimate position. `window` and `at` are half-open character offsets in
the result for the clause and estimate. Context offsets index their own
source. Conflicting or duplicate estimates at overlapping offsets on one
source are withheld together. Multiple distinct values on the same source
remain eligible. Status `proposed` means **unverified**. A report can cover
many studies, and reports can overlap. Independence, bias and appraisal
remain unknown.

## Bounds and limitations

The adapter handles one to ten original W1 cards. It checks each serialized
review and augmented W1 with `len(wire) + wc.CAP[tag] + 1024 <= 32768`.
It skips a review if the original W1 already exceeds that bound. If proposals
would overflow W1, the audit reports `writer_budget` and the original request
is preserved. There is no source truncation. This conservative byte check
cannot predict decoding length, token usage or physical runtime.

Structural checks locate exact text, protected numeric boundaries, unique
clauses, ordered labels and adjacent uncertainty. They can miss legitimate
results with complex lists, implicit comparisons, nonlocal definitions,
unusual units or overlapping role phrases. Even a perfect literal match
can name the wrong concept or scope. Question fit, study attribution,
direction, causal interpretation and semantic support still require
independent verification. The adapter cannot authenticate the original
snapshot or detect a semantically wrong but structurally valid reply.

## Fictional CPU tests

Run from the checkout root with the requested offline environment.

```sh
umask 077
export CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES=''
export GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL='' HF_HUB_OFFLINE=1
python3 -B -S -m unittest -v research.observation_store26.test_store
```

The tests use fictional loom reports and replay synthetic original checks.
Under `-S` the test module supplies an empty import placeholder for the unused
Tantivy index dependency. It cannot search. No question set, external data,
model, service or GPU is needed. Full-prefix and physical validation are
outside this component.
