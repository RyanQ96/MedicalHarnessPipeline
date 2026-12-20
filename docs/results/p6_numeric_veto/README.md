# P6.V — replay a saved P5 direct decision, without a second model

[Protocol](PROTOCOL.md) frozen at `977f3ec2e4b16e7dec77978b34f623f279b808ee` on `34f4242`. Only `medharness/p6_numeric_veto.py` is needed. It imports only the standard library. There is no runner that can quietly rerun verification.

```python
from collections import Counter
from medharness.p6_numeric_veto import apply

# items = original P5 JSON array; saved = the corresponding original probe output.
# No labels. No prefilter by eligibility, refs, status, cost or success.
v0 = [r for r in saved["rows"] if r["mode"] == "direct"]
ids = [x["id"] for x in items]
assert len(set(ids)) == len(ids) and [r["id"] for r in v0] == ids
v1 = [apply(x, r) for x, r in zip(items, v0, strict=True)]
assert [r["id"] for r in v1] == ids
assert all(not b["accepted"] or a["accepted"] for a, b in zip(v0, v1, strict=True))
print(len(items), Counter(r["action"] for r in v1), sum(r["accepted"] for r in v1))
```

Use the full P5 direct row, not the model's bare JSON. V0 stays byte-for-byte upstream. V1 is a deep copy including the **same** `called`, `usage` and `refs` for provenance, not an additional charge. Only an ID-matched positive direct row with successful completion can be demoted. `action=abstain` retains that upstream positive, even if it was wrong. Unknown/unsupported/not-run remain non-passes. `reason` and `witness` are per-case diagnostics, not model rationales; V0's reason is in `direct_reason`. A missing witness means no eligible or uniquely parsed pair, not evidence against the claim.

**Example.** `Eligibility required score ≥ 5%.` vs cited `C1: Eligibility required score > 5%.` (with a nonnumeric result R1) → `veto`, `reason=strictness`. `witness.ref=C1`; each of `witness.claim` and `witness.source` includes original `text`, half-open numeric `span` into that string, matched `field`, oriented `op`, raw `unit`, canonical `base` and exact rational `value` as a string. No edits to evidence. The formal object compared is a *boundary definition*, not whether the actual sample possibly met both inequalities.

**Scope.** Exactly one numeric occurrence in the claim and one across the **entire** report input, on a cited R/C line; even uncited competitors suppress the proof. Only a flat, explicitly compared quantity with the same complete field on both sides. Strict/inclusive changes require an explicit cut label or defining predicate. Mere observations such as `x > 5` and `x ≥ 5` overlap. Disjoint opposite bounds and unequal explicit point values can veto. Exact scale normalization covers a small set of time, mass and volume units; `%` and `pp` are separate, not converted. A mismatched dimension alone does not prove contradiction here.

**Deliberate misses.** Paraphrased fields, numeric results alongside a condition, repeated values, ranges, complex tails, missing operators, unsupported units or qualifiers, calendar-year candidates, Y, CI and unrecognized syntax generally abstain. No attempt to infer roles, link populations, repair omissions, or discover rounded equivalents. `report_year` never enters the calculation. The caller must preserve the single-report join, unmodified claim/evidence, and correct direct row: the saved row has no text digest. This is a narrow sensitivity check, not a replacement verifier.

## Synthetic self-test only

```bash
CUDA_VISIBLE_DEVICES='' PYTHONPATH=. /home/qiurui96/MedicalHarness/.venv/bin/python -B tests/test_p6_numeric_veto.py -v
```

Ten tests. The isolated `test_boundary_grid` uses all 16 ordered pairs of four comparators, three equivalent scales, two expression orientations, always starting with a synthetic direct yes. Of 96 input rows: 72 different cuts vetoed (including 24 strict/inclusive changes), 24 equivalent cuts abstained and remained positive, 0 unchanged, 0 dropped. The separate denominator replay has 3 rows → 1 veto, 1 abstention, 1 unchanged unknown, 1 remaining positive. No LM calls or challenge observations. These are constructed invariants, **not** recall, precision or cost estimates on a real distribution.
