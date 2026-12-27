# S61 · Publication year attribution before Study Check

`research.observation_store26.role_adjudication` prepares two separate decisions.
The first classifies a year in the original Study Map finding. Only one classification
can produce a proposal for ordinary independent Study Check. The module performs
no I/O, sends no requests, records no verdict and leaves the native path unchanged.

## Caller contract

00 supplies the native first-pass, selected Study Map node, its unique original
finding, the span dictionary and the document joined to that map. 00 must establish
that the result has no existing path in the pre-review candidate pool. Keep the
original intact. Exclude retries, flattened candidates and other passes.

00 owns local authenticity, selection, joins, history, all checks and wire
deduplication. Pin the inputs and the exact request for each reply. Discard errors,
truncation, malformed wire data, stale replies and mismatches. Rebuild and compare
the prepared request and audit before using a reply if the inputs could have
changed. The fixed classification has no per-request token. Recomputing eligibility
cannot bind a reply to a previous request or detect a coordinated substitution of
otherwise valid inputs. The two text hashes do not cover evidence.

## API

1. `prepare(node, row, spans, document) -> (role_request, audit)` returns either
   `None` in the request slot or a four-tuple `(system, data, schema, 768)` for
   `study_binding.ask`. The data dictionary contains `original`, `alternative`,
   `metadata` with only integer `publication_year`, and separate `results` and
   `contexts` lists of verbatim excerpts in witness order. It contains no question,
   prior decisions, source IDs, other rows or expected answer.
2. `apply(node, row, spans, document, reply) -> (native_request, proposal, audit)`
   rebuilds the alternative from the original inputs and validates the decoded
   classification object. Both leading slots are `None` on any refusal. On a
   positive decision the request is a detached copy of exactly
   `study_binding.check_request({}, changed, results, contexts)`, including the
   ordinary system, dictionary, schema and 1536-token limit. The proposal is
   `dict(text=changed, spans=result_ids + context_ids)`. The native request
   orders context before results. Keep the proposal path in result-first order.
3. 00 must independently verify that exact proposal against that exact evidence
   and enforce the usual downstream checks. A role decision grants no support.
   Discard the proposal on failure or uncertainty. Neither output changes the
   original guard outcome.

## Eligibility and edit

Both entry points reuse S60 `_original`, `_year` and `_ambiguous`. The graph must
round-trip with the same bindings. The document year must be an integer from
1000 through 9999 or its exact four ASCII digits. An explicit key and populated
pmid must agree with the map key. The native original witness must return
exactly `["number"]`.

The only edit removes a single standalone occurrence of those four digits plus
one following ASCII space. The immutable internal plan holds strings, an offset
and ordered ID tuples. For example, “According to the 2073 publication on Jasper”
becomes “According to the publication on Jasper”. All other characters survive
unchanged. No lead, report noun, place, analysis or study name can authorize it.

Local vetoes cover token boundaries, numeric or identifier adjacency, calendar,
duration, range and quantity cues. The year must be absent even inside a code in
linked evidence. Other possible dates block preparation. The only exception in
linked evidence is a sentence-initial count with a count noun, optionally after
an uppercase section label, and at least two explicit parenthesized n counts
in that sentence whose sum exactly matches it. All other four-digit tokens
and any literal occurrence of the publication year still block. This check
neither edits evidence nor licenses using those counts as outcome denominators.
It conservatively excludes other four-digit counts and uncommon formatting. Lexical
checks cannot identify every count, time or study name in prose. Ambiguous
readings that reach classification require abstention.

The native edited witness must be flag-free with identical ordered result and
context spans, including automatic identity attachments. Missing support for
another number can share the original flag and still veto this alternative.

## Closed role schema

```json
{
  "type": "object",
  "properties": {
    "role": {
      "type": "string",
      "enum": ["publication_label", "observation_time", "study_identifier", "measurement", "uncertain"]
    },
    "context_preserved": {"type": "boolean"},
    "source_consistent": {"type": "boolean"}
  },
  "required": ["role", "context_preserved", "source_consistent"],
  "additionalProperties": false
}
```

Only `{"role":"publication_label","context_preserved":true,"source_consistent":true}`
can produce a check. Use exact JSON types. No integer substitutes, generated text
or extra fields are allowed. A pure citation must lose no scientific or identifying
context and the linked excerpts must independently tie the same result to the
same study and analysis. Changes in timing, population, arms or any other scope,
source conflict, uncertain identity and metadata-only claims preclude a positive
decision.

## Audit states

| Status | Reason |
| --- | --- |
| `skipped` | `invalid_input`, `invalid_map`, `invalid_document`, `original_flags`, `unsafe_year`, `ambiguous_source`, `linked_year`, `conflicting_year`, `edited_flags`, `witness_drift` |
| `role_ready` | `year_candidate` |
| `abstained` | `invalid_reply`, `observation_time`, `study_identifier`, `measurement`, `uncertain`, `context_unconfirmed`, `source_unconfirmed` |
| `check_ready` | `publication_label` |

Skipped inputs return only `status` and `reason`. Every complete plan also returns
`year` as a string, zero-based Python character `offset`, `original_sha256`,
`changed_sha256` (lowercase hex over exact UTF-8), `result_ids` and `context_ids`.
To reverse, verify the changed hash, insert `year + " "` at `offset` and verify
the original hash. Audits contain no prose or raw replies.

## Synthetic regression

From the checkout root in the isolated offline CPU environment, run the two
fictional switch suites. Replies are supplied by tests. These exercise routing
and invariants only and provide no estimate of classifier accuracy or reach.

```sh
python3 -IBS - <<'PY'
import os, sys, types, unittest
sys.path.insert(0, os.getcwd())
sys.modules["tantivy"] = types.ModuleType("tantivy")
unittest.main(module=None, argv=["unittest", "-v",
    "research.observation_store26.test_role_adjudication",
    "research.observation_store26.test_report_qualifier"])
PY
```
