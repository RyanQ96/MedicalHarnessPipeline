# S52 · Plan the requested result before choosing cards

Parent `3d7813982f1c84365bb1abdfbca7712eb6e3ff8e`. This opt-in experiment
changes a single W1 request. Asking for the requested measure and study scope
before card selection might reduce substitutions between nearby results and
unwarranted cross-study interpretations. The writer sees the original cards
and excerpts throughout. Emission order alone cannot establish when it made
a decision.

Only the S51 sentence “Each entry has two fields.” is replaced. The new
contract asks for four fields in order.

| Field | W1 contract |
| --- | --- |
| `focus` | A short noun phrase naming the specific requested outcome or statistic, including distinguishing time or analysis. No finding, unsupported data, instruction or rationale. S52 uses a 96-character maximum to keep this plan short. |
| `scope` | `across_studies` for an interpretation across distinct studies, `within_study` otherwise. Report count cannot decide this. |
| `uses` | The native B card array with its exact enum, order and limits. |
| `text` | The original complete sentence field. |

The first two fields express an unverified plan. Only the cited excerpts can
support the answer. The rest of S51 still calls for direct, fluent prose,
comparisons only when warranted with both sides supported, and no inference
of results from methods. The schema prepends the two fields to both lists,
preserving B's property order `uses, text` and required order `text, uses`.

## Interface

Import `research.observation_store26.result_intent`. Keep the original
`payload` from `full_writer.project`, its separate alias map and two
independently frozen lowercase SHA-256 hex digests. The first covers
`wc.wire("write", wc.WRITE, payload, wc.schema(payload, "B"))`. The second
covers `wc.wire("write", *prior)` where `prior` is the triple from
`requested_result.prepare(payload, native_writer_sha256)`.

```python
request, audit = prepare(payload, native_writer_sha256, s51_writer_sha256)
# For an eligible request, the only outbound W1 bytes are wc.wire("write", *request).
# After a completed, transport-checked W1 reply
native_draft, audit = expand(payload, native_writer_sha256, s51_writer_sha256, draft)
```

Both functions replay S51, including native validation, complete single-report
paths, the native pin and the two original byte budgets. S52 recomputes the
S51 wire digest, checks the pinned instruction and exact B contract against
the input, and applies the same bound to the extended wire.
`len(wire) + wc.CAP["write"] + 1024 <= 32768` is a byte guard. The unchanged
2,048-token generation cap can still truncate a longer reply. A valid new
pair of pins cannot authenticate replaced input, the external alias map or
the provenance of a reply.

- `prepare` returns a detached `(system, body, schema)` and audit. A refusal
  returns `None` and just `status` with value `invalid_input`, `no_evidence`,
  `pin_mismatch` or `writer_limit`.
- `expand` accepts the original JSON content as a string or UTF-8 bytes, or
  a plain decoded dictionary. Prefer raw content for duplicate-key rejection
  and observed key order. A dictionary can only expose its current order.
  A caller decoding first must already have rejected duplicate keys.
- Bad replay or syntax raises `ValueError` for the entire draft. Checks
  include closed objects, exact decoded types, one to ten rows, valid enums,
  array bounds, nonblank focus and sentence, and UTF-8 encodability.
  Scientific meaning, noun-phrase form and compliance with the requested
  order are outside these checks.
- The returned draft retains all sentences, surviving field order, original
  strings and every card occurrence in order. Feed it into the unchanged
  native B path. Plain relation-completion delivery collapses duplicate
  uses before `full_writer.expand`, which by itself rejects repetitions.
  Keep W2, static checks, Local, Whole and fallback intact. This module
  performs no delivery, service calls, routing, repairs or admission.

## Metrics

Both successes carry `status="ready"`, `native_writer_sha256`,
`s51_writer_sha256`, `writer_sha256` and `writer_bytes`. The last two
describe S52. Expansion adds `order_source` (`raw_json` or `decoded_dict`)
and `rows`. Each entry has exactly these keys.

| Key | Meaning |
| --- | --- |
| `position` | One-based sentence position |
| `scope` | Writer's declared enum |
| `focus_length`, `focus_sha256` | Unicode code point count and SHA-256 hex of the exact decoded UTF-8 string, without normalization |
| `emitted_order` | Observed field names in input order, subject to `order_source` |
| `unique_report_count` | Count of distinct complete `record_id` strings on the chosen cards |
| `across_single_report` | True when the writer declares `across_studies` and cites one report |

No row contains prose, aliases or report identifiers. The flag changes
nothing downstream. A digest can link repeated phrases and does not
guarantee privacy.

## Counterexamples and offline checks

- Prism's first report and follow-up concern one experiment. Declaring
  `across_studies` on both reports escapes the single-report flag.
- Loom and Vane are distinct studies published together. Citing their joint
  report triggers the flag even for a supported cross-study statement.
- One dry-panel excerpt gives 0.80 for transmission and 1.25 for haze.
  Assigning 1.25 to transmission passes the native numeric check with the
  same focus digest and same sources as the correct sentence. A direction
  claim citing only a method can also pass that check. These cases still
  require independent evidence review.

The tests exercise 10 singles, 90 ordered distinct pairs and 10 duplicate
pairs under both scopes and two card/path orders, totaling 440 cases. They
also cover all 24 field orders, hostile literals, malformed or repinned
inputs, schema drift and the exact byte boundary. A fixed-reply replay
compares native delivery after erasure with the same ordinary draft,
including W2, Local and Whole request bytes and final bindings. Its
in-memory validator stand-in accepts only the fixed contracts and replies.
No model or external validator ran. The tests demonstrate preservation for
fixed choices. They cannot establish improved selection, scientific accuracy,
resistance to injection or the effect of using more completion tokens.
Wrong ratios, lost qualifications or false study joins would count against
the hypothesis even with perfect field order.

Run from the checkout root in the isolated CPU environment.

```bash
umask 077
export CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES=''
export GIT_NO_LAZY_FETCH=1 GIT_OPTIONAL_LOCKS=0 GIT_ALLOW_PROTOCOL=''
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
python3 -IBS - <<'PY'
import os, sys, types, unittest
sys.path.insert(0, os.getcwd())
sys.modules["tantivy"] = types.ModuleType("tantivy")
unittest.main(module=None, argv=["unittest", "-v",
    "research.observation_store26.test_result_intent",
    "research.observation_store26.test_requested_result"])
PY
```
