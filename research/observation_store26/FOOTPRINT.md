# S26 claim footprint

This optional experiment sits after fixed W2 expansion and before the original static,
Local and Whole checks. A sentence about several studies can cite just one report
even when other sentences already give each result. The experiment asks once whether
that sentence can safely be left out. It never requests a rewrite, appends evidence,
edits the draft in place, calls a backend or changes delivery.

## Offline example

Run from the checkout root with `python3 -B -S`. These are fictional loom inputs
and hand-authored replies. The test fixture provides the unused index import under
`-S`. There is no retrieval.

```python
from research.observation_store26.test_footprint import case, positive
from research.observation_store26 import footprint

args = case()
state, native, uses, rows = args
request = footprint.offer(*args)
assert request is not None
sent = request.wire
reply = positive(args)
audit = footprint.validate(*args, sent, reply)
assert audit["status"] == "proposed" and audit["withheld"] == [4]
assert audit["eligible"] == [1, 2, 3] and audit["rows"] == rows[:3]

reply["proposal"] = []
keep = footprint.validate(*args, sent, reply)
assert keep["status"] == "no_op" and keep["rows"] == rows
assert not keep["withheld"]
assert footprint.validate(*args, b"stale", positive(args))["rows"] == rows
```

Supply the original verified pre-W1 B0.2 state, the exact `full_writer.project(state)`
triple, ordered lists of native U IDs after any native duplicate collapse, and
the parallel W2 `{text, source_ids}` rows. Keep the snapshot fixed throughout.
No W1 or W2 response objects, verifier flags, decisions, reasons or external targets
belong in the request. Internal replay checks the original card provenance.
Only the question, draft, positions, paths and uncut cited source objects go on
the data wire. Registration anchors outside those excerpts stay private.

`offer` returns `None` or an `adapter.Review` for a single GPT low Local request.
The baseline Writer and review must each fit the adapter's conservative budget
of wire bytes plus the corresponding completion cap and 1,024 reserve within 32,768.
Never truncate to fit. The caller owns actual token, finish, duplicate-key and
transport checks. Pass the exact bytes sent and the decoded JSON reply. On no
offer or failed transport skip review, with no retry or admission implied.

`validate` rebuilds the request. Invalid, stale and abstaining reviews leave
`rows` unchanged. Treat that input reference as read-only. A proposal returns a
detached copy of the draft minus exactly one position. `withheld` and `eligible`
use original one-based positions. The latter lists remaining positions eligible
for review when the wire matches. It grants no permission to deliver. Static
errors stay in `rows` for native rejection. Never compress the input by filtering
for review eligibility. A skipped row that would pass static despite an unverified
binding blocks a proposal.

For a valid fresh W2 candidate, submit the entire proposed draft (or the unchanged
draft on abstention) to the original static → Local → Whole flow, with the original
sources and question. Translate new indices back through the ordered original
positions excluding `withheld`. Keep original admission and export checks. If a
witness is lost, the premise for this proposal no longer holds. Do not count that
as a successful omission. Never use this API to retry previously failed rows, to
restore a rejected draft on residual failure, or to select between verifier outcomes.
Invalid upstream inputs remain invalid. This module provides no runtime fallback.

## Checks and limits

* Keep the native ten-position cap. At least three reviewable positions and two
  usable reports are necessary. A static failure leaves a gap in the vote list.
  Its text remains visible for reference resolution only. Verify each expansion
  in original order. Only the exact ordered suffix from a replayable native
  relation-completion plan is recognized beyond the original uses. That existing
  plan's copy check applies only to authenticating the suffix. The footprint
  classifier never compares sentence wording to card wording.
* Intersect `relation_witnesses.index` nominations with the particular U's
  replayed result pointers. Use the union across complementary paths on a row.
  A result can be context elsewhere. Neither context alone nor a title, lookup
  by year, unsupported lead, unmapped result or off-draft U supplies a side.
  Exclude known derived publication types and titles, mapped role edges and the
  native methods veto. Reject colliding registrations, report identifiers,
  normalized titles, study labels and repeated direct result lines among held
  reports. Replay covers the native abstract window and registry namespace only.
  These checks cannot establish primary status, independence or lack of overlap.
  An unmarked design fact can still be a mapped result. The reviewer must verify
  direct primary observations and abstain on doubt.
* Require a closed typed reply with exactly one ordered vote per listed position.
  Non-relation, supported, uncertain and standalone observations cannot be
  omission targets. A proposal needs one missing vote, explicit `withhold` and
  `standalone_preserves_caveats`, and a unique exact predicate anchor. Multiple
  missing votes or competing proposals cause no change. No cascade.
* The target must cite one report. Each side requires a distinct standalone
  observation in another single-report position, an exact observation phrase,
  and a unique exact result phrase on a held direct S. The cited report must
  share that S with the target. Other sides must be genuinely absent there.
  An all-reports summary must cover every report in the reviewable draft. A
  named pair can coexist with unrelated reports, but both names must occur in
  the predicate and on their own non-title result paths without cross-report
  ambiguity. A generic summary over a subset, a missing standalone side, a
  name found only in a title or an otherwise valid complementary result with
  no shared cited anchor can cost recall.
* The model judges predicate meaning, endpoint alignment, relevance, uncertainty,
  overlap, coherence and preservation of caveats. Literal anchors constrain
  addresses. They cannot prove those judgments or catch a consistently wrong
  positive decision. Pooled results, single-paper multi-study reports, different
  groups within a trial, follow-ups, discourse links and separate significance
  tests are semantic controls. The synthetic tests exercise decision handling.
  Model accuracy remains unmeasured. Removing a redundant relation can reduce useful
  synthesis. No real-data behavior, latency or quality improvement is established.

Run `python3 -B -S -m unittest research.observation_store26.test_footprint`.
