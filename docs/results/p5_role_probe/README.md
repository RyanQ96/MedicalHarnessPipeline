# P5.V — isolated, single-report citation verifier

This is a verification operator, **not** retrieval, rewriting, question-scope checking or answer selection. It has no hooks into the default pipeline. Only `medharness/p5_role_verifier.py` is needed for an in-process integration on the base revision `69799e4`.

```python
from medharness.p5_role_verifier import precheck, verify
from scripts.p5_role_probe import run

item = {"id": "p1", "claim": "Among adults with ejection fraction at most 40%, mortality was 8%.",
        "context": ["The cohort enrolled adults with ejection fraction ≤40%."],
        "result": ["Mortality in this cohort was 8%."], "report_year": 2021}
gate = precheck(item, mode="hybrid")  # ok means eligible for a call, not accepted
row = verify(item, llm=verifier, mode="hybrid")  # existing verifier client or mock
paired = run([item], llm=verifier, mode="all")  # {rows, summary}; omit llm for preflight
```

**Input contract.** JSON array, exact five fields above. Nonempty string IDs unique in file; no labels, keys, question or prior votes. `context` may be empty. `result` must have a nonempty line; no blank lines or line shared across roles. Caller supplies just the cited lines, ordered, from one report, and its indexed integer publication year (1900–2099). Caller must verify paper key, year join and non-title result before converting spans to strings: strings cannot prove provenance. Never derive the year from the question. No automatic attachment, search, claim change or truncation. `id` is for pairing, never sent to the model.

## Commands from repository root

```bash
export CUDA_VISIBLE_DEVICES=''
py=/home/qiurui96/MedicalHarness/.venv/bin/python
d=docs/results/p5_role_probe
PYTHONPATH=. "$py" -B tests/test_p5_role_verifier.py -v
"$py" -B scripts/p5_role_probe.py --input "$d/examples.json" --mode all --output "$d/preflight.json"
```

Omit `--output` for stdout. File output requires a **new** path in an existing directory. Offline is default. Only the experiment owner should run the following with a real schema-capable endpoint (root **without** `/v1`); no such call was used in development:

```bash
"$py" -B scripts/p5_role_probe.py --input "$INPUT" --mode all --output "$OUTPUT" \
  --live --base-url "$BASE_URL" --model "$MODEL"
```

For reasoning models add e.g. `--reasoning-effort low` if required. Serial, temperature 0, seed 0, same 1536-token ceiling as the original check, one request per eligible arm/item, no CLI retries. In-process clients implement `.chat(messages, schema, max_tokens=...) -> (parsed_dict, usage_dict)`; disable their internal retries separately for a strict request budget. `usage.finish` must be `stop`. `usage.prompt`, `completion` (token counts), `seconds` and `model` are optional. No raw invalid response or exception text is returned.

## What the three arms measure

* `legacy`: original `report_reader.guard` then original `_CHECK`, payload, boolean schema and cap. As in `inspect_report`, flags skip the call. No new metadata in the old prompt; the old verifier has no returned line IDs (`refs=[]`) or abstention class. A valid false is `unsupported`, not necessarily contradiction. Common input, completion and response validation is stricter than historical replay. `claims._guard` + `grounding.verify` would flatten the roles and privilege one anchor; `study_binding.witness` may attach lines; `reconsider.verify` also evaluates scope. None is silently spliced into this baseline.
* `direct`: structural precheck, then `_CHECK` extended with a ternary verdict and legal line citations. No numeric candidate gate. Direct and hybrid see the same original strings under `R1…` (result) and `C1…` (context), and `Y` **only** when a narrow publication phrase occurs. Both require at least one R for support and check publication references against the supplied year. A bare date, study/trial year, enrollment, follow-up, site or count gets no metadata license.
* `hybrid`: exact rational unit/scale, sign and comparator matching per numeric occurrence, literal version checks and ordered labeled CI checks. A context percentage can witness an eligibility threshold. The model must independently declare `binding` (`same`, `conflict`, `unclear`) and verify all clauses, including local condition, arm and time binding. `supported` requires `same`, an empty reason, legal refs and one link per listed number in order. `outcome` needs R; `condition` can cite C or R; `publication` needs Y. Every link must also appear in the cited lines and match that occurrence's candidates. E.g. response for `p1`:

```json
{"binding":"same","status":"supported","refs":["R1","C1"],"links":["condition:C1","outcome:R1"],"reason":""}
```

For a concrete error or absent assertion use `unsupported`; for unresolved linkage use `unknown`. Both use a short reason and `links:[]` in hybrid. Direct omits `binding` and `links`. Truncation, invalid output, missing finish, bad coordinates, contradictory support certificates or call failure become `unknown` with `error`. A pre-block is `unknown` except an explicit mismatched publication (`unsupported`). Eligible offline rows are `not_run`. **Only `accepted` authorizes using the unchanged claim.** Keep its original evidence; `refs` are audit coordinates, not a request to relabel or expand spans.

`summary[mode].pre` counts eligibility, blocks and flags (not mutually exclusive); `post` counts validated statuses and errors for attempted calls only; `final` includes skipped rows. `cost` sums calls, message characters (no schema/template), reported tokens and seconds, including failed calls when reported; read `*_missing` before interpreting totals. Join rows by `(id, mode)` to score externally. Do not treat eligibility, mock positives, or routing failures as real LM decisions.

## Offline stress check, not accuracy

16 hand-selected examples (7 supported, 9 negative). `a01–a12` are synthetic. `b01/b02` use the retired [W11 Q14 E4](../../questions/W11/W11_EXT_14.md#e4) text with the original T4 claim and an arm swap. `b03` tests a wrong attribution on [W10 Q3 E4](../../questions/W10/W10_EXT_03.md#e4). `b04` adds publication attribution to [W11 Q9 E1](../../questions/W11/W11_EXT_09.md#e1). Example judgments exist only in the test, not the input. The `Permissive` mock always says yes and assumes same analysis, cites every available line and scripts numeric roles, even attempting to put an event on R1 when only C1 has its value.

| Arm | Pre-blocks (positive blocked) | Mock calls | Post invalid | Negative passed | Total message chars |
|---|---:|---:|---:|---:|---:|
| legacy | 9 (4) | 7 | 0 | 4 | 7,760 |
| direct | 0 (0) | 16 | 1 | 8 | 22,959 |
| hybrid | 5 (0) | 11 | 1 | 3 | 17,093 |

Hybrid recovered eligibility for `a01` (threshold), `a03` (dose scale) and `a05/b04` (publication). Its post-check rejected `a07` (event value only in C); direct rejected `a11` (wrong Y). Cross-cohort transfer `a09`, invented site `a10` and arm swap `b02` **still pass a lying hybrid mock**. Numeric candidates cannot prove semantic roles or attribution. The model can also mislabel an outcome as a condition. The separate tests exercise explicit conflicts, abstention, malformed certificates and transport failures. No real model, latency, token cost or generalization estimate is claimed.

The numeric vocabulary inherits `grounding._QUANTITY` and `report_reader._plain`; unmatched recognized quantities can conservatively block valid paraphrases. It is not a general unit parser: no implied shared units, calendar conversions, inferred percentages, rounding or arbitrary expression evaluation. Unparsed units/identifiers and nonnumeric conditions require semantic checking. Year authority intentionally excludes ambiguous phrases such as “the 2021 trial”.
