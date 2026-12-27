# S49 · One earlier comparison lead at W1

`comparison_lead` is an in-memory transformation of an approved S47 Writer
request. It performs no I/O and has no runtime integration.

## Caller boundary

**00 must independently verify provenance before calling.** Check the exact
earlier text and both ordered paths against the frozen pre-W1 `scope_merge`,
`contrast_check` and selected original cards. Supply only that existing lead.
Do not generate, repair, reorder or choose a new proposal. Pass `None` when
there is no verified candidate. Retain the same frozen inputs for expansion.

The module receives the original Writer projection (`question`, `cards`,
`sources`), its roles, the approved `comparison_units` mapping as `units`,
and the SHA-256 hex digest of `wc.wire("write", *original)`. That digest
binds the original Writer bytes. It cannot authenticate the earlier events
or the incoming lead. The new digest covers the transmitted request, which
omits the lead paths.

## Preparation

`prepare(payload, roles, units, prior_writer_sha256, lead)` returns
`(request_or_None, audit)`. The only candidate shape is a plain dictionary
with exactly `text` and `paths`. An invented example follows.

```json
{"text":"Maple wove more strips than Cedar.","paths":[["S1","S3"],["S5","S6"]]}
```

1. Replay the original S47 survivors through `comparison_no_prose._replay`.
   Discard its ablated request. Regenerate the original with
   `comparison_units.prepare` and check its serialized SHA-256 again.
2. Require 24–650 printable characters with no surrounding whitespace.
   Reject internal S/U/P/M aliases and publication identifier markers.
   Each path must exactly equal a complete ordinary U card's `source_ids`.
   Multiple aliases of that path are allowed.
3. For each approved P, compare left to left and right to right. Each path
   must belong to the corresponding report, contain that side's result S
   and be an ordered subsequence of that side's full U path. Count matching
   P units once each. Require exactly one match.
4. Run `wc.issues` with the lead text and the two lead paths concatenated
   in order. An omitted source on the longer P path cannot supply a number.
   Joint number presence and text checks cannot establish attribution,
   meaning, comparability or factual support.
5. Add only `comparison_units[pid]["unverified_lead"] = lead["text"]` to a
   fresh body. Preserve all candidate prose, cards, sources, system text
   and schema. Check the complete new wire with `adapter._fits`.

A ready request is a Writer triple. Its audit contains `status="ready"`,
`unit`, `prior_writer_sha256`, `writer_sha256`, `prior_writer_bytes` and
`writer_bytes`. A refusal returns `None` and only a status (`no_lead`,
`invalid_input`, `pin_mismatch`, `no_match`, `ambiguous` or `writer_limit`).
Never send the control on refusal.

## Expansion

`expand(payload, roles, units, prior_writer_sha256, lead, draft)` repeats
preparation even for an ordinary U-only draft. It passes the original
replayed proposal to `comparison_units.expand`. The return is
`(native_draft, audit)` with the decoder's `selected` list added to the
ready audit. A P still expands to its two original U cards, retaining their
full citation paths. The Writer may select another P or only ordinary U
cards. Failed preparation or an invalid draft raises `ValueError`.

## Synthetic checks

The textile ledger tests enumerate two results and one context per report.
Each side has seven nonempty ordered subsets registered as ordinary paths.
Crossing the 49 path pairs with all 15 nonempty survivor sets gives 735
cases. An independent Cartesian-product check expects 272 unique matches,
108 ambiguous cases and 355 with no match.

The tests also cover one to four approved units, up to 20 matrix pairs,
overlapping reports, duplicate aliases, reversed order, malformed inputs,
pin drift, exact wire restoration, the byte limit and one byte over,
citation paths and all single and ordered double selections at four sizes.
All fixtures are invented. The checks establish structural behavior only.
