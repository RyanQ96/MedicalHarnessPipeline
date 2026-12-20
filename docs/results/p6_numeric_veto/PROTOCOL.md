# P6.V protocol — frozen before implementation

Base `34f4242ecea2d5a65678be6f410735ab52663076`. No change to P5. No question, labels, study lookup, additional text, generation or model access. This test concerns **verification**, not retrieval, rewriting, scope or answer selection.

## Paired intervention

```python
from medharness.p6_numeric_veto import apply
# For each original P5 item and its existing P5 direct output row, in original order:
v0 = direct_decision
v1 = apply(item, v0)
```

Use P5 `verify(item, llm, mode="direct")` **once upstream**, or the corresponding saved direct row. Never invoke it again for V1. Pair by original ID and check ordered IDs and cardinality on both arms, including errors, skips, unknowns and rejects. Do not filter first; do not add V0 usage to copied V1 usage. Incremental LM requests/tokens = 0. The caller maintains report provenance, exact text, year join and source ordering. No use of any separate challenge data in implementation or self-tests.

`apply(item, direct_decision)` returns a new JSON-compatible row, not a new model response. Inputs are the exact P5 item (`id, claim, context, result, report_year`) and the complete P5 direct row for that item. `action` is `unchanged` (not an eligible positive), `abstain` (numeric layer makes no change), or `veto` (demote `supported` + `accepted is True` to `unsupported` + `False`). `veto` is boolean. `reason` is the numeric action reason, `direct_reason` preserves the old reason, `witness` reports the evidence coordinate and the aligned claim/evidence slots when available. Preserve upstream refs and usage. Abstention does **not** establish support. A direct non-pass can never become a pass.

## Predeclared conservative scope

* Positive direct decisions only. No token matching across papers or substitutions of Y for dates, study timing, locations or counts. Use only a cited R/C line and scan **all** supplied lines for ambiguity. Do not choose the most convenient occurrence.
* Restrict to a single unambiguously aligned numeric slot, matching the surrounding frame, not merely value or unit. Deliberately permit abstention for paraphrases, multiple numbers/roles/lines with numbers, mixtures, confidence intervals, years, unsupported notation or unit families, missing evidence and metric changes. No clinical lexicon or inferred roles. Do not treat a missing number, scale or linkage as a contradiction.
* Compare exact rational scales, with explicit inequality direction, strict vs inclusive, reversed notation and limited word forms. A boundary definition must preserve its endpoint inclusion; by contrast a stronger observed inequality can imply a weaker one. Only veto changed inclusion on an identifiable cut, opposing incompatible bounds, or explicitly different point values in an identical unambiguous frame. Different/incomparable units (including percent vs percentage points) may abstain, never assume an implicit conversion. No rounding, calendar inference or tolerance.

## Failure criteria and reporting

Any synthetic false veto, promotion, mutation, missing/duplicated row, evidence or denominator change, new inference or change to P5 fails. Missing a strict/inclusive swap on an isolated, explicitly defined, otherwise identical supported cut also fails. Abstention outside the narrow scope is intentional; count it, do not call it a correction. Test both directions, reversed/word equivalents, unit conversions including hours, years, percent/pp, CI, roles, duplicates and ambiguous mixtures. Report veto count, remaining direct positives, abstentions and unchanged rows against the same denominator. Synthetic assertions are not an accuracy estimate or an evaluation on the separate challenge.
