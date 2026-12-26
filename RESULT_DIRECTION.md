# Reconsider ratio orientation

## Hypothesis and scope

A generic citation check can overlook a reversed ratio even if every number appears in the excerpts. Asking for the report's ordered arms before the candidate's ordered arms in the same check may expose that mismatch. A mistaken scope objection should still allow a supported recovery. These are hypotheses for coordinator testing. Only scripted behavior was checked here.

On an existing Question-conditioned Study Map configuration with scope synthesis and Reconsider, set `cfg["reconsider"]["result_direction"] = True`. The default is off. Both that key and `cfg["study_binding"]["question_conditioned"]` must be literal booleans set to true. Keep the existing mode, confirmation setting and downstream configuration.

The hook runs inside `reconsider.execute` → `verify` for a selected single-report `RECHECK_VERIFIER` row, after optional title attachment, at the existing `recheck_source` call. It does not alter the menu, selection, rewrite, other callers of verify, or the frozen candidate. The last scope pool must contain the eligible ID. Both successful decisions in that pass must object to that ID with nonempty reasons. At least one must mention orientation (e.g. reversal, reference arm, numerator, arm order or direction), and the candidate must use ratio terminology. The cue has no polarity. Even a negated or mistaken objection simply requests proof. No objection text, prior verifier response, question, proposed correction or retained answer enters the source call.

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

Here `response` is a scripted or independently obtained response to **that exact request**. Use an empty dict on error or truncation, as the existing call wrapper does. The old two-field response cannot prove orientation. Serialize the user message with `json.dumps(payload, ensure_ascii=False)`. Omitting `check_id` always yields the original call. The standalone stdlib-only `result_direction.prepare(events, spans, cid, row)` takes the already title-augmented row and assumes the two switches and CHECK action have been verified. It returns the same audited payload or `None` for an unaffected request.

## Decision and rejection criteria

* Evidence stays in citation order. Only the 1-based positions in `result_lines` can witness an effect. They come from an accepted, error-free exact-text and exact-citation `report_check` or `study_check` before the pool, with its own prior same-report read or map covering the original citations. Missing or conflicting result prefixes yield an empty list and cannot pass. Context and titles remain available for generic verification.
* The original required boolean `supported` and string `reason` remain. The extended schema first asks for `source` with integer `line`, literal `quote`, and the fields shared with `candidate` — strings `endpoint`, `measure`, `estimate`, `numerator`, `reference` and boolean `explicit`. The required `orientation` is one of `match`, `contradiction`, `unresolved`.
* Validation requires a unique complete source clause, disjoint literal fields on both sides, one ratio per witnessed clause and candidate, explicit roles, the same endpoint, measure and point estimate, and matching ordered labels. A proven swap overrides a claimed match. A missing witness, malformed response, conflicting verdict, unknown alias, ambiguous role or unsupported construction cannot recover the item. No reciprocal or replacement is generated.
* A match is only a necessary condition. Require the ordinary source support, local citation guard and date check, a valid scope link to **that same line**, novelty when applicable and the configured confirmation. The existing verdict logs orientation and the matched span ID. A rejected row contributes no new citations. Later verification and fallback are untouched.
* Reject the change in paired replay if an inversion or unproven recovery passes, an unaffected request changes, another model call is introduced, or the original gates can be bypassed. Inspect losses among otherwise valid challenged recoveries, including truncations and unsupported wording, before considering activation.

## Limits and offline check

The source completion budget stays at 1,536 tokens. The reader accepts 15–620 characters per proposal and up to four result and four context positions before automatic attachments. Its read window admits up to 1,600 characters per span and 7,200 total. The new input reuses the cited text once and adds position indices. No new truncation is applied. The 14,500-character check in scope synthesis belongs to cross-report contrast. Schema shape, serialization, reader boundaries and scripted length failure are covered locally. Actual decoding, tokenizer fit, model behavior and execution on real histories are untested.

The cue and ratio vocabulary can miss disputes or route unrelated wording. The literal guard deliberately covers a narrow subset of English ratio constructions, such as “output ratio for Copper versus Silver was 0.82” and “with Silver as the reference, the output ratio for Copper was 0.82”. Other word orders, expanded aliases, different decimal formatting, repeated labels, multiple candidate effects or roles supplied only in another sentence can cost valid recoveries. The semantic checks still have to resolve negation, qualifications, population, time, aliases and conflicting evidence. The two extractions share one call. Validation trusts the supplied state and its read history. It cannot independently establish source authenticity or semantic truth.

Run from the checkout root with no installed dependencies or live services. The script stubs the index dependency and every chat call.

```sh
CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES='' python3 -IBS tests/test_result_direction.py -v
```
