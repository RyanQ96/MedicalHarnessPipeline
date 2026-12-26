# Frozen scope suffix

## Start at scope review

The original research helper is pinned to MedHarness `8900183b180c7264104adbc7219f4de1ebae3f02`.
This starts immediately before `scope_review`. It measures no score or full-run cost.
00 authenticates the reconstructed prefix, ordered assets, original request digest,
old check and external admission of the repair. 00 also owns approval, duplicate
detection and billing across **all** requests, including unchanged downstream calls.

```python
from research.frozen_scope25.suffix import FrozenScope

case = FrozenScope(cfg, state, papers, candidates, old, replacement, expected_sha256)
raw = case.first_wire()  # bytes, no callback
result = case.run(transport, team_id=team_id, submission_id=submission_id,
                  citation_field="record_id")
final_state, row = result["state"], result["export"]
fresh_events = final_state.events[result["historical_events"]:]
```

- Supply the original harness config with view `G`, reconsider mode `check`,
  `confirm=True` and an enabled full writer. Shared-write replay is excluded.
  Supply native `LLM` constructor fields for both roles. No endpoint is opened.
- Supply a native `pipeline.State` with qid, question, docs, spans, ordered evidence
  and last pre-scope answer. Keep structural events in order, with historical
  merge answers. Allowed stages are `report_read/check/merge`, `study_map/pick/check/merge`
  (each suffix denotes a separate stage) and deterministic `scope_selection`.
  Omit old reasons, scope decisions, pool and writer events. For historical
  study_check only, keep the authenticated single Boolean `response.supported`
  if native `registration_carry` can use it as an additional old provenance
  requirement. Do not copy it to new cards or use it to answer a fresh check.
- `papers` is the original ordered list of unique report keys for `new_reports`.
  `candidates` is the ordered ID-to-card dict. Its UTF-8 JSON bytes
  (`ensure_ascii=False`, no sorting, default separators, no NaN) must match native
  `eligible_candidates` with the question year constraint. Preserve nested key order.
- Both cards have exactly `text` and ordered `spans`. The old card must occur once
  in the pool, outside the current answer, with one accepted, clean `study_check`
  and one preceding study map covering the links. Its `result_ids` are the prefix
  of the path, followed by context. Exactly one result must yield the supplied
  text through `study_direction.reference_edit`. Any recorded `orientation_span`
  must agree. The links stay fixed. A duplicate under native report and normalized
  text identity fails. Neither a check nor an answer is fabricated for the repair.
- `expected_sha256` is the lowercase hex SHA-256 of the **original request bytes**.
  Both methods rebuild and verify it. Only `options[cid].finding` changes in the
  user message. Run rechecks the outgoing bytes against its own preflight.
  Keep inputs fixed between calls. The digest cannot authenticate unseen spans.

Use a dedicated single-threaded process. The helper temporarily intercepts
`medharness.llm` at request construction, routes `scope_synthesis._call` by stage
and disables the native writer connection. Bindings are restored on exit.
`transport(stage: str, raw: bytes)` returns exactly
`dict(prompt=int, completion=int, finish=str, value=dict)` with actual counts
and parsed public content. `value=None` represents an invalid or incomplete
model output. Scope and reconsideration use native stage names, config seeds
and `LLM.chat` bytes. Writer tags are `write`, `complete`, `local`, `whole` and
conditional `rebind_local` / `rebind_whole`, with the original writer bytes.
Raise on a duplicate or transport error. Exceptions, including direct
`BaseException` stops, propagate through native fallback handlers.

Fresh facets and pool membership drive native `finish`, `reconsider.run`,
`full_writer.deliver` and `export.render`. Selection, rejection and fallback
remain possible. The returned state is a deep copy with the historical prefix
intact. Keep requests, events (which can contain reasons) and export in memory.
The helper has no file output, index, endpoint, scoring or accounting backend.

## Start at the evidence-linked appeal

`FrozenAppeal` runs the opt-in appeal from `9a7e3d0` on a frozen projection.
Use the same `FrozenScope` inputs above with `cfg["scope_synthesis"]["facet_appeal"] = True`.
Only Boolean true enables the native switch. Preserve all other settings, including
`guard_challenged_fills`. The default native path still uses the original appeal.

```python
from research.frozen_scope25.appeal import FrozenAppeal

appeal = FrozenAppeal(case, facets=facets, selected=selected, challenged=challenged,
                      direct_picked=direct_picked, expected_sha256=consumed_sha256)
raw = appeal.first_wire()  # preflight only
result = appeal.run(transport, team_id=team_id, submission_id=submission_id,
                    citation_field="record_id")
checkpoint = result["checkpoint"]
fresh_events = result["state"].events[result["historical_events"]:]
row = result["export"]
```

00 authenticates the state, sources, card edit, structural fields and request
digests externally. Supply lists in the original order.

- `facets` contains the cleaned parts and candidate IDs. `selected` contains the
  result of native `preserve`. `challenged` is the nonempty subset in selection
  order that went into the original appeal. With no challenge, native finish
  skips the appeal and the conditional helper rejects the checkpoint.
- `direct_picked` contains only selected IDs actually nominated by the picker,
  in selection order. Supply an empty list if all were fills. The helper checks
  consistency with `preserve`. The requests alone cannot distinguish a direct
  pick from a fill that produced the same selection.
- `case.expected_sha256` still pins the pre-edit review. `consumed_sha256` holds
  four lowercase SHA-256 hex strings for the **post-edit** request bytes in order,
  `scope_review`, `scope_pick`, `scope_revision`, then the original metadata-only
  `scope_appeal`. Both methods reconstruct all four offline. None is sent or
  answered. Pass no scope replies, objections or reasons.

The first callback is `scope_appeal` with the verifier's native request bytes.
Each ID must retain its original whole cited lines under their source reports.
Missing, stale, repeated or over-budget citations and ambiguous map or passage
ownership fail before transport. The native view supplies eligible identity
context separately. Those context lines do not change the card's citation path.

The same callback and interruption rules apply. Native merge and optional
contrast use the fresh result. Reconsideration in `check` mode with confirmation
intersects the frozen challenged IDs with fresh violations. No historical
rationale is reconstructed, including for optional routing that requires both
stages' reasons. The full writer and export run unchanged.

The historical prefix includes the structural `scope_pool` rebuilt from the
projection. The next event is the fresh appeal. `checkpoint` records the four
projected lists, `pre_edit_sha256` and the ordered stage-to-digest mapping
`consumed_sha256` separately from replies. Keep all inputs fixed between calls.
00 owns model access, budgets, duplicate checks, audit, use and scoring.

## S16 · Appeal with the original G candidates

Use one independent projection per case. Keep the original config, including
`guard_challenged_fills`, and enable only `scope_synthesis.facet_appeal` with
Boolean true on a private copy. The four digests below cover the **unedited**
review, G pick, revision and metadata-only appeal, in that order.

```python
from copy import deepcopy
from research.frozen_scope25.suffix import UneditedScope
from research.frozen_scope25.appeal import FrozenAppeal

cfg = deepcopy(original_cfg)
cfg["scope_synthesis"]["facet_appeal"] = True
case = UneditedScope(cfg, state, papers, candidates, expected_sha256=review_sha256)
appeal = FrozenAppeal(case, facets=facets, selected=selected, challenged=challenged,
                      direct_picked=[i for i in selected if i in picked],
                      expected_sha256=consumed_sha256)
raw = appeal.first_wire()
result = appeal.run(transport, team_id=team_id, submission_id=submission_id)
```

`UneditedScope` holds data only. It has no edit, request or run method.
Supply the structural state above, including the original answer and ordered
evidence. Use native two-field cards with distinct span IDs. The helper checks
the original sentence addresses even outside the challenge. Keep only the
per-stage structural fields listed in `prefix.py`. Omit extra audits, reasons
and raw outputs. Historical merge answers and the final pre-scope answer must
agree at the last merge. If present, `scope_selection.papers` must match
`papers` in order. No reference edit or unique study check is required.

Both appeal methods verify the original review pin and all four consumed pins
offline. Only the fresh evidence appeal and native downstream requests reach
the callback. The new checkpoint uses `mode="unedited"` and
`original_review_sha256` (equal to `consumed_sha256["scope_review"]`) in place
of the repair's `pre_edit_sha256`. It also records `candidates_sha256` over the
ordered pool bytes, `first_wire_sha256`, the effective `guard_challenged_fills`
and the same four projected lists.

Authenticate the original picker membership externally. The same four wires can
result from different picks. Supply `selected` from native `preserve` and use the
actual picker IDs for the intersection above. A challenged fill with a cleared
objection stays withheld when the guard is on. Only a fresh second veto can put
a challenged ID on the native recheck menu. The caller still enforces duplicate
rejection across requests and cases. Run sequentially in a dedicated process.

## Synthetic device tests

From the checkout root run

```sh
umask 077
export CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES=''
export GIT_NO_LAZY_FETCH=1 GIT_OPTIONAL_LOCKS=0 GIT_ALLOW_PROTOCOL=''
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1
python3 -IBS research/frozen_scope25/test_suffix.py -v
python3 -IBS research/frozen_scope25/test_appeal.py -v
python3 -IBS research/frozen_scope25/test_unedited.py -v
```

The standalone tests block socket audit events and use an empty `tantivy`
module for the unused index import. The native writer needs
`jsonschema.Draft202012Validator`. On this host the tests alone adapt system
jsonschema 3.2's Draft 7 validator for the shared keywords in these synthetic
schemas and reject unknown keywords. The helper leaves the writer dependency
and its native import-failure fallback untouched. No live inputs were tested.
