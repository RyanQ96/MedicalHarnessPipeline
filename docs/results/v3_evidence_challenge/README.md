# V3 / one-call evidence challenge

[Preregistered protocol](PROTOCOL.md), `e131ba6a114df02bf19f67fd1bd5fc84f2b47a15`. New runtime file: `medharness/v3_evidence_challenge.py`. It calls the existing P5 direct path, not V1 or V2. No client creation or automatic experiment.

```python
from medharness.v3_evidence_challenge import replay, verify

# Exact original P5 input list, no labels or votes. No client = preflight only.
manifest = replay(items)
# Evaluation owner only: inject an isolated, one-attempt client with P5's .chat interface.
trial = replay(items, llm=client)  # default V0 and V3, not a cascade
assert trial['items_sha256'] == manifest['items_sha256']
for pair in trial['pairs']:
    assert pair['V0']['pre'] == pair['V3']['pre']
    if pair['V0']['called']:
        assert pair['wire']['V0']['user_sha256'] == pair['wire']['V3']['user_sha256']
```

Use `arms=('V3',)` only against an independently matched V0 snapshot. For the optional neutral arm choose `arms=('V0','V3','V3C')` before running, or run the **entire** identical cohort with `arms=('V3C',)` under matched conditions. Never condition the choice on a prior vote. `verify(item, client, arm='V3')` returns a single row. P5 input form: unique string `id`, unchanged `claim`, `result` and `context` lists of raw strings, integer `report_year`. Caller checks single-report provenance, title vs outcome role and original invalidity *before* conversion; text alone cannot tell a title from a result. Do not reconstruct a clean witness from rejected edges. Retain upstream failures in the scoring denominator.

For a synthetic claim `Among those with score ≥ 40%, 0.5 g gave 9% response at 24 h.` and C1 `Entry required a score > 40%.`, a valid **model reply** is:

```json
{"challenge":{"fragment":"score ≥ 40%","refs":["C1"],"fact":"Entry excluded 40%; the claim includes it.","relation":"conflict"},"status":"unsupported"}
```

The quote anchors the challenge in the **claim**, not a literal-search requirement on the evidence. `refs` serve both the challenge and decision. C alone can refute an entry condition; support requires R and any necessary conditions, not an automatic C. An empty `refs` list is valid only for an explicit `missing` gap. A factual sentence is required even on support. The adapter maps a valid decision through P5's ordinary coordinate and Y checks. V3 rows store `challenge` separately from the P5-style `reason`. Retain response key order when decoding: `challenge` must precede `status`, with `relation` after its evidence. Clients that reorder the reply can invalidate the test. This checks serialization, **not** the model's internal order of thought or independence from its own biases.

## CPU smoke test and accounting

```bash
CUDA_VISIBLE_DEVICES='' PYTHONPATH=. /home/qiurui96/MedicalHarness/.venv/bin/python -B tests/test_v3_evidence_challenge.py -v
```

Eight synthetic tests passed. Captured requests for the same `sample()` (1 R, 2 C, no Y):

| Arm | User chars | System chars | Compact schema chars | Calls per eligible item | Output cap |
|---|---:|---:|---:|---:|---:|
| V0 | 205 | 1260 | 272 | 1 | 1536 |
| V3 | 205 | 1204 | 496 | 1 | 1536 |
| V3C | 205 | 1152 | 496 | 1 | 1536 |

`wire[arm]` measures actual message text and a compact serialization of the passed schema, with hashes; it is `None` if not called. A character is not a token. The schema can affect decoding even if not billed as text. Count actual reported `usage.prompt`, `completion`, `seconds`, missing values and failures separately; mock usage is invented. Default comparison costs two calls per eligible item, not two calls inside V3. A V3-only replacement is one call, not necessarily cost-neutral.

## Decision

Worth **one prospective blind screen**, not integration. Require the predeclared safety/retention gates. Review whether a corrected false accept identifies a genuine incompatible assertion or missing link, not just an absent string, an invalid schema or a blank C count. Check whether supporting pointers actually establish the focused clause and result. If V3 and V3C recover the same cases, do not attribute a win to adversarial wording. If corrections are only unknowns/errors, or supported findings fall on net, stop rather than add lexical vetoes. No inference about year effects on a cohort lacking Y. No claim of real accuracy or cost savings: no model, prior panel or archived votes were used. A model can still mislabel roles, overclaim from digits, or issue an internally consistent but false certificate.
