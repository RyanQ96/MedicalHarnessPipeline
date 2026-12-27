# S56 condition recovery at the draft binding

This standalone experiment runs after authenticated S52 W1 and before plain explicit W2.
It offers a targeted evidence decision for each eligible passage. It preserves all draft
text, sentence order, original path prefixes, card bindings and later protocols. It performs
no I/O, retrieval, inference, completion or admission.

## Contract with 00

Pass the native projection, the ordered list of W1 card-ID lists, the expanded first draft,
the lowercase SHA-256 hex digest of the original explicit W2 wire, and the ordered options.
The digest must come from the authenticated upstream run. The bytes to pin are

```python
native = comparison_completion.request(payload["question"], payload["sources"], first, explicit=True)
prior_wire = wc.wire("write", *native)
```

Each option is an exact dict with `position` (one-based sentence number), `anchor` (the
certified result S-label on that sentence), and `source` (one native six-field object with
`record_id`, `title`, `year`, `view`, `section`, `text`). The report ID, title and year must
match the anchor in value and type. The new passage can be abstract or full text. S56
rejects title anchors, empty passages, duplicate offers for a position and any passage
already on its path. As a conservative alias check, within a report a literal text must
have one native representation and at most one original S-label. Repeated lines under
different sections or views in the same report can therefore cause abstention.

00 certifies W1, the upstream checks, physical addresses, result identity, eligibility,
candidate indices and exact passage splitting. It retains the mapping from each option
ordinal to the physical source offline. A matching projected object alone cannot prove
physical identity. Different physical sources with identical projections must be excluded
upstream.

```python
args = payload, uses, first, prior_complete_sha256, options
triple, offer = condition_recovery.prepare(*args)
# Only when ready, the caller serializes the single decision request.
wire = wc.wire("local", *triple)
# The caller obtains reply separately.
new_sources, new_first, audit = condition_recovery.apply(*args, reply)
```

The GPT stage is `local`. The native contract has no `judge` tag. The request shows only the
question, affected drafts, their own original excerpts and proposed text. Each checked
result is a one-based excerpt number within its position. Report numbers are local.
The response keys `M1` through `Mn` follow option order, including when positions are grouped
out of that order. Every schema row requires `decision` (add, skip or uncertain), `need`
and `support`. The two strings can be empty for abstentions.

- `prepare` replays the projection and exact expansion and checks the prechange wire,
  even with no options. It returns a detached triple for `ready`, or `None` for
  `no_options` or `invalid_input`. An invalid pin, option or oversized review invalidates
  the input. For no options, pass `reply=None` or bypass S56.
- `apply` rebuilds the offer. Invalid inputs and an unexpected reply with no options raise
  `ValueError`. Valid inputs produce detached sources and rows with status `changed` or
  `unchanged`. Replies may be UTF-8 bytes, JSON strings or exact decoded dicts. Use raw
  JSON or a duplicate-rejecting decoder. A dict cannot reveal keys lost during decoding.
  Malformed JSON, duplicate keys, missing or extra M keys, invalid decision structures and
  unexpected fields fail the whole reply closed with `invalid_reply`.
- A missing, mistyped or failed add proof rejects only that option. Skip and uncertain
  require no proof at application time and ignore redundant strings. For each applied
  option, use `actions[].index` (one-based option ordinal), `reason == "applied"` and
  `source_id` to reconcile the physical mapping. An exact existing source reuses its label.
  Fresh labels start at the original source count plus one, in order of successful choices,
  and are shared across positions only when explicitly selected there.
- Keep the inputs and option order fixed. Compare the offer's `frozen_sha256` and
  `review_sha256` with the rebuilt audit before using the result and bind the reply to
  the exact sent bytes. This stateless API cannot detect a swapped reply by itself. The
  prior W2 wire excludes options, card leads and unbound sources. The frozen digest covers
  the canonical JSON of payload, uses, first and options. Audits contain no raw proofs,
  response bodies or explanations. Proof offsets are zero-based half-open Python character
  ranges in the indicated question or draft and the proposed text.
- Run ordinary explicit W2 externally with `payload["question"], new_sources, new_first`.
  Keep downstream checks unchanged. New sources belong only to the selected draft paths.

## Limits and evidence

There are 1–10 W1 sentences, each using 1–2 distinct cards. One review covers 1–10 options.
The package review budget is 32,768 minus 3,072 reserved completion tokens and 1,024
overhead, allowing at most 28,672 serialized UTF-8 bytes as a conservative input check.
Nothing is truncated. The caller checks actual token budgets, finish status and W2 fit.

Need is at most 96 characters from the question or the target draft. Support is at most
160 characters from that option's text. Both must contain letters outside numeric literals.
A copy differing only in case, spacing or punctuation fails the distinctness check.
Matching itself is exact, including case and spacing. The first intact occurrence counts,
even after earlier partial matches. Token and quantity checks are lexical and conservative.
Only the judge assesses whether a condition is missing, relevant and correctly linked to
the exact result. Exact quotations cannot establish that meaning or rule out substitution.

The CPU tests in `test_condition_recovery.py` use fictional glider launches, a stubbed
`tantivy` import and hand-written replies. They exercise replay, request isolation, limits,
ambiguous aliases, malformed envelopes, independent proofs, Unicode boundaries, source reuse
and unchanged native W2 serialization. They establish no inference or downstream quality result.
