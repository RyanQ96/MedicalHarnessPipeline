# First-read comparison evidence

Design 068aabe on c871718. Select configs/fast_reader_warrant.toml to opt in. Existing R2 and other configurations are unchanged. The flag requires pointer reading.

```sh
sha256sum -c docs/fast_reader_warrant/SHA256SUMS
PYTHONPATH="$PWD" /home/qiurui96/MedicalHarness/.venv/bin/python -B -m unittest discover -s tests -p 'test_fast_reader_warrant.py'
```

## Isolation

In-memory comparison with the Git parent uses a fresh warehouse fixture, a stub retriever and injected public outputs, through Harness.run and export.render. With identical responses, the disabled and absent flags matched every parent byte. When enabled, both the six-stage path and the path with a supplemental read differed only in the first read's system message. The original question, facets, inventory, line numbers, observation schema and GAP suffix remain intact. The supplement still uses READ_POINTERS. Identical replies yield identical rows, including all links.

| Inventory fixture | R2 | Warrant |
|---|---:|---:|
| Initial read system bytes including GAP | 1130 | 1627 |
| Initial read user bytes | 1098 | 1098 |
| Initial read request bytes | 3517 | 4020 |
| Reserved completions, six stages | 2944 | 2944 |
| Reserved completions, seven stages | 3584 | 3584 |

The extra 497 message bytes can exhaust headroom. An artificial question at the old exact byte boundary reached read under R2 but stopped at read_context_bound before sending the read under Warrant. No input truncation or fallback. Actual token cost, latency and model behavior are unknown.

## Where evidence can still disappear

* A single audit explicitly testing the depot difference can supply its own result and definition. Without it, two original reports can support a descriptive comparison with distinct facets. Neither supplies a test by implication. The test suite shows representability and attribution, not model selection.
* The structural gate drops cross-report observations but accepts a method mislabeled as a result, an unrelated loss measure, or mismatched windows. Injected vetoes protect the other observation. Two false approvals can still export a wrong inference.
* With eight cards already filled, substituting an audit restatement for Yard removes S9 and S10 (scope and result) and adds only S13 to the Writer's visible sources. No quota or automatic displacement protection is introduced.
* With a conflict query, two disjoint results assigned to different facets cannot trigger the existing same-facet conflict path. A deliberately wrong shared facet can trigger it. The new instruction never reassigns a facet programmatically. The search output and therefore actual call count can still change.

No extra stage, Writer intervention, new evidence channel or semantic guarantee. No real inputs, model, service or evaluation used. Stop here for independent review.
