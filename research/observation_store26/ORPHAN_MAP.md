# S32 targeted Study Map

S32 operates between the original S24e.1 observation choices and the first Writer
request (W1). It can add optional citation paths for **one** already-read report
absent from the native Writer sources. It makes no model calls, changes no state and
performs no faithfulness checks. It uses neither the S30 nor the S31 menu.

## Inputs and replay

- `state` is the original pre-W1 snapshot. `native` is its exact
  `full_writer.project(state)` tuple, including alias order and excluded positions.
- The caller nominates one report and supplies `leads`, a nonempty list of
  distinct permanent result span IDs such as `["tile#a3", "tile#a7"]`. The
  caller's source-only result-memory gate owns prior read eligibility and
  offset checks. S32 does not reconstruct that history from the snapshot.
- `observation_wire` is the exact bytes of `choices.offer(state, native).wire`.
  `selection` is its original decoded response. S32 checks the sent bytes,
  closed schema and `choices.validate`, including row errors. A clean all-skip
  or uncertain response can still be used. Missing menus and partial failures
  cannot activate S32.

`offer(state, native, leads)` returns a detached `(system, data, schema)` tuple
or `None`. The only extra request is `wc.wire("local", *offer_tuple)`. Preserve
these bytes as `sent`. The caller controls dispatch and pairs each decoded
response with its actual request, rejecting unfinished responses and duplicate
JSON keys during decoding. Replay cannot authenticate a different schema-valid
reply substituted for the original one.

`prepare(state, native, leads, observation_wire, selection, sent, reply)`
returns `Projection(native, request, audit)`. Its `request` is a
`writer_lineage26.adapter.Request` with the actual W1 bytes in `.wire`.
When there is no offer, pass `None` for both `sent` and `reply`.

## One report, explicit paths

The map contains the original question for navigation, report metadata,
candidate IDs and all held abstract lines of that report in abstract order.
It checks the document key and PMID, rejects represented reports (including a
shared PMCID), and verifies held IDs, views, section and exact texts against the
native abstract split. The split only checks provenance and order. No title
span, full text or unheld sentence enters the window. Within this record,
`a7` means the original `#a7` address even when earlier lines are missing.
Gaps are preserved. The lead list retains the caller's order for replay.

This fictional reply selects the second of the two nominated leads.

```json
{"results":[{"lead":"a7","context":[{"line":"a0","role":"identity"},{"line":"a2","role":"population"}]}]}
```

Use `{"results":[]}` to abstain. A self-contained lead can use `"context":[]`.
Each context entry has one role from `identity`, `population`, `arms`, `endpoint`,
`analysis`, `time`. The model chooses the minimum necessary lines for each
requested direct result. A different lead can supply context. A shared line
must be selected explicitly on each applicable path. Repeated leads, self-links,
duplicate addresses within a card, foreign IDs and extra fields invalidate the
entire reply. Role assignments stay in the audit. Only the excerpts reach W1.

## Projection and fallback

On `proposed / unverified`, `audit["cards"]` identifies each new U, permanent
lead and context addresses with roles. The returned native copy appends one U
per selected lead and one S per distinct selected address, both in abstract order.
The card text is the whole verbatim result. Its path starts with the result and
continues with its selected context in abstract order. Existing paths, aliases,
excluded positions and numeric anchors stay fixed. W1 keeps the old request
content, adds a short instruction for those cards, and uses `wc.schema(payload, "B")`
for the expanded vocabulary. Use the returned payload for `full_writer.expand`
and its paired aliases to resolve citations. Re-projecting the state would lose
the proposed cards. W1 can still cite just the pre-existing cards.

A `no_op` returns the original native tuple and the byte-exact result of
`choices.render(state, native, observation_wire, selection)` for the supplied
inputs, including its own fallback behavior. No new card survives a rejection.

| Audit reason | Trigger |
| --- | --- |
| `no_observation_menu`, `stale_observation`, `invalid_selection` | Missing, mismatched or invalid S24e.1 inputs |
| `no_menu`, `invalid_input`, `already_represented` | Empty nomination, invalid provenance or existing report |
| `window_too_large`, `review_budget`, `writer_budget` | Over 24 held abstract lines or a complete request exceeds the budget |
| `stale_offer`, `invalid_reply`, `abstain` | S32 bytes differ or are missing, selection failed validation, or the result list is empty |

Both requests use the store's budget check
`len(wire) + wc.CAP[tag] + 1024 <= 32768`. No window or selection is truncated.
If the original snapshot cannot render a W1 control at all, `prepare` raises
`ValueError`.

The checks establish addresses and structure only. Relevance, minimality, study
identity, applicability of conditions, independence and support remain unverified.
The existing Writer and verification path retain their usual responsibilities.

## CPU unit tests

```sh
CUDA_VISIBLE_DEVICES= HIP_VISIBLE_DEVICES= ROCR_VISIBLE_DEVICES= GIT_ALLOW_PROTOCOL= GIT_NO_LAZY_FETCH=1 \
  python3 -BS -m unittest research.observation_store26.test_orphan_map
```
