# S60 · Study Map report qualifier

This opt-in helper prepares one new, **unverified** proposition before verification.
It never sends a request, changes a finding, adds a citation, sets a verdict, or
edits Writer output. The original guard and its rejection stand.

## Caller contract

Call `research.observation_store26.report_qualifier.prepare(node, row, spans, document)`
once for a selected, first-pass, question-conditioned Study Map finding.

- Supply the original native graph or successful study_map node, one exact
  finding (unique by value), and the full native span dictionary. Other reports
  may coexist in that dictionary. Only the map's source IDs are dereferenced.
- Supply the same report's document dictionary. Its year must be an integer
  or four ASCII digits without a leading zero. An explicit key and a populated
  pmid must agree with the map key. With no key the caller owns the join.
- Selection, mapper mode and history are absent from the graph. 00 owns those
  checks, the data, and deduplication across P/U and past attempts. Never pass a
  repair, flattened candidate, or previously verified output as the original.

## Decision and return

The helper replays `study_binding.graph` with local line numbers and requires
the same source IDs, identity, edges, registrations, and findings including
bindings. All map lines must resolve in one report with matching IDs, title or
abstract views, and nonempty text. It calls `study_binding.witness` on the original
row and requires exactly `["number"]`. The literal year must be absent even as
a substring of every result and attached context excerpt.

The only edit deletes the four publication-year digits and one following ASCII
space. For example, “In the 2073 Amber trial, relays passed 8 pulses.” becomes
“In the Amber trial, relays passed 8 pulses.” No whitespace normalization or
other substitution occurs. Metadata never supplies an observation time or
enters the evidence.

The edited row must independently yield an empty flag list and the same
ordered results and ordered attached context, including any automatic identity
line. A missing numeric condition or another unsupported measurement can share
the original number flag and still block the new proposal.

The return value is `(request, proposal, audit)`.

- On success the request is a detached copy of the exact four native arguments
  `study_binding.check_request({}, changed_text, result_spans, context_spans)`.
  The system, data, schema and limit remain unchanged. The native data puts
  context excerpts first. The proposal is `{'text': changed_text, 'spans': result_ids + context_ids}`.
- The ready audit has `status='ready'`, `reason='report_year'`, `year` (string),
  `offset` (zero-based Python character index), `original_sha256`, `changed_sha256`
  (lowercase hex over exact UTF-8 text), `result_ids` and `context_ids` (ordered
  lists). It contains no excerpts, proposal prose, or model response.
- Every refusal returns `(None, None, {'status': 'skipped', 'reason': code})`.
  Codes are `invalid_input`, `invalid_map`, `invalid_document`, `original_flags`,
  `unsafe_label`, `linked_year`, `edited_flags`, and `witness_drift`.

To reverse, first check the changed hash. Insert `audit['year'] + ' '` at
`audit['offset']` in the proposal text and check the original hash. Discarding
the alternative leaves the original map untouched.

## Limits

The grammar accepts “In the”, optionally followed by “split analysis of the”
or “subgroup analysis of the”, the year, an optional short title-case name or
three-name list with a serial comma, and “trial”, “study” or “report”. A short
alphabetic “of …” phrase can precede the comma and result. It deliberately
skips many valid variants, including acronym labels, unconventional punctuation,
and additional four-digit counts that could be years. It screens for temporal
and quantity terms, identifiers, anaphoric “same”, and multiple report labels.
These are conservative syntactic checks. A matching year alone cannot
distinguish every observation date or disambiguate every study name.

Graph replay checks consistency of the supplied inputs. Without an independent
snapshot it cannot detect coordinated replacement of a graph and its spans or
all same-ID text changes. The structural guard cannot prove attribution,
completeness of nonnumeric conditions, or semantic support. The caller must
verify the new proposition independently against the exact returned evidence
and discard it on uncertainty. No result from the original can transfer.

## Isolated synthetic test

From the checkout root with the offline CPU environment set, run

```sh
python3 -IBS - <<'PY'
import os,sys,types
sys.path.insert(0,os.getcwd())
sys.modules["tantivy"]=types.ModuleType("tantivy")
import unittest
unittest.main(module=None,argv=["unittest","-v","research.observation_store26.test_report_qualifier"])
PY
```
