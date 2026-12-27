# S62 · Source rebuild

This opt-in research module prepares two requests between question-conditioned
Study Map and verification. It performs no inference, acceptance, scheduling or
runtime configuration changes.

The caller selects one original Map row, confirms it remains unrecovered after
prior checks, excludes any other acceptance or candidate containing the result,
and handles aliases. Keep the original node, row and spans fixed throughout.

## Contract

- `prepare(node, row, spans) -> (request_or_None, audit)` checks the native graph
  round trip and requires exactly `["number"]` from the original witness. One
  numeric abstract result and nonempty, distinct, same-report context must fit
  the native read budgets of 1,600 characters per line and 7,200 per report.
  A `read_ready` request is a Qwen ask tuple with a fixed instruction, only
  `result` and `context` as raw text in witness order, a closed schema and 1,024
  output tokens. The failed wording participates only in native input checks and
  witness resolution. Identical paths and raw lines give identical requests.
- `apply(node, row, spans, reply) -> (check_request_or_None, prop_or_None, audit)`
  reconstructs the path independently. The reply must contain exactly two strings,
  `anchor` and `claim`. Two empty strings mean abstention. The unique verbatim
  excerpt may be the whole result. The standalone claim must differ from that
  line and meet the native 15–620 character bounds. A line with several estimates
  can support a complete contrast different from the failed proposal.
- A shared literal quantity is required. Digit forms are checked against the
  excerpt and linked context, allowing decimal interpuncts. The native reader
  guard also runs on this narrower evidence. Word forms stay with the native
  guard. The full native witness must then return zero flags and exactly the
  original result and context, including any automatic identity attachments.
- `check_ready` returns the unchanged native `study_binding.check_request({}, claim, rs, cs)`
  and a proposal with `text` and result-then-context `spans`. The caller **must**
  run independent native verification and the original full scope pipeline.
  Numeric overlap cannot establish endpoint, arm order, attribution, or whether
  a qualification was lost. The local checks cannot certify those semantics.
- Ineligible inputs yield `skipped`. An empty, malformed or unsafe reply yields
  `abstained`. Neither returns a proposal or a check request.

## Audit and replay

Audits contain status and reason codes. Eligible paths add `result_ids`,
`context_ids` and `source_sha256` over compact UTF-8 JSON of the ordered raw
text array (result first, Unicode unescaped). Only `check_ready` adds
`claim_sha256` over the UTF-8 claim. No prompts, replies or prose are logged.

The API is stateless. Match both ID lists and the source digest across calls
and discard any stale reply. A replacement input that independently forms a
valid graph cannot be distinguished from a new request without that comparison.

## Offline test

Run from the repository root with the isolated environment. The test constructs
fictional ferry spans and exercises the native graph and witness in memory.

```sh
CUDA_VISIBLE_DEVICES='' GIT_NO_LAZY_FETCH=1 GIT_OPTIONAL_LOCKS=0 GIT_ALLOW_PROTOCOL='' python3 -IBS - <<'PY'
import os, sys, types, unittest
sys.path.insert(0, os.getcwd())
sys.modules['tantivy'] = types.ModuleType('tantivy')
unittest.main(module="research.observation_store26.test_source_rebuild")
PY
```
