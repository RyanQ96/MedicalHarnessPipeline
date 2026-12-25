# PICOT shadow contract

Offline measurement only (Python 3.10+ stdlib). No harness imports, I/O, model calls, selection, scores or decisions. The input is the **logged** `study_binding.graph` shape with `stage="study_map"`, not the mapper’s raw numbered response. The question ID is an external join key, not evidence. No change to the V1 mapper or schema.

```python
from research.clinical_picot_shadow.adapter import fingerprint, project, relation, body_outcome

# Freeze independently at admission; do not re-pin the candidate under test.
pins = {sid: fingerprint(sp) for sid, sp in admitted_index.items()}
# Later, pass exactly one map's indexed lines, not the whole multi-report index.
lines = {sid: indexed_spans[sid] for sid in event["sources"]}
report = project(event, lines, fingerprints=pins, question_id=qid)
for row in report.results:
    print(row.ordinal, row.result_id, row.role_hints, row.field("analysis_set"), row.bias)
```

- Pins are SHA-256 hex of compact UTF-8 JSON `[key,id,view,text]`, without ASCII escaping or text normalization. If present, `span["fingerprint"]` must use the same convention. Only title/abstract lines; no full-text identity inference. `ValueError` on index, pin or edge mismatch. An independently trusted index is required: fingerprints detect drift, not authenticity of an index and pins fabricated together.
- `report.sources` holds each pointer once. Results refer to these by ID, separating result lines from context. IDs identify proposals within a question/report (ordinal, wording, witness IDs and fingerprints), not independent studies or semantic duplicates. `map_failed` distinguishes a failed mapper from an empty inventory. Name and registration hints never merge papers. Row `bindings` in the input are checked against the intersection of report edges and row lines and exposed **only** as `role_hints`.
- One finding can be a design fact or contain several estimates. No automatic parsing. `row.with_details(bindings=..., estimates=..., signals=...)` returns a new row replacing the optional inventory. Use `Estimate(local_id, result_ids, context_ids, bindings, arms, signals)` and `Arm(bindings)` with tuples. Per-estimate witnesses narrow each original line group; fields and arms never inherit from other levels. Keep analysis set, endpoint, time, denominator, target contrast/effect, direction, polarity, effect scale, estimate, unit, CI and p as reported strings; arm order is source order. See `_SCOPE` and `_ARM` for field names.
- `Binding(field, state, ids, value, basis)` is sparse: `.field(name)` defaults to `unknown`, never `absent` from silence. Explicit absence needs witnesses and a reason; `inapplicable` needs a reason. `proposed` and `verified` require a value and witnesses; `verified` additionally requires an external review reference. The adapter validates structure, **not** meaning or reviewer authority. Construct records via `project` and `with_details`, not by bypassing validation with direct `Result` construction.
- `.bias` exposes design-specific signal slots only for the locally supplied design (`_DESIGNS`); observations in `.signals` are separate from judgements. `body_outcome(qid, body_id, outcome)` holds unassessed GRADE domains, never a report grade. `relation(left, right)` preserves both proposed result/context sets from distinct reports. Compatibility defaults to `unresolved`; proposing `compatible` or specifying study overlap requires a rationale. Compatibility is not agreement, independence, support or an endorsed synthesis.

Run only the invented sorting-machine tests from this directory: `python3 -ESB test_adapter.py -v`.

Basis: `study_binding.py`, `report_reader.py`, `scope_synthesis.py` at `105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d`; appraisal rubric v1.0.0 SHA-256 `85418dd855df2eecf1bb41b2bfd670d9fbe3b851c0832a37bf070f04d80067bf`.
