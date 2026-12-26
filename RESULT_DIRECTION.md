# Reconsider ratio orientation

## Independent opt-in at the first study check

Set **both** `cfg["study_binding"]["question_conditioned"]` and `cfg["study_binding"]["direction_selection"]` to literal `True`. This is separate from Reconsider below. Graph proposals and repairs go through the same `study_binding.check(..., cfg=cfg)`; callers omitting `cfg` retain the original behavior. No extra call or retry budget. For a frozen proposal:

```python
from medharness import study_binding as sb, study_direction as sd

result, context, flags = sb.witness(node, row, spans)
if not flags:
    args = row["text"], result, context
    system, payload, schema, limit = sb.check_request(cfg, *args)
    _, route = sd.prepare(cfg, *args)  # text-free code; only "targeted" changes the request
    if route == "targeted":
        orientation = sd.validate(payload, response, *args)  # use {} on error/truncation
```

Only one independently bound result option and a trailing reference-only claim with the same measure and point estimate route. An endpoint can follow the estimate or intervene before `was/is/of` and the estimate. No menu, ambiguous source, different ratio or unsupported syntax means **native verification, not proof**. Native calls keep context first. Targeted calls keep every excerpt in candidate order (results first); `S<n>` indexes this evidence, `C1` addresses the claim. Role choices are unlabelled `ID@start` occurrences, not group identities. The three selections (`source_numerator`, `source_reference`, `claim_reference`) must resolve inside their exact role windows; earlier mentions and `unknown` cannot clear. Select `source_id` and `claim_id` as well. There is no orientation vote.

Only a recomputed match with literal `same_observation=true`, any required `endpoint_equivalent=true`, whole-claim `supported=true`, string `reason`, and intact guards/links can pass. Malformed replies do not retry generically. Ordinary correction may propose a revision on the original results; it receives a fresh check. The event adds `orientation` and, when resolved, `orientation_span`. Semantic equivalence and support still depend on one verifier. `tests/test_study_direction.py` exercises synthetic device reports only.

## Optional reference-only correction on the initial study graph

`study_binding.role_repair` defaults off. It, `question_conditioned` and `direction_selection` must all be literal `True` in `study_binding`. A rejected, error-free, unflagged, non-repair graph check with a resolved `contradiction` is eligible. `correct` resolves the original `P<i>R<j>` finding, not a new four-context proposal. The ordered result prefix, full witness (including attached identity), report key, claim, and selected result span must agree. The local extractor must independently recover a unique contradiction. Ordinary unsupported/unresolved corrections, policy rereads and Reconsider do not use this edit.

1. **Draft (620)**: the existing correction call sees the intact original claim and linked evidence, views, result positions, windows and mention menus. The only output is `{"source_reference": "S<n>@<offset>"}` or `{"source_reference": "unknown"}`. No prose or citation fields. Only the locally extracted source reference in its role window can authorize the splice. Copy the graph row and replace the one asserted label, never an earlier tally. A failed gate or lost route abstains; no free rewrite or second attempt.
2. **Recheck (1,536)**: `study_binding.check` gets the new claim and intact links. The verifier sees the normal targeted request plus `evidence_views`, not the old proposal, decision, selected ID or local comparison. In addition to exact selections, observation identity, any endpoint-equivalence check, whole support and string reason, require literal `attribution_supported=true` and `qualifiers_supported=true`. These are separate decisions on result attribution and scientific limits, including meaning-changing omissions. A title alone cannot establish the result. Failure vetoes the entire revision; no qualification is inserted. Neither repair completion is saved as raw text.

Pure inspection, using the original graph finding and the frozen source dictionary:

```python
from medharness import study_binding as sb
plan = sb.role_plan(cfg, node, row, spans, previous)
if plan is not None:
    draft_system, draft_payload, draft_schema, draft_cap = plan.draft
    check_system, check_payload, check_schema, check_cap = plan.recheck
```

Only the request tuples go to `ask`, never the plan. Rebuilding before submission and after verification checks for drift. Native contradictions include a local witness fingerprint. For sanitized replay, retain `accepted`, `error`, `repair`, `candidate_id`, `flags`, `candidate`, `result_ids`, `key`, `orientation`, `orientation_span` and `response={}`. No previous response is consulted. Without the fingerprint, replay requires a trusted frozen graph and spans: IDs alone cannot establish historical bytes. Neither mode proves the semantic judgments or authenticates a forged history. Device-only coverage: `tests/test_role_repair.py`.

### Experimental alternative: propose only the unique locally proved substitution

With all three switches above and `study_binding.proof_splice` literally `True`, step 1 is a local proposal, not a model call. The original `study_check` must have the matching witness stamp. Its contradiction already required distinct source roles, the asserted reference and a shared observation; local reconstruction must yield exactly one admissible substitution in the same source window. No choice is inferred from numbers or presumed benefit. The event records `method=proof_splice` and `usage=None`; step 2 is still mandatory and the verification request is identical to the one that would follow a correct model selection. There is no selector fallback. This does not validate the other facts or correct missing qualifiers. A replay with a newly calculated stamp is a conditional experiment on externally authenticated input, not a native full run or proof of the original check by itself.

## Hypothesis and scope

A generic citation check can overlook a reversed ratio even if every number appears in the excerpts. Asking for the report's ordered arms before the candidate's ordered arms in the same check may expose that mismatch. A mistaken scope objection should still allow a supported recovery. These are hypotheses for coordinator testing. Only scripted behavior was checked here.

On an existing Question-conditioned Study Map configuration with scope synthesis and Reconsider, set `cfg["reconsider"]["result_direction"] = True`. The default is off. Both that key and `cfg["study_binding"]["question_conditioned"]` must be literal booleans set to true. Keep the existing mode, confirmation setting and downstream configuration.

The hook runs inside `reconsider.execute` → `verify` for a selected single-report `RECHECK_VERIFIER` row, after optional title attachment, at the existing `recheck_source` call. It does not alter the menu, selection, rewrite, other callers of verify, or the frozen candidate.

The last scope pool must contain the eligible ID. Both successful decisions in that pass must object to that ID with nonempty reasons. At least one must mention orientation (e.g. reversal, reference arm, numerator, arm order or direction). The cue has no polarity. Even a negated or mistaken objection simply requests proof. No objection text, prior verifier response, question, proposed correction or retained answer enters the source call.

Routing also requires a ratio and an apparent role assertion in the claim. A named reference, an effect-bound contrast or a direct directional comparison can trigger the audit. A bare ratio or preceding list of arm values alone keeps the original request. Routing is deliberately separate from validation so a disputed but insufficiently supported assertion cannot clear when its role witnesses are missing.

## Optional ID selection

Set `cfg["reconsider"]["result_selection"] = True` **in addition** to the two switches above. On exactly the disputed path above, this replaces the copied fields with two choices in the same 1,536-token `recheck_source` call. Missing, false or non-boolean values preserve the original request. An empty menu still goes through selection and cannot clear the dispute.

Use the frozen state just before the call. The request builder and validator are pure. This example assumes the fictional `EVENTS` and `LATE` pair in `tests/test_result_direction.py`, with the result first.

```python
from medharness import reconsider, result_selection

pool = next(e for e in reversed(s.events) if e["stage"] == "scope_pool")
row = reconsider.with_title(s, pool["candidates"][cid])
system, payload, schema, limit = reconsider.source_request(cfg, s, row, check_id=cid)
assert "source_options" in payload
response = dict(source_id="S1", claim_id="C1", same_observation=True,
                orientation="match", supported=True, reason="")
direction = result_selection.validate(payload, response)
if direction == "match":
    line = payload["source_options"][response["source_id"]]["line"]
    result_id = row["spans"][line - 1]
```

- The payload keeps intact `evidence`, `result_lines` and `claim`. Each menu maps IDs to verbatim `role`, `endpoint_context`, `measure` and `estimate` windows. Each triple is `[start, end, text]` with zero-based, end-exclusive Python string offsets in the original evidence line or claim. Source options also carry the one-based `line`. Only verified result positions can supply a source option.
- All six response keys above are required and closed to extras. Choose each ID from its own menu or `"none"`. Both booleans must be explicit. Decide observation identity independently of order. Use `"match"`, `"contradiction"` or `"unresolved"` for orientation. The ordinary whole-claim check retains `supported` and string `reason`. Serialize the payload with `json.dumps(payload, ensure_ascii=False)` and pass `{}` on failure or truncation.
- Validation rebuilds the menus from the original request. Keep that request as the trusted input. No response field supplies text, coordinates or citation history. The return value is orientation alone. A reversal blocks a match even with the scripted response above. Approval also requires whole-claim support, guard, date, scope on that result line and the existing novelty and confirmation checks.

The menu allows at most one option per result line (up to four) and one for the claim. It covers local measure-bound pairs, directional comparisons and a trailing explicit reference in the claim. Earlier tallies cannot supply roles. Labels are single names optionally marked by group or arm. Case and an optional definite article can vary. Aliases, uncertain subjects, competing same-endpoint options, multiple ratios, unsupported intervals, longer labels and paraphrased endpoints can cause abstention. Both selections share one completion. Semantic identity and whole-claim entailment still require verifier judgment. Only neutral scripted checks were run.

## Legacy pure replay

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

Here `response` is a scripted or independently obtained response to **that exact request**. Use an empty dict on error or truncation, as the existing call wrapper does. Earlier response formats fail closed on this path. Serialize the user message with `json.dumps(payload, ensure_ascii=False)`. Omitting `check_id` always yields the original call. The standalone stdlib-only `result_direction.prepare(events, spans, cid, row)` takes the already title-augmented row and assumes the two switches and CHECK action have been verified. It returns the same audited payload or `None` for an unaffected request.

## Legacy audited request and response

The disputed `recheck_source` uses `study_binding._VERIFY + result_direction.INSTRUCTION` and the existing 1,536-token cap. The user payload contains `evidence` in citation order, `result_lines` (1-based positions), then `claim`.

A result position must come from an accepted, error-free, exact-text and exact-citation `report_check` or `study_check` before the pool, with a prior same-report read or map covering the original citations. Missing or conflicting result prefixes give an empty list. Context and titles can help verify identity but cannot supply a result.

This is the scripted pair in `rich_case` in `tests/test_result_direction.py`. Both variants deliberately return generic support and a reassuring orientation even when the reference is reversed.

```python
from medharness import result_direction

tally = "10 in Group Y, 14 in Group X"
comparison = "higher in Group X than in Group Y"
report = ("The recorded outcome was output. At dusk, the counters logged " + tally +
          "; the probability was 40% " + comparison + " (rate ratio, 1.4; interval, 1.1 to 1.7).")
fields = dict(endpoint="output", measure="rate ratio", estimate="1.4", single_result=True)
for ref, expected in [("Group Y", "match"), ("Group X", "contradiction")]:
    claim = (f"The counters logged {tally}; rate ratio 1.4 (interval, 1.1 to 1.7) "
             f"for output, with {ref} as reference.")
    payload = dict(evidence=[report, "The devices were tested indoors.", "Device measurements"],
                   result_lines=[1], claim=claim)
    response = dict(
        source=dict(line=1, quote=comparison, **fields, numerator="Group X",
                    reference="Group Y", basis="directional"),
        candidate=dict(quote=f"{ref} as reference", **fields, numerator="",
                       reference=ref, basis="reference"),
        same_observation=True, orientation="match", supported=True, reason="",
    )
    assert result_direction.validate(payload, response) == expected
```

Every shown response key is required. No extra keys are accepted. Only `source` has an integer `line`. The remaining fields on both sides are strings except for boolean `single_result`. The basis is `ordered`, `directional`, `reference` or `unresolved`. Top-level `same_observation` and `supported` are booleans, `reason` is a string and `orientation` is `match`, `contradiction` or `unresolved`.

## Legacy checks

1. The verifier assigns source roles first, then extracts the roles actually asserted in the claim. Each side must describe one two-arm result. The separate `same_observation` decision compares endpoint, analysis, population, groups and timing independently of orientation.
2. Each short `quote` must select a unique continuous fragment on its own original line or claim, including the role cue and each asserted label once. The validator checks the original text for negation, the endpoint, a single ratio measure and its point estimate. It checks positions around the comparison or reference marker. The listing above cannot witness either role. Both source roles are mandatory. Only a reference-only candidate uses an empty numerator.
3. Arm and endpoint comparisons allow case differences and unambiguous direct parenthetical definitions in the citations, such as `Copper (C)`. An anchored reversal overrides a scripted match. Missing, ambiguous or cross-bound proof yields `unresolved`. The check never derives a role from raw order, favorable direction, values or medians and never computes a reciprocal.
4. A match still requires ordinary source support, local citation guard, date check, a valid scope link to that same line, novelty when applicable and configured confirmation. The existing verdict logs orientation and the matched span ID. A rejected row contributes no citations. Later Writer verification and fallback are unchanged.

In the native scripted replay, Group Y reaches novelty and confirmation. Group X stops after source and scope. Substituting the earlier listing mention of Group Y for the final Group X assertion fails validation. Removing the assertion entirely leaves a neutral listing on the original call.

## Limits and offline check

This checks a scripted contract. Both assignments share one completion. Semantic identity, including what an anaphor denotes and whether a qualification changes the result, still depends on the verifier. Local anchors cannot prove arbitrary prose or authenticate history. Routing can miss disputes. Multiple ratios on one line, repeated or overlapping anchors, nonlocal contrasts, unfamiliar generic subjects or connectors, ambiguous aliases and differing number formats can cause abstention. Separate result lines are individually addressable. The reader limits and truncation behavior are unchanged. Tokenizer fit, live decoding and real histories were not tested.

The simulator stubs the index and all chat calls. Run only the neutral file with sockets denied from the checkout root.

```sh
CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES='' python3 -IBS - <<'CHECK'
import runpy, sys
def deny(event, args):
    if event.startswith("socket."):
        raise PermissionError(event)
sys.addaudithook(deny)
sys.argv = ["tests/test_result_direction.py", "-v"]
runpy.run_path(sys.argv[0], run_name="__main__")
CHECK
```
