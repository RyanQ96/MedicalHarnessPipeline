# Bounded 09 — offline Fast-V3 integration, **not** a launcher

Base `523c21f99fefdff1cc092b1761efbad7b5191bb3`. No changes to batch04, medharness, the service guard or old launchers. Run from the root of this checkout, on 24554:

```sh
export CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 HF_HUB_DISABLE_TELEMETRY=1 TRANSFORMERS_OFFLINE=1
py=~/MedicalHarness/.venv/bin/python
"$py" -IB scripts/bounded09/test_bounded.py -v
"$py" -IB scripts/bounded09/controller.py --n 12 --deadline 120
```

The last command returns one JSON line. To verify, supply the `run`, `manifest_sha`, `parent_sha` and `result_sha` **from that line**, not hashes rediscovered from the directory. For example, an already-created 12-item toy-only run in this worktree:

```sh
"$py" -IB scripts/bounded09/receiver.py \
  --run 82b47e5b324040ba9471648f97d977b4 \
  --manifest_sha b191997eaad4942a86509e5df00061dac93d70346724aaa51effac006a27a016 \
  --parent_sha 42a54720256e77d3d020262efbd92b55416d821d46480725a3923d096a5ff6a2 \
  --result_sha 90276c5b9bad1514ab3c0834940bc62243a4ca5d2bbbe8dccb31ed06e77451b0
```

No real-input option, HTTP client path, GPU calls, real model/index initialization, or persistent service. No `--live`, no warm continuation or automatic retry. A new UUID is one new toy experiment; a reused run directory is rejected. `.runs` is private, ignored, and retained for CLI experiments. Tests create and remove only their UUID directories. Failure is exit 2 for a recorded non-complete case; independent verification of an honestly recorded failure can return `consistent=true,cpu_complete=false`. Missing/corrupt external pins are rejected. No CPU output ever asserts service measurement, throughput acceptance, or authorization. **Do not treat synthetic latency, usage, or valid toy answers as competition data.**

## Integration and invariants

* `contract.py`: one frozen ordered manifest, immutable rows, source tree digest, run nonce, monotonic start and absolute finite deadline. `1 <= N <= 60`, `1 <= deadline <= 3600` (120 default, no auto-extension). Exact toy inputs are derived from N and verified separately by the child and receiver. Config separately bound to ordinary Qwen Fast, keyed whole, V3 result-first reader overlap. Seven stage limits `288,224,1088,640,832,320,192` in plan/screen/read/[supplement]/write/local/whole order. Per-item `7/3584`, run `7N/3584N`. Tests exercise full reservation, queue/width limits, duplicate identities, stale deadlines and invalid stage order. A spent grant is never refunded.
* `controller.py`: single CPU child per cold invocation. No shared model or state across invocations. Parent is the only admission authority. It records and fsyncs every permit/completion or refusal before the ACK on the private pipe. Sequence, manifest, batch, index, question, ordinal, stage, model, request digest, prompt byte bound, exact stage cap, outstanding count, successful reply digest and actual toy usage are bound together. The first failed check is sticky. A lost reply after permission remains an unknown grant; a dispatch logged before rejection is not a confirmed transmission. Timed reads, bounded frames, own-child reap on interruption/deadline; never touches an existing process. The CPU timeout is a failure gate and does not guarantee cleanup, fsync or storage calls finish by the timeout.
* `worker.py`: real `scripts.batch04.runner.execute`, `run_one`, `Broker`, `PublicArchive`, V3 `Harness.run` → `fast_core` → attribution, challenge, writer, local, keyed whole, `render`, `export.audit`, trace creation, public digest seal and metrics. Only Harness initialization/retrieval and the generation transport are stand-ins: deterministic nonmedical tile inventory and schema-shaped synthetic replies. A byte-based fixture counter is **not** tokenization. The toy reaches the real overlap normalization and both legal 6- and 7-stage routes. Half of the items request supplementary retrieval. One item waits outside any Broker slot until a later worker reaches Whole. For N>6 this requires actual rolling replacement. No modification to the scientific path. The CPU factory and backend intentionally cause the stock runner to report `mode=synthetic`, `within_60s=null` (not `false`); the envelope always explicitly denies promotion.
* `receiver.py`: a separate process replays grants without invoking the parent's admission state machine. It binds the control receipts to the actual ordered row set, checks every submit/dispatch/finish triple and chronological permit/completion bracket, verifies raw request/value hashes, model usage, final trace event and ticket linkage, reads the indexed synthetic state, rerenders each delivered export and checks failed rows are empty placeholders. It replays batch04 metrics from the original ledger; the fallback inventory records all N slots, observed and missing traces, per-ticket event lists, refusal, permit, completion, public-file presence and unknown usage even on incomplete runs. Stock metrics and public digests are not sufficient in isolation. `inventory_complete` is distinct from `cpu_complete`; neither is a real service gate. The externally supplied receipt pins are an integrity binding, not signatures or independent proof of physical side effects.
* Clock: the CLI captures T0 before argument processing, manifest generation and child creation. `wall_s` is the unmodified batch04 timer through all joins, ordered exports and public sealing (not the time to final controller verification). Child done, parent exit and receiver preparation are separate timestamps. For a fresh execution with all results present, the CLI still refuses to certify `wall_s/N`. Runner limits are 6 workers, FIFO cap 4, queue 32, wait 900s within the smaller overall deadline. Mamba 20 and >=2048 MiB free and 13% secondary allocator are **frozen requirements only**, not simulated hardware validations.

## Scope and evidence

Nine tests including separate-process round trips and multiple negative subcases. Retained examples for the frozen Python source digest `a735536ee65b5455d539809d37f6437b9fb950d7bac4c947aad9cf88740df8c2`. Values below are local toy artifacts only, no performance claims:

| N | tickets | peak workers/Broker | worker peak RSS KiB | receipt inputs bytes | largest file bytes |
|--:|--:|--:|--:|--:|--:|
| 6 | 39 | 6/4 | 37340 | 224465 | 43307 |
| 12 | 78 | 6/4 | 37804 | 445313 | 86716 |
| 60 | 390 | 6/4 | 38800 | 2215508 | 435328 |

`archive_bytes` includes the named ledger, public, trace, manifest and parent/child files checked before final result serialization, not filesystem overhead, result bytes, total process RSS or a disk reservation. Real model, retrieval, scheduler, archives, CUDA state and competing traffic are **not tested**. The stock runner retains outputs through final join, public files and traces grow with N, independent replay reads them again, and fsync per permit has nonzero cost. No proven upper bound for actual trace sizes, disk space, end-of-run memory or service latency; 60 is a toy count cap, not proof that 60 live items can complete before 3600s. A disk failure even before journal creation can preclude a receipt; any missing receipt must fail independent acceptance. The existing 6-question authorization cannot be reused for a different N.

A future separately approved real integration would need fresh input/assets/config and deadline pins, stable source IDs, original dual-card ownership and guard, every actual POST tied to the original parent/child wire audit and full per-call guard before send, the 09b serialized immediate denial latch, monitor and hardware samples, drained worker and 09c identity-checked native leader stop plus original mandatory cleanup, first-idle and observed/unobserved residual distinction, independent resource release, verified SLA/quality and explicit one-shot approval. None is unlocked by passing these tests. No change to the suspended native grammar work, graph experiments, real services or scientific thresholds.
