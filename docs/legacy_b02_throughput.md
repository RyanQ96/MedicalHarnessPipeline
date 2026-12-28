# CMP25 B0.2 throughput engineering, 2026-12-28

The transferable part of V2 is independent questions keeping both roles supplied,
plus bounded fanout on inputs already fixed. Legacy generated **fewer** tokens
than A0 on these IDs. Its owner submits one question at a time, and the A100
launch template allows one running request per role. Overlap alone is unlikely
to deliver A0 throughput at that capacity. This iteration changes dispatch only,
behind an explicit API. No new inference, quality score or GPU speed measurement.

## Reproduce on CPU

From the candidate checkout on devvm24554, the first command needs the four
pinned public inputs and the eight sealed public triplets in the sibling trees.
The second needs only source, Python 3.12 and the existing project dependencies.

```sh
CUDA_VISIBLE_DEVICES='' python3 -IB scripts/legacy_budget.py
CUDA_VISIBLE_DEVICES='' /home/qiurui96/MedicalHarness/.venv/bin/python -B -m unittest discover -s tests -p test_legacy_batch.py -v
```

`legacy_budget.py` reads only `../cmp25-r2-00/R2A-final.json`,
`../cmp25-r2b-00/R2B-final.json`, their `r2-first/<qid>/public/` files
`settled.lock`, `bill.json`, `answers.jsonl`, and `../v2-a100-27-00/A0-01/`
`summary.json` and `ledger.jsonl`. It checks SHA-256 from the pinned final
through each seal to bill and export, reconciles usage and checks A0 membership.
Only the answer bytes' digest is needed. No answer or historical prompt is used
for generation or as a gold label.

## Baseline identity and actual control flow

- Science `105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d`. Resolved configuration
  `853149d8c5e68e29f316b05dc311536fe198675a33e3bb46b1cfe373a88e0e2f`.
  `../cmp25-r2b/bench25` at `fa3753b9f493cb2fe1ff53ec085ea0ade0f9d261`.
  `quality.expected` applies the `w15_recheck.toml` chain, complementary
  scope G with challenged fills guarded, confirmed reconsideration, uses-first
  writer, explicit comparisons preserved, relation completion on, outcome map off.
  Upstream greedy seed 25, 900 s timeouts, local ports 32571 and 32572.
  Terminal wire retains its own seed 0.
- `owner25.py` starts the cold clock before preflight. `run06.supervise`
  starts two resident A100 services in parallel. Retrieval and reranking share
  the second device under the owner's 0.13 application memory fraction.
  One row per fresh CLI invocation, `run.workers=1`, settle, collect and
  clear cache, then the next row. Multi-row `medharness/cli.py` already has
  a rolling executor with ordered results. Raising that knob on a single row
  cannot overlap questions. Concurrent `Bill.install` contexts would collide
  on process-wide patches, including nested pool submission and terminal HTTP.
- `../serve_check.py` builds TP1 argv with `--max-running-requests 1` per
  model, context 32,768, total tokens 33,792, prefill chunks 2,048, CUDA
  graphs disabled and Qwen Mamba capacity 8. The pinned `../a100_service_guard.py`
  (SHA-256 `fb6ccdd6c9212aef788d529e60382e7a286366cb78c6fd150f4b24936bbf4493`)
  takes argv from receipts and substitutes ports. This is source evidence.
  The allowed bills do not establish actual runtime argv, kernel occupancy,
  cache hit rate or continuous batch size.
- The two four-question development groups both had four valid exports,
  no unknown usage and no scope or writer fallbacks. Reliability screening
  was off. Quality remains provisional. No official or held-out conclusion.

## Measured legacy budgets

| Group | Calls | Prompt | Completion | Parallel readiness s | Cold to last valid s | Cold s/q | Teardown s |
|---|---:|---:|---:|---|---:|---:|---:|
| R2A | 470 | 518,415 | 72,380 | 176.854 / 155.934 | 7,658.827 | 1,914.71 | 7.309 |
| R2B | 442 | 500,978 | 72,952 | 184.915 / 163.817 | 7,769.484 | 1,942.37 | 7.629 |
| Two cold starts | 912 | 1,019,393 | 145,332 | | 15,428.310 | 1,928.54 | 14.938 |

That is 1.867 valid questions/hour. Two allocated devices for the cold-to-export
interval correspond to 8.57 device-hours, without measuring utilization.

| Role | Calls | Prompt | Completion | Upstream calls | Upstream prompt | Upstream completion | Max prompt / completion |
|---|---:|---:|---:|---:|---:|---:|---:|
| Qwen/Qwen3.5-35B-A3B | 643 | 864,583 | 108,395 | 627 | 824,583 | 104,463 | 9,164 / 1,381 |
| openai/gpt-oss-20b | 269 | 154,810 | 36,937 | 253 | 122,846 | 33,751 | 3,232 / 653 |

| ID in owner order | Elapsed s | Calls | Prompt | Completion | W1 through W4 s | Map completion estimate |
|---|---:|---:|---:|---:|---:|---:|
| W16_EXT_03 | 1,874.974 | 89 | 113,113 | 16,965 | 130.870 | 5,691 |
| W14_EXT_11 | 1,827.094 | 121 | 128,693 | 19,133 | 67.483 | 5,095 |
| W17_EXT_07 | 1,870.999 | 134 | 147,601 | 17,765 | 90.612 | 6,046 |
| W12_EXT_01 | 1,889.509 | 126 | 129,008 | 18,517 | 79.177 | 4,808 |
| W14_EXT_01 | 1,935.219 | 95 | 131,156 | 18,407 | 134.574 | 4,898 |
| W17_EXT_02 | 1,569.282 | 107 | 114,769 | 15,796 | 55.725 | 5,311 |
| W12_EXT_11 | 2,441.774 | 128 | 145,863 | 22,660 | 83.275 | 5,905 |
| W16_EXT_06 | 1,619.617 | 112 | 109,190 | 16,089 | 62.219 | 4,218 |

Total in-question elapsed 15,028.468 s, mean 1,878.559 s. Subtracting
each elapsed time from the corresponding increment in cold-to-export gives
399.842 s outside question clocks. The two first-slot residuals are 191.039
and 199.696 s including readiness. The six remaining gaps sum to only 9.108 s
(range 1.278–2.210 s). Eliminating inter-question gaps alone saves about 0.06%.
Loading inside each CLI is already part of elapsed time.

| Serial terminal step | Role | Calls | Prompt | Completion | Sum of call seconds | Reserved outputs per call |
|---|---|---:|---:|---:|---:|---:|
| W1 write | Qwen | 8 | 19,906 | 2,081 | 256.5082 | 2,048 |
| W2 complete | Qwen | 8 | 20,094 | 1,851 | 232.6343 | 2,048 |
| W3 local | GPT | 8 | 16,423 | 1,980 | 126.5306 | 3,072 |
| W4 whole | GPT | 8 | 15,541 | 1,206 | 76.9431 | 3,072 |

Using the first and last `at` plus the last `seconds` gives approximately
703.935 s of terminal spans, 87.992 s/q, including 11.318 s between calls.
Within those spans Qwen had no request for about 214.792 s and GPT for
500.461 s. These are client gaps. The remaining 14,324.533 s of in-question
time include all upstream work, CPU, initialization and publication. The
880 upstream records lack stage labels and timestamps. Exact upstream idle,
role overlap and the slowest individual upstream stage cannot be recovered.

## Where to schedule

1. Question → Planning → Retrieval. The initial draft feeds expansion and
   further selection. Focus depends on its route. Keep all branches and
   retrieval order. Overlap other questions around these dependencies.
2. Atomic findings. Claim and result memory pools already use three workers.
   Memory batches group by paper with 12 lines / 9,500 characters and 3,200
   output tokens. The report pool has three workers, 7,200 characters per
   report, at most 1,600 per line and up to five proposals per report.
   `report_read` uses up to 1,600 tokens. Its GPT checks use up to 1,536 each.
3. Study binding. The original three-worker map wave waits for the slowest
   report's checks and merge. Every read report is mapped from its numbered
   lines alone, including reports with zero accepted claims. A `study_map`
   uses up to 2,000 tokens. Start it just after that report's read while GPT
   verifies proposals. Keep selection (up to 16), checks, repairs (up to 8),
   supplemental reports (up to 2), and scope promotion (up to 3 with up to 6
   extra checks) at their original barriers. Extra reads also use early maps.
4. Verification and answer generation. Preserve all revisions, appeals,
   reconsideration and their checks. W2 needs W1's concrete draft, W3 needs
   the completed evidence bindings and W4 needs exactly the local survivors.
   This serial suffix remains on each delivered answer's critical path.
   Cross-question work can fill the other role during it.

Seals count **events**, including possible deterministic checks. Examples
include 163 locate_result, 119 result_memory, 89 check_sentence, 86 report_read,
83 report_check, 86 study_map, 89 study_check and 46 study_repair events.

The map estimate is conditional. `legacy_budget.infer_pairs` searches Qwen
ordinals for an initial read wave of at most eight, one Qwen merge, then a
contiguous map wave, and up to three late reads followed by maps. It requires
the same within-question prompt length offset for corresponding reads and
maps, as expected from the common line JSON. There is one matching assignment
per question under these assumptions, yielding 83,100 input and 41,972 output
for maps (38.72% of Qwen output), versus 94,546 and 8,161 for paired reads.
Out-of-order dispatch or an independent supplement can break this inference.
This motivates moving the barrier, without attributing time or claiming that
all those tokens can be hidden.

## How V2 and earlier speed work compare

`../v2-a100-base` at `b1c5eb94a838bc45564a0df23913b41d336919f4` has a
question semaphore in `spark2/run.py`, gathered per-paper reads and later
sentence verifications in `pipeline.py`, and a shared client limit in `llm.py`.
A0 used the same eight IDs with different prompts, topology and measurement
boundaries. Its 2,331.0 s batch (291.4 s/q) and 2,339.5 s process measurement
stop before the final ordered answer flush and exclude service boot. Mean
individual latency was 1,382.0 s, with W17_EXT_02 at 2,330.9 s.

| A0 stage | Successful | Failed | Prompt incl failures | Completion incl failures | Peak in flight | Mean over stage span |
|---|---:|---:|---:|---:|---:|---:|
| plan | 8 | 0 | 6,942 | 7,018 | 8 | 6.27 |
| read | 238 | 0 | 397,198 | 112,035 | 64 | 52.80 |
| map | 8 | 0 | 86,792 | 6,797 | 8 | 4.66 |
| write | 8 | 0 | 19,901 | 2,499 | 6 | 2.41 |
| verify | 33 | 5 | 32,491 | 27,875 | 20 | 3.28 |
| Overall | 295 | 5 | 543,324 | 156,224 | 64 | 22.55 |

Integrating `[sent, end)` over 2,330.921 s of HTTP span gives 2.253 s with
zero calls, 682.109 s with one and 596.703 s with 64. All eight plan calls
overlap. The read span is 850.711 s. Summed overlapping client queue delays
are 54,957.199 request-seconds, including 54,002.455 for reads. The last
1,167.072 s after all non-verify calls finished contain only verification and
its waits. Five length-limited attempts consumed 11,468 completion tokens.
Copying fanout cannot remove a dependent tail. The observed 64 is an HTTP
peak, distinct from the code default of 384 or a server batch size.

Relevant prior source in local history already explored much of this space.

| Commit | What the code tests or implements | Relevance to R2 |
|---|---|---|
| `d9f9443` | Proof timing analysis and hypothetical FIFO study-map scheduling | Timing model, no change to current reader |
| `e047b4b`, `cfbb879` | Batch04 rolling workers, shared admission, isolated legacy transport and separate delivery, Fast six/seven-call variants | Cross-question scheduling has precedent. Fast has different demand |
| `6eb9e91` | In-memory full-path inventory DAG with ordered joins and model queues | Offline inventory replay |
| `3295272` | Exact CPU span reuse | Separate from serving capacity |
| `e02d81d`, `71af4af` | Synthetic A100 capacity probes including Qwen Mamba sizing | Preflight designs, no admitted B0.2 throughput result |

R2's one-row owner did not exercise the rolling scheduler. No measured win
from those experiments can be established from the permitted inputs.

## New opt-in path

`scripts/legacy_batch.py` runs the existing `Harness.run` and
`full_writer.deliver` end to end. Default CLI and configuration are unchanged.

- A finite ordered list (1–116 unique IDs) shares one set of read-only indexes
  and retrievers. A single lock serializes dense search and reranking against
  each other. Every question has independent state, config copy, LLM bindings,
  map futures, tickets and budget. A completed slot immediately admits the next
  question even if an earlier one is still slow. Results export in input order.
- The owner gate also runs before each dual retrieval. The batch harness
  checks the initial and expansion round counts against trace events and
  hashes the pre-merge scope G checkpoint using the old billing projection.
  Each question in the manifest includes these rounds, `pre_merge` and
  `trace_sha256`.
- The optional map executor takes copied lines only after `report_read`.
  `study_binding.bind` and `scope_synthesis._read_extra` consume futures in
  original report order and check exact inputs, paper and source IDs before
  assigning candidate addresses. No speculative selection or answer reuse.
  Setting `map_workers=0` retains the original wave.
- `LLM.chat` passes the already serialized body to a per-question transport.
  The writer backend uses the original `full_writer._local` and validation.
  Both pass through the same per-model FIFO limits, owner gate and exclusion
  check. No permit spans a dependency. Each dispatch is attempted once as in
  metered B0.2, with at most 200 upstream plus four terminal calls per question.
  Default unmetered retries are unchanged.
- The private working directory must be new. `attempts.jsonl` records fsynced
  starts and finishes, including unknown outcomes. A failed request stops new
  admissions and drains admitted work. Missing, truncated or inconsistent
  results invalidate the batch even when the writer catches exceptions.
  A scientific rejection can still preserve the original answer, flagged in
  the manifest. Accept only a completed `manifest.json` after owner validation.
- `ledger.jsonl` joins per-question tickets to events and checks writer request
  digests, model and usage. It is in logical order, with monotonic nanoseconds
  relative to `origin_ns`. Sort by `sent_ns` for dispatch order. Distinguish
  `queued_ns → guard_ns`, `guard_ns → admitted_ns`, durable start overhead,
  and `sent_ns → end_ns` including local validation. `manifest.json` gives
  question start/end, fallback, limits, attempt and token counts, digests and
  time-integrated client occupancy across `[ready_ns, export_ns)`. Its
  `idle_ns` means no outstanding client request. `overlap_ns` counts both
  roles active. Event seconds can overlap and must never be summed as wall time.

## Offline verification

The fixture generates three warehouse questions and mock literature, replaces
resource initialization and the two HTTP boundaries, and blocks real sockets.
It runs real planning, initial and expanded retrieval, focus, result memory,
readback, eight plus three reports and maps, six repair requests per question,
appeal, recheck, completion, local rejection and whole verification of survivors.

Serial `Harness.run` and the new path had **264 requests per arm**, 88 per
question. The test compares raw request multisets per question with repeats,
all state except clocks, and rendered exports. An independent run in separate
Python processes loaded the original `medharness` Python sources from a local
`git archive` of the baseline and the candidate with widths (2, 3, 2, 4) for
(questions, Qwen, GPT, early maps). Both produced the following SHA-256 values
using canonical `_writer_contract.line` encoding.

| Value | SHA-256 |
|---|---|
| Sorted (question, SHA-256 of body) pairs | `41825111ded668fbf9340983147373ca02d0bb2eebc0d0d97422b93e57619798` |
| State array without seconds or elapsed | `decfbe6c4f154475df5d7735123e01a091a1fabb0e6716d3551e27ea0d8e2c6b` |
| Ordered rendered answer array | `228b536e5e22abf5fb7e41e7dc95791b6d5cded61fbbd0d9c7479a3ee21dc4f3` |

The regular test uses (2, 2, 1, 2). Both proposed owner settings below were
also compared to serial requests and independently captured pre-merge hashes.
Event barriers prove rolling refill and map/check overlap. Other tests cover
owner stop before retrieval, caps, duplicate bodies under distinct IDs,
changed inputs, empty proposals, tampered accounting, rejected admissions,
unknown whole response, truncation, fallback, and idle integration. The targeted
CPU suite passed 148 tests. This establishes the scheduling contract on fixed
responses. Live batching can change generations even with the same seed.

## Parent handoff and time budget

This is an in-process API for a newly pinned owner. The old owner hard-pins
the code, one-row loop, serial policy, output roots and historical window.
Keep it intact. The parent owns any later authorized run, pins the candidate
science and runner, verifies the data, environment, imports and service identity,
maintains liveness, exclusion, memory and deadline checks, and owns teardown,
independent acceptance and publication. No server command is added here.

In a fresh isolated process, use the candidate root on the import path and the
same verified data working directory as `run06` (historically `scope-devA-1223`).
Check import origins for candidate `medharness` and `scripts.full_writer_meter`.
The following replaces the single-row loop inside the new guarded supervisor.
`cfg` is the preflight-verified resolved configuration. Both owner callbacks
must **raise** on rejection. `gate()` checks the live owner and services.
`permit(raw)` checks the original request bytes against owner exclusions.
Use a new private output path under an existing owner directory for each arm.

```python
import json
from scripts.legacy_batch import run_batch

pairs = [(qid, json.loads(rows[qid])["info_need"]) for qid in plan["order"]]
report = run_batch(cfg, pairs, fresh_out, guard=gate, permit=permit,
                   workers=2, qwen=3, gpt=3, map_workers=2)
```

Use a clean module path without the legacy `bench25/scripts` package shadowing
the candidate namespace. Do not nest process-global `Bill.install` or
`meter.meter`. The new local journal stores request hashes, without the prior
owner's private raw receipt inventory or independent seal.
Re-pin the new evidence contract or add owner-only capture if required before
any accepted benchmark. Keep all working files private until accepted.

1. Compare the same four approved development IDs, order, machine, services
   and fixed science in fresh cold arms. Control `workers=1, map_workers=0`
   and treatment `workers=2, map_workers=2` both use client caps 3/3.
   Control shares warm retrieval assets within its batch, unlike historical
   R2. Add 2/0 to isolate cross-question effects if needed. Caps are HTTP
   ceilings only. No service setting has been changed.
2. Start the external cold clock before preflight and end at all valid exports.
   Report per-question latency, batch wall, ready-to-export occupancy, tail,
   admissions, delivered throughput, device-hours and release separately.
   Require complete reconciliation, correct ID/order, intact citations and
   local/whole gates, and disclose every failure, fallback and demand change.
   In particular, compare `study_map` wait and call intervals to `report_check`.
   If Qwen already has nearly continuous requests and maps delay later reads,
   examine the 2/0 arm and the end-of-batch tail before attributing any gain.
   Independently rescore final exports and inspect evidence differences before
   adopting. No quality or speed promotion from synthetic results.
3. Budget **2 h 15 min to 2 h 30 min per four-question arm**, roughly
   **4.5–5 h paired** at historical service capacity. R2 actually took
   127.6 and 129.5 minutes. Reserve margin for queueing and changed outputs.

For scale only, the terminal calls delivered 3,932/489.1425 = 8.04 Qwen and
3,186/203.4737 = 15.66 GPT output tokens/s including prompt and transport
costs. Applying these rates to all calls gives 13,484 s Qwen and 2,359 s GPT.
With perfect overlap and a 195 s startup that suggests 112–119 minutes per
group or 3.8 hours for one eight-question cold batch. This is an illustrative
single-lane workload proxy. Different prefill, constrained decoding, guard
costs, contention, output drift and dependency tails preclude a speed bound.

Matching even A0's **warm** 2,331 s batch at old demand needs simultaneous
averages of 46.50 Qwen and 15.85 GPT output tokens/s, plus 437.32 combined
input tokens/s. For eight questions at 120 s/q **cold**, allowing 195 s
startup leaves 765 s and requires 141.69 and 48.28 output tokens/s respectively.
A separate capacity validation would be needed for wider service batching.
For example, three conservative 9,164 + 3,200 reservations exceed the 33,792
pool. The synthetic Qwen ladder also budgets five Mamba slots per request.
No evidence here validates wider service settings, real batching gains or a
120 s/q result.
