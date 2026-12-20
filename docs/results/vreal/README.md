# V-REAL 1.0 handoff

[English protocol and exact V2 prompt](PROTOCOL.md), frozen in `40d205a781e14499eaecdb11e4ca08846674b6d4`. Only `medharness/vreal_verifier.py` is new runtime code. It depends on unchanged P5 direct (`34f4242`), not V1. No default registration, network setup or model loading.

```python
from medharness.vreal_verifier import replay, verify

# items is a fixed list of original P5 input objects. No labels or votes.
manifest = replay(items)  # zero calls; eligible rows are not_run
# For the independent evaluator only: inject an existing one-attempt chat interface.
paired = replay(items, llm=client)  # two fresh requests per eligible case
assert manifest["items_sha256"] == paired["items_sha256"]
for pair in paired["pairs"]:
    v0, v2 = pair["V0"], pair["V2"]
    assert pair["id"] == v0["id"] == v2["id"]
    assert v0["pre"] == v2["pre"]
```

For a verified historical V0 use `replay(items, llm=client, arms=("V2",))` and match **all** pairs externally against the frozen input snapshot. A saved P5 row alone does not certify its input or client configuration. `verify(item, llm=client, arm="V0")` and `verify(item, llm=client, arm="V2")` are available for independent scheduling. Use the same deterministic runtime and a stateless client; the adapter neither retries nor overrides a client's internal retry policy. Never project malformed inputs into valid ones. The caller is responsible for validating original source joins, roles and eligibility before converting data to strings. Output `pairs` are ordered and contain the original P5 diagnostics, token usage when reported, and validation errors; no score, reference label or V1 decision is required.

## CPU contract verification

```bash
CUDA_VISIBLE_DEVICES='' PYTHONPATH=. /home/qiurui96/MedicalHarness/.venv/bin/python -B tests/test_vreal_verifier.py -v
```

10 synthetic tests passed. In the default `item()` fixture, captured V0/V2 requests had 1,260/875 system characters, 282/282 identical user characters and 1,542/1,157 total message characters, with identical schema and `max_tokens=1536`. System length fell by 385 characters (30.6%); this is **not** measured token or latency savings. V0 matched P5 direct exactly. V2 changes the system content, the local mode tag and the prompt character count, not the P5 acceptance parser. Preblocked rows generated zero calls. In a four-item pairing test one invalid input remained present, while all three valid inputs went to both arms, including after a V0 call failure. A 100-percentage result was delivered intact; even a wrong boundary passes if the mock gives a valid affirmative vote. That last test checks the absence of a hidden numerical gate, not clinical correctness.

No actual model, candidate archive, challenge or reference labels were used. These checks cannot establish recovery, false-accept rates, pointer sufficiency, real costs or superiority. The publication recognizer and year validation are inherited, not expanded. Evidence pointers certify legal coordinates, not semantic entailment. Do not infer an isolated cutoff effect from a prompt that changes multiple instructions.
