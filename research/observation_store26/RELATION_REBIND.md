# S27 · Recover direct citations for an existing synthesis

S27 is an opt-in experiment at the W2 verification boundary. Its question is
whether a descriptive agreement already written in the answer can keep its exact
wording when each missing result is available on a separate original row.
It makes at most one citation proposal. The default pipeline is unchanged.

## Input and review

Use the pre-writer state and exact native triple used for the original W2, the
original ordered list of U lists and the complete original expanded rows. Fork
from that snapshot independently of any omission, revision, Local or Whole
decision. The caller must keep the original snapshot. A valid subset presented
as a fresh draft cannot in general be distinguished from a shorter original.

* `offer(state, native, uses, rows)` returns an `adapter.Review` or `None`.
  Only `review.wire` is the request for the single independent GPT low decision.
  It uses `wc.wire("local", ...)` and the standard byte allowance of
  `32768 - 1024 - wc.CAP["local"]`. The module has no transport.
* `review.data` preserves the original `footprint_slots` question, complete
  draft, static positions, held paths, attached sources and exact stamped
  `slots` dictionary. A slot holds its target `position` and ordered `sides`.
  Each side has its original witness `position`, `result` S alias and
  `role` of `cited` or `missing`. Static gaps keep their indices.
* `evidence[str(position)][result]` lists the witness's ordered `primary`
  aliases and optional `conditions`. This adds no source text. It excludes
  other reports and registration lines. A condition must be an attached
  abstract line linked to that result by the replayed map or a typed path
  on this row. Identity edges and known outcomes are excluded. A same-study
  supplement visible on the witness supplies neither methods nor results.
  The same result at another position has a separate menu.
* `validate(state, native, uses, rows, sent, reply)` takes the exact bytes
  sent and a decoded JSON object. Decode with duplicate-key rejection before
  calling. The validator rebuilds the full offer, checks byte equality and
  validates the closed schema, slot votes, addresses and semantic votes.
  An additional `menu` digest binds the evidence options even when the
  footprint slot IDs survive a graph change. It detects drift, without
  authenticating who supplied a reply.

## Closed decision

The complete JSON schema is `review.schema`. The reply has exactly `votes`
(one value per original slot ID) and `proposal` (empty or one object).
Abstain on ties, uncertain identity, unclassified predicates or conflicting
readings. A selected slot needs `select`, every sibling at its target needs
`wrong_mapping`, and slots targeting its witnesses need `standalone`.
Other positions need `not_target`. A second plausible mapping vetoes repair.

A proposal echoes `menu`, `slot`, `position` and the ordered sides. It votes on
`role`, `predicate`, `coverage`, `gap`, `comparison`, `direction` and `final`.
Only a cross-report descriptive direction for a common comparable outcome,
with all and only the stated or implied sides and missing direct citations,
can pass. Separate significance, disagreement inferred from significance,
interaction, superiority, equivalent magnitudes and broader claims fail.

Each side echoes its exact address and primary list. It assesses `identity`,
`observation`, `comparator`, `endpoint`, `units`, `population_arm`, `time`,
`scope` and `evidence`. Its `target_direction`, `witness_direction`,
`result_direction` and `primary_direction` must all equal the proposal's
`higher` or `lower` relative to that report's own comparator. The side gives
`basis="result_only"` with empty `conditions`, or `basis="needs_conditions"`
with an ordered subset of indispensable condition aliases. No prose is accepted.

## Result and 00 handoff

The result contains `status` (`proposed` or `no_op`), `reason`, `rows`,
`position`, `added`, `witnesses`, `independence="unknown"` and `eligible`
(original static indices). On a proposal, only the target source list changes.
Its original prefix is followed, in witness order, by each missing result
and any selected conditions for that side. A cited side may contribute only
a needed condition. Any repetition invalidates the proposal. A no-op returns
the original rows, null position and empty additions and witnesses.

00 must rerun the original static checks, Local and Whole independently on
the proposed draft. Block export if any line is lost or verification fails.
Neither a proposal nor a no-op is an admission decision. Never feed a
proposal back as a new starting draft.

## Offline example

From the worktree root run `python3 -B -S -m unittest -v research.observation_store26.test_relation_rebind`.
The test-only helper accepts any offered slot ID and an explicit direction.

```python
from research.observation_store26 import relation_rebind as rr
from research.observation_store26.test_relation_rebind import gauges, positive

args = gauges()
review = rr.offer(*args)
slot, = [k for k, v in review.data["slots"].items() if v["position"] == 3]
reply = positive(review, slot, direction="higher")
result = rr.validate(*args, review.wire, reply)
assert result["status"] == "proposed"
assert result["position"] == 3 and result["witnesses"] == [1, 2]
assert result["eligible"] == [1, 2, 3] and result["added"] == ["S3"]
assert result["rows"][2]["source_ids"] == ["S5", "S1", "S2", "S3"]
```

## Limits

The CPU tests force flags on fictional instruments. The parser does no
quantity reasoning, keyword classification or sentence generation. It can
check consistency and provenance only. In a deliberate failure control,
a consistently wrong model can label mass and gloss comparable and pass
every structural check. It could also misidentify a report, reverse all
directions together or miss an implied side. Independent review remains
necessary. No model accuracy, clinical performance or export gain has been
measured here.
