# S51 · Requested scientific results

The only intervention is a 120-word paragraph replacing lines 3–4 of the original
W1 system instruction. It asks for connected prose organized around distinct
requested results and their conditions. The hypothesis is that this reduces
unrelated facts grouped by paper while keeping linked values and qualifiers
together. The remaining instruction, including the illustration, stays intact.

## Opt-in use

Call `requested_result.prepare(payload, prior_writer_sha256)` once before W1.
Use the original projected payload and a trusted, independently frozen lowercase
SHA-256 hex digest of the native B request at `105d398`. The reference bytes are

```python
wc.wire("write", wc.WRITE, payload, wc.schema(payload, "B"))
```

On success the return value is `((system, body, schema), audit)`. Serialize the
detached triple with `wc.wire("write", *request)`. The audit contains only
`status="ready"` and `writer_sha256` of those bytes. On refusal the request is
`None` and the audit contains only `status`, one of `invalid_input`, `no_evidence`,
`pin_mismatch` or `writer_limit`. Both wires must pass `adapter._fits`.
The helper makes no calls to a backend and introduces no new output fields,
decoding, retry or fallback. Keep the original alias map and downstream path.
There is no default integration.

The projection checks reuse `_plain` and `_native`, require a lossless match,
ordered U IDs and a complete, contiguous S inventory. A stale pin detects a
changed binding. A freshly supplied pin for an internally consistent substitution
cannot establish provenance. The external alias-to-span map is outside this API.
No single-report cards means no W1. Title-only paths retain native behavior,
including the downstream `only_title` check.

## Offline falsification

Two fictional optics projections change direction, card order and source order.
For each, the tests compare the complete serialized request outside the edit,
then expand all 12 singles and 132 ordered distinct pairs through the original
`full_writer.expand`. They check ordered, deduplicated paths against the original
fictional span IDs. Other tests cover malformed but repinned inputs, hostile
literal text, punctuation, metadata, stale pins, detached returns and the exact
UTF-8 byte boundary.

Direct expansion rejects repeated IDs. A separate in-memory `full_writer.deliver`
replay uses the native relation-completion setting, which collapses duplicate
ordinary uses before expansion. The test supplies one fixed draft and a stand-in
for the unavailable JSON Schema validator that accepts only that draft and
contract. It compares the bound first draft and next request bytes, stopping
before any completion response.

These checks establish transport and binding preservation for fixed choices.
They cannot establish model uptake, accuracy, citation support or resilience to
prompt injection. A writer that ignored the change would pass. Losing a material
qualifier, blurring studies or giving a comparison without both sides would
count against the hypothesis even with perfect transport.

Run from the checkout root with the offline environment set.

```bash
python3 -IBS - <<'PY'
import os, sys, types, unittest
sys.path.insert(0, os.getcwd())
sys.modules["tantivy"] = types.ModuleType("tantivy")
unittest.main(module="research.observation_store26.test_requested_result", verbosity=2)
PY
```
