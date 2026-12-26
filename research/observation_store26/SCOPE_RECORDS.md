# S34 · Scope source records

`research.observation_store26.scope_records.render(state, shared, stage, native)`
returns a detached `(system, data, schema, limit)` for one existing Scope call
before Writer. It makes no selection, model call, eligibility change or citation
edit. Import from the module directly. The package entry point is unchanged.

## Caller contract

Use the original Scope state with structural check events and the
`(pool, nodes, facets)` supplied to `scope_synthesis.finish`. Pass a plain tuple.

| Stage | Native builder | Current IDs |
| --- | --- | --- |
| `scope_pick` | `_pick_request` with view `G` | Entire pool in order |
| `scope_revision` | `_revision_request` | Ordered selected proposals |
| `scope_appeal` | `_appeal_request` with `facet_appeal=False`, unpacked in system, data, schema, limit order | Ordered challenged proposals only |

The coordinator authenticates the original state, shared inputs, pick sentence
cap and downstream ID lists including order. Those choices cannot be recovered
from this interface alone. In particular, two different citation paths can
produce identical native proposal text and metadata. The renderer rebuilds the
request with the native builders using those inputs and compares the complete
tuple, including nested mapping order and types. A mismatch or malformed active
source raises `ValueError`. Routing and budget enforcement stay with the
coordinator. There is no truncation or automatic fallback.

## Reading the result

The renderer appends the same guide to each verbatim system prompt. Pick keeps
its whole G payload, including `lines`, edges, facets and earlier status.
Revision and appeal gain `lines` in first-citation order across current IDs.
Each stage appends the same `source_records` representation keyed by current ID.

- `reports[report_key].source_ids` preserves the candidate's ordered addresses
  within that report. Multi-report candidates also retain the complete
  interleaved path in `source_ids`. Shared lines never merge candidates.
- Optional `unverified_hints` inside each report contains only Study Map role
  links to that candidate's cited addresses in that report. A hint supplies
  neither an extra line nor evidence of study identity.
- `result_ids` and `context_ids` are both null unless exactly one structural
  `study_check` or `report_check` matches the single-report candidate's exact
  text and ordered path. The report key must match, `accepted` must be true,
  `flags` empty, and `error` null or false. Study checks require explicit
  `repair=False`. Repaired or orientation-marked checks leave roles unknown.
  Results must be a nonempty ordered prefix. The remaining suffix is context
  and must agree with explicit context IDs when present. An empty suffix is
  known empty context. No verifier reply, rationale or earlier decision
  supplies a role.

The renderer compares each cited span with `Harness.spans_of` at its original
document address, including the owning passage for full text. It never requires
membership in `state.evidence`. Missing role proof leaves every address and
source word available for independent judgment.

## Offline check

Run the fictional tests from the worktree root.

```sh
export CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES=''
export GIT_NO_LAZY_FETCH=1 GIT_OPTIONAL_LOCKS=0 GIT_ALLOW_PROTOCOL=''
python3 -IBS - <<'PY'
import os, sys, types, unittest
sys.path.insert(0, os.path.abspath(os.getcwd()))
sys.modules["tantivy"] = types.ModuleType("tantivy")
unittest.main(module="research.observation_store26.test_scope_records")
PY
```
