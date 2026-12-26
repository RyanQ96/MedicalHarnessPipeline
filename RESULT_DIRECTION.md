# Reconsider ratio orientation

## Hypothesis and scope

A generic citation check can overlook a reversed ratio even if every number appears in the excerpts. Asking for the report's ordered arms before the candidate's ordered arms in the same check may expose that mismatch. A mistaken scope objection should still allow a supported recovery. These are hypotheses for coordinator testing. Only scripted behavior was checked here.

On an existing Question-conditioned Study Map configuration with scope synthesis and Reconsider, set `cfg["reconsider"]["result_direction"] = True`. The default is off. Both that key and `cfg["study_binding"]["question_conditioned"]` must be literal booleans set to true. Keep the existing mode, confirmation setting and downstream configuration.

The hook runs inside `reconsider.execute` → `verify` for a selected single-report `RECHECK_VERIFIER` row, after optional title attachment, at the existing `recheck_source` call. It does not alter the menu, selection, rewrite, other callers of verify, or the frozen candidate.

The last scope pool must contain the eligible ID. Both successful decisions in that pass must object to that ID with nonempty reasons. At least one must mention orientation (e.g. reversal, reference arm, numerator, arm order or direction). The cue has no polarity. Even a negated or mistaken objection simply requests proof. No objection text, prior verifier response, question, proposed correction or retained answer enters the source call.

Routing also requires a ratio and an apparent role assertion in the claim. A named reference, an effect-bound contrast or a direct directional comparison can trigger the audit. A bare ratio or preceding list of arm values alone keeps the original request. Routing is deliberately separate from validation so a disputed but insufficiently supported assertion cannot clear by failing the proof grammar.

## Pure replay

Use the state immediately before the selected candidate's source call. Use the actual selected pool ID, not an ID inferred from the later answer. With the existing harness imports available, the following requires no client or state mutation.

```python
from medharness import reconsider, result_direction

pool = next(e for e in reversed(s.events) if e["stage"] == "scope_pool")
row = reconsider.with_title(s, pool["candidates"][cid])
system, payload, schema, limit = reconsider.source_request(cfg, s, row, check_id=cid)
if "result_lines" in payload:
    orientation = result_direction.validate(payload, response)
    if orientation == "match":
        result_id = row["spans"][response["source"]["line"] - 1]
```

Here `response` is a scripted or independently obtained response to **that exact request**. Use an empty dict on error or truncation, as the existing call wrapper does. Neither the two-field generic response nor the earlier clause-only schema can prove orientation. Serialize the user message with `json.dumps(payload, ensure_ascii=False)`. Omitting `check_id` always yields the original call. The standalone stdlib-only `result_direction.prepare(events, spans, cid, row)` takes the already title-augmented row and assumes the two switches and CHECK action have been verified. It returns the same audited payload or `None` for an unaffected request.

## Decision and rejection criteria

* Evidence stays in citation order. Only the 1-based positions in `result_lines` can witness an effect. They come from an accepted, error-free exact-text and exact-citation `report_check` or `study_check` before the pool, with its own prior same-report read or map covering the original citations. Missing or conflicting result prefixes yield an empty list and cannot pass. Context and titles remain available for generic verification.
* The original required boolean `supported` and string `reason` remain. The extended schema first asks for `source` with integer `line` and exact full-line `quote`. Both `source` and `candidate` require literal strings `endpoint`, `measure`, `estimate`, `numerator`, `reference`, a boolean `single_result` and a `basis` of `ordered`, `directional`, `reference` or `unresolved`. The required `orientation` is one of `match`, `contradiction`, `unresolved`.
* Both sides must attest to one unambiguous two-arm observation. The validator checks the entire source line, one ratio per side, the same endpoint, measure and point estimate, and a direct role anchor for each assertion. Repeated labels can occur in the values list. Their order has no evidentiary weight. The source must supply both roles. A candidate naming only the reference uses `basis="reference"` and `numerator=""`. Compare its explicit reference directly with the source reference and numerator. A proven reversal overrides a claimed match. Missing proof, cropped quotes, unresolved aliases, conflicting roles or unsupported constructions cannot recover the item. No reciprocal or replacement is generated.
* A match is only a necessary condition. Require the ordinary source support, local citation guard and date check, a valid scope link to **that same line**, novelty when applicable and the configured confirmation. The existing verdict logs orientation and the matched span ID. A rejected row contributes no new citations. Later verification and fallback are untouched.
* Reject the change in paired replay if an inversion or unproven recovery passes, an unaffected request changes, another model call is introduced, or the original gates can be bypassed. Inspect losses among otherwise valid challenged recoveries, including truncations and unsupported wording, before considering activation.

## Scripted counterfactual

`reference_case` in `tests/test_result_direction.py` uses the same source line in both cases.

> For output, the rates were 10 in Group Y and 14 in Group X; the rate was higher in Group X than in Group Y (rate ratio, 1.4; interval 1.1 to 1.7).

The claim repeats the values and interval and ends with either “Group Y as reference” or “Group X as reference”. The scripted verifier returns generic support and a match in both cases. Only the first clears the gate. The second is a contradiction. Falsely copying Group Y from the listing as the second claim's reference yields unresolved. Removing the reference assertion entirely restores the original call.

## Limits and offline check

The source completion budget stays at 1,536 tokens. The reader accepts 15–620 characters per proposal and up to four result and four context positions before automatic attachments. Its read window admits up to 1,600 characters per span and 7,200 total. The new input reuses the cited text once and adds position indices. No new truncation is applied. The 14,500-character check in scope synthesis belongs to cross-report contrast. Schema shape, serialization, reader boundaries and scripted length failure are covered locally. Actual decoding, tokenizer fit, model behavior and execution on real histories are untested.

Routing is lexical and can miss disputes or route unrelated wording. The guard accepts related clauses on one line, including a preceding endpoint and a directional comparison immediately governing a ratio. Separate result lines remain individually addressable. Multiple ratios on the selected line, repeated endpoint or estimate anchors, negation, unfamiliar syntax, expanded aliases, different decimal formatting or roles supplied only in another sentence can cost valid recoveries. Full-line copying costs completion tokens. The semantic checks still have to resolve qualifications, observation identity, population, time, aliases and conflicting evidence. The two extractions share one call. Validation trusts the supplied state and its read history. It cannot independently establish source authenticity or semantic truth.

Run from the checkout root with no installed dependencies or live services. The script stubs the index dependency and every chat call.

```sh
CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES='' python3 -IBS tests/test_result_direction.py -v
```
