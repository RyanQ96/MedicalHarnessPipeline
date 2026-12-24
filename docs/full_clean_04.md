# Full pipeline: repeated work on four pinned traces (04, 2026-12-24)

**Keep the original pipeline.** No safe model-call deletion was established. An opt-in CPU-only
cache passes inventory equivalence checks but does not address the dominant cost. No live model,
retrieval, service, GPU or quality evaluation was run. This is not a throughput measurement.

## Reproduction and scope

Base `6b5c4c1033c2378a0538d5bef91f7c047e24b73f`. From the independent checkout, use the local
Python 3.12 venv. The first command requires the seven approved files in their original sibling
locations. The second command uses fictional inventory only and bypasses `Harness.__init__`.

```sh
export CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 GIT_NO_LAZY_FETCH=1
PY=~/MedicalHarness/.venv/bin/python
"$PY" -IB scripts/full_clean_04.py | sha256sum
"$PY" -IB -c 'from pathlib import Path;import sys, unittest;sys.path[:0]=[str(Path.cwd()),str(Path.cwd()/"tests")];import test_full_clean_04 as t;unittest.main(module=t)'
```

Report SHA256 (compact JSON with LF): `63f7d7d4cabd24351c15092aeb7ff140b6c0af841a178a8c8302041e8036555b`.
`slots()` pins intake SHA, uses only the four allowlisted baseline/candidate metadata pairs, verifies
source SHA and ordered stage cuts. Each candidate is prefix + replacement **instead of** original
tail. A1 starts at `scope_pick` (9 usage rows); A3 starts at `full_writer_write` (4); A2/A4 unchanged.
The audit returned the same digest under a seven-read-only-file Python audit hook and the CLI.

| slot | usage rows | prompt | completion | sum usage s | report candidate/usage/accepted | study candidate/usage/accepted | writer input/candidate/final |
|---|---:|---:|---:|---:|---|---|---|
| A1 | 116 | 121717 | 18153 | 3873.403 | 12/6/4 | 11/9/8 | 5/3/3 |
| A2 | 91 | 113345 | 16863 | 3956.929 | 10/5/4 | 12/7/6 | 9/4/4 |
| A3 | 121 | 128672 | 18949 | 4491.223 | 8/5/1 | 13/10/9 | 10/4/4 |
| A4 | 134 | 147601 | 17613 | 4371.606 | 8/0/0 | 17/16/16 | 5/2/2 |
| total | 462 | 511335 | 71578 | 16693.161 | 38/16/9 | 53/42/39 | 29/13/13 |

Baseline: 462 / 514982 / 71784 / 16779.666. Three candidate usage rows are recorded as 0 s.
A1 `scope_pick`, `scope_revision`, `scope_appeal` share public results and token counts across arms
(0.001/0/0 s in replacement); only A3's first Writer has a matching logged request hash across the
replaced tails (0 s in replacement). These are not additional within-run duplicates. Concurrent and
potentially reused rows mean the sums are neither elapsed time nor counts of fresh dispatches.

## What can and cannot be reused

- Only 18/462 candidate usage rows have recorded request SHA256 (16 Writer, 2 contrast), all distinct.
  These are logged protocol fingerprints, not an inspection of raw HTTP. No inference of uniqueness
  for the other 444. No model replies are cached.
- Reconstructed **within slot and stage** 106 visible check argument fingerprints: model, protocol
  pin (system/schema/cap), original ordered serialized payload using trace span text. This assumes
  the pinned code and logged final span mapping; unlogged runtime settings remain unknown.
  A2 `check_sentence` positions 39/46 (one-based) have equal inputs, completion 85/81 and equal
  normalized verdicts. A4 `study_check` 159/161 have equal inputs, completion 156/148 and **different**
  public response fingerprints despite equal acceptance. The two later rows sum to only 24.358 usage s.
  Neither equality of the final decision nor a stable seed guarantees interchangeable replies.
- All 44 `report_read` / `study_map` pairs share ordered physical windows (601 source lines), but one
  reads with the question and the other maps without it, using different instructions/schema/budgets.
  Usage sums 1167.992 vs 6853.967 s. `result_memory` shares 316 of its 476 lines with report reading,
  yet no repeated ordered text window in its 61 batches. Repeated `locate_result` windows lack the
  full claim/context needed to equate requests. Repeated `readback` keys (56 visits, 13 distinct
  slot/key pairs) can have different claim-dependent ranking and evolving state.
- The original first 8 windows per slot go through read/check, merge and optional expansion (0 added
  here), map, then pick. Another 3 per slot follow scope selection. A map needs the fixed lines, not
  the reader verdict. The choice of windows and downstream picks are still gates. A fixed-cost FIFO
  proxy comparing per-wave barriers with same-paper read/check then map gives aggregate savings in
  seconds for first/extra waves: 2 lanes +6.277/−16.817; 3 lanes −8.640/+43.951; 4 lanes
  +13.955/+43.951. Sign changes, contention, missing physical intervals, failure effects and generation
  variability rule out claiming a speedup or silently rescheduling calls. No scheduling change made.

## Default-off CPU experiment

Only `scripts.full_span_cache_04.CachedHarness.run` opts in. Cache keys are complete ordered inputs to
`Harness.spans_of`, not just IDs or hashes. Unchanged original constructor on misses; fresh row dicts
on hits. Scope is one `run` on the owning thread, cleared on success or exception. LRU bound 64 entries;
large or nonstandard documents bypass storage. The original `Harness` and configs are untouched.
Tests cover mutation, passage ordering, content and identity changes, exception cleanup, concurrent
runs on one object, bounds, exact state/evidence serialization using the original lexical selector
with a frozen clock, and audit counterexamples. They are not proof of real answer quality.

`list(t.inventory_benchmark())` in place of `unittest.main(module=t)` measures only CPU materialization:
24 fictional records, 31 alternating paired blocks of 10 fresh runs each, median ms/run on devvm24554.
For 1/2/4 passes: short original 0.302/0.593/1.171 vs cached 0.412/0.500/0.658; long original
1.231/2.477/4.941 vs cached 1.468/1.632/1.906. Miss-only overhead is real. The trace reports 209
selection pool visits and 134 distinct slot/key pairs, **not** 75 proven cache hits; changing fields
can invalidate keys. All recorded select stages sum to 0.616 s and readback to 0.344 s, not an estimate
of total split time. Do not enable by default or count this toward a competition throughput target.
