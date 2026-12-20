# ES3 public interface

`from environment import Environment; env = Environment(snapshot, quorum=2)` on the trusted side. Give the agent `view = env.view()` only. The `options` array becomes a map keyed by opaque per-instance handles. Submit a single handle or the literal `STOP` to `env.grade(action)`. A response has `status` (`certified`, `refuted`, `review`, `illegal`), `reward` (1, −1, null, −1 respectively), and reasons. `review` is not 0. Receipts address ledger keys and source locations; `missing` includes unresolved disagreements. The offline diagnostic `environment.py [quorum]` takes one snapshot via JSON stdin, returns every option grade in supplied order plus `stop`. This harness is not a policy endpoint.

```json
{
  "need": ["Lake","blue","sleep",4,"ITT","hour"],
  "rows": {"a":{"at":["doc","v1","table3:r2"],"fact":["Lake","blue","sleep",4,"ITT","hour","-2"]}},
  "known": [],
  "options": [{"cite":"a","fact":["Lake","blue","sleep",4,"ITT","hour","-2"]}],
  "links": [
    {"key":["edition","doc"],"value":"v1","via":["archive","manifest:1"]},
    {"key":["edition","doc"],"value":"v1","via":["registry","record:2"]}
  ]
}
```

`need` = canonical study, arm label, canonical endpoint, positive integer week, required canonical analysis condition and requested output unit. All except week are case-sensitive strings. `fact` appends one exact signed delta as a decimal or rational **string**. Only a source condition may be null. `at` = document, edition, within-edition result locator. An offered assertion is expressed in the requested unit; known assertions may use convertible units. Known and options have the same schema. Study, endpoint, week and scope of a signed change must be supplied, never inferred. Distinct claims for the same target with conflicting prior values need review. The trusted input contract assumes typed, truthful row extraction and stable labels within the stated scope.

Links have `via=[origin, locator]` and the following keys → values:

* `["edition", document]` → current authoritative edition. Only that edition can support a result. Supersession is not a general model of notices or partial corrections.
* `["arm", study, label]` → canonical arm ID within that study. Different labels need evidence for **both**. Same label is stable by assumption.
* `["unit", symbol]` → `[dimension, numerator, denominator]`, strict positive integers giving the scale to a canonical unit. Different symbols need both definitions. Linear deltas only.
* `["condition", document, edition, locator]` → canonical analysis condition for an otherwise unspecified row. No transfer to another row.

Each used key needs the chosen quorum (1 or 2) of distinct origin strings, with no disagreement. Origins, their independence, the ledger, local context and identity granularity must be controlled by the host, **not** by the agent. This small in-process class is not an authentication service, sandbox or single-use payment system. Never expose the constructor or ledger mutation as a policy action. Invalid trusted snapshots are input errors, not learner penalties.
