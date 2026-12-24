# R2 Pair offline acceptance

Design commit `4d72b3c` on `c871718`. Only `configs/fast_r2_pair.toml` opts in. Supply this config through the existing load_config and Harness.run interfaces. The tests inject an inventory retriever and synthetic responses. No service or run package is needed.

```sh
sha256sum -c docs/fast_r2_pair/PLAN.sha256
sha256sum -c docs/fast_r2_pair/SHA256SUMS
PYTHONPATH="$PWD" /home/qiurui96/MedicalHarness/.venv/bin/python -B -m unittest discover -s tests -p 'test_fast_r2_pair.py'
```

## What changes

The Writer system message and item schema change together. A required leading role keeps one array with a single ten-item cap. The prompt asks for one outcome per result. It permits an explicit pooled result. A relation is optional. The schema alone cannot constrain ordering, distinct units, report membership or prior usage. After ordinary static tests, the additional check can only remove candidates. The original fast_write result holds roles. The local and whole payloads contain no role or previous verdict.

For a schema-valid draft, missing_result or invalid_result_block stops the entire answer. A structurally bad relation instead has its original D key in fast_static.flags with relation_needs_reports, relation_missing_result or repeated_unit. The omitted list still measures Writer mentions. It does not measure verified support. Missing, extra or shifted vote keys cannot pass. W positions may be dense even when D positions contain holes. fast_whole_check.origin records that mapping and fast_summary.delivered records the surviving D keys.

A relation must have its own complete links and independent verdicts. Prior use means the U appeared in a preceding result admitted to Local. Local decisions are simultaneous. The rejection of a detailed estimate cannot confer support or automatically veto a narrower, independently evidenced statement. Whole checks the actual combination. This does not guarantee survival of a detailed result on each side or comparability of the studies.

## What the offline checks establish

The parent module is loaded from Git in memory. Both absent and false switches reproduce the parent wires and export on the invented examples, including the extra-read branch. For matched valid rows, only the Writer wire changes. Reader and all other stages, including both verifier payloads, match byte for byte. This conditional check does not predict the new Writer's output.

| Inventory example | R2 bytes | Pair bytes |
| --- | ---: | ---: |
| Writer system | 1130 | 1044 |
| Writer user | 1218 | 1218 |
| Response format | 433 | 494 |
| Entire Writer request | 3210 | 3185 |
| Compact response for two results and one relation | 329 | 379 |

Compact JSON adds 16 bytes per result and 18 per relation. The 832 completion-token cap is unchanged. Six stages reserve 2944 completion tokens and seven reserve 3584. Tokenization and latency were not measured. Length termination at 832 rejects the draft without retry or U fallback. A ten-item array fits the schema, not necessarily the token budget.

Different facets can support a common direction. Conversely, a carton-return count and a sealed-pallet count under the same facet can pass the structural gate. With a simulated rejection at either verifier the unrelated inference is removed. With two simulated false approvals the incorrect relation reaches export. Links alone cannot prove matching definitions, periods or populations. Results can still be mislabeled, omitted, over-combined or padded. No real questions, model runs, decoding engine, scoring or performance claims.
