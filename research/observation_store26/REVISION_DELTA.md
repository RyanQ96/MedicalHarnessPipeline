# S53 · Review of numeric additions during revision

This optional research step sits between plain B explicit completion and native admission.
It builds at most one structured review for a question. It has no backend, storage, runner,
or production hook. The caller certifies the frozen inputs came from the plain explicit
path with no relation handling.

## Interface

```python
from research.observation_store26 import revision_delta

request, audit = revision_delta.prepare(payload, uses, first, revised, prior_complete_sha256)
new_rows, audit = revision_delta.apply(payload, uses, first, revised, prior_complete_sha256, reply)
```

- `payload` is the exact public `{question, cards, sources}` from `full_writer.project`.
  The module checks the full contiguous S inventory, U order, single-report card paths,
  excerpt fields and consistent report metadata, including unused cards.
- `uses` is a list of one to ten ordered lists of one or two distinct U strings each.
  The caller supplies normalized lists. Duplicate IDs fail validation.
- `first` (W1) and `revised` (W2) are equally sized lists of `{text, source_ids}` from
  `full_writer.expand` and `comparison_completion.apply`. Every row in both must match
  native expansion of its uses exactly, including the order after removing overlapping S IDs.
- `prior_complete_sha256` is the lowercase hex SHA-256 of the original request bytes
  reproduced by the following expression.

```python
wc.wire("write", *comparison_completion.request(
    payload["question"], payload["sources"], first, explicit=True))
```

The pin binds the question, W1 prose and ordered excerpt contents, including metadata.
It cannot authenticate W2, the original U choices, S labels, card prose, unseen sources,
or the identity of two positions with indistinguishable paths. The caller authenticates
lineage, binds the exact inputs and reply to the sent request, checks duplicate JSON keys
before decoding, and owns wire limits, cost and transport.

## Review and reply

A position qualifies exactly when `wc.numbers(W2) - wc.numbers(W1)` is nonempty,
`wc.issues` on W1 is empty, and W2 has no flags or only `unlocated_number`. All kinds of
digit groups count. The request is a detached `(system, data, schema)` triple. Only the
caller sends `wc.wire("local", *request)`. Internal serialization measures bytes and hashes.
The data contains the question for relevance and only qualifying positions with their raw
texts, sorted added groups as locators, and exact local excerpts in path order.

The decoded reply is a closed object keyed by the original one-based `sentenceN` keys.
For example, a review of only positions 2 and 7 could return the following object.

```json
{
  "sentence7": {"decision": "uncertain", "text": ""},
  "sentence2": {"decision": "restore_draft", "text": ""}
}
```

| Decision | Required text | Candidate |
| --- | --- | --- |
| `keep_revision` | Empty string | Exact W2 |
| `uncertain` | Empty string | Exact W2 |
| `restore_draft` | Empty string | Exact W1, including all original numbers and whitespace |
| `repair` | One new sentence | Supplied text if accepted, otherwise exact W2 |

The reviewer checks both versions independently. Restore requires a fully supported
standalone draft with no necessary correction lost. Repair is for a minimal correction
when both versions are defective. The schema omits rationale and optional defect labels.

Repairs must be printable after NFKC normalization, trimmed, at most 650 characters, end
in a period, contain a letter and pass conservative punctuation and identifier checks.
Internal periods are limited to decimal points and `vs.`. This can reject valid abbreviations.
Copy checks fold case, Unicode compatibility forms and whitespace. A separate guard blocks
source and card markers and newly introduced alphanumeric names with letter-adjacent digits
that the native parser can skip. A repair must pass `wc.issues` on the fixed path and
satisfy `numbers(W1) ⊆ numbers(repair) ⊆ numbers(W1) ∪ numbers(W2)` using `wc.numbers`.
A number found only in the source still fails. No reply can supply or edit a source path.

## Failure and audit

`prepare` returns `None` with status `invalid_input` or `pin_mismatch` on failure.
For valid inputs with no triggers it returns `None` with `no_triggers`. Only in that case
does `apply(..., None)` return a fresh copy of W2. A reviewable request has status `ready`.
`apply` repeats validation and raises `ValueError` for invalid inputs or a malformed outer
reply, including missing or extra positions. A malformed individual decision or failed
repair rejects only that position. Other valid decisions still apply in original order.

Each successful replay yields fresh, text-free audit data. It records row count, one-based
`triggered`, `changed` and `rejected` indices, actions with fixed rejection codes, byte counts
and request digests where applicable. `frozen_sha256` hashes UTF-8
`wc.line([payload, uses, first, revised])` for caller comparison. After a review, status is
`changed` or `unchanged`. The module retains no prior audit or reply.

**All outputs are pre-admission candidates.** Numeric checks compare lexical sets.
They cannot verify multiplicity, sign, units, role, arm direction, denominator, time,
uncertainty, or support. Embedded identifiers and scientific notation can escape group
matching. A swap of red and blue glider distances passes with the same groups. A restore
can revive a draft mistake. A retained W2 may still have static flags. The caller must
run the full native static, Local and Whole sequence on the resulting rows after any change,
then perform its downstream checks. Never reuse prior admission decisions for changed rows.

The sibling unit tests use fictional gliders, native builders and scripted replies only.
They include harmful edits that pass, sparse and reordered keys, pin drift, Unicode,
local rejection, and unchanged native admission request bytes on a no-op.
