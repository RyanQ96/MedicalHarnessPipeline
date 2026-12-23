# Scope Guard: offline paired prefix (05)

Run in the independent `parallel-paired` checkout based on `d38f0e9`. This is a single-threaded CPU replay tool. No model client is instantiated. No transport, tokenizers, service control, permission files, export or budget audit. It does not watch or discover other runs.

```sh
export CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
py=~/MedicalHarness/.venv/bin/python
"$py" -IBu tests/test_scope_pair.py -v
"$py" -IBu scripts/check_scope_pair_a1.py
"$py" -IBu scripts/scope_pair.py "$NAME" "$SETTLED_SHA256"
```

The last command is for **one already settled ON observation** staged separately by the coordinator. `NAME` is a single folder name (letters, digits, `_`, `-`) under `data/local/`, not an arbitrary path. Use the independently recorded per-question `settled.lock` digest, not a digest calculated from an untrusted copy. Supply regular files preserving original bytes/order, not links:

```
data/local/NAME/
  settled.lock
  pre-merge.json
  run/manifest.json
  run/traces/<qid>.json
  upstream/requests/NNNNN.request
  upstream/receipts/NNNNN.json
```

All numbered names from 00001 through `posts - len(writer)` must exist. Only bodies from the serial `scope_review` anchor through the last pre-Writer call are read. No starts, service files, raw response envelopes, credentials, or Writer logs are needed. The manifest is assumed to be from the admitted run; this tool checks the experiment shape and source revision, not its independent provenance. Settlement pins trace and pre-merge, not every public receipt byte. Response equality is parsed public JSON plus usage/model/finish; **requests** must match exact bytes, not normalized JSON. A missing, extra, malformed, nonpublic or misordered observation fails closed. Never interpret failure as an invitation to run inference.

## Interpretation

Restore `answer`, `evidence`, `done` and event boundary from pre-merge, and immutable question, plan, rounds, documents and spans from the trace. Check the ordered pool and study nodes and the review-derived facets. Run production `finish` and check-mode `reconsider` with inert role descriptors, then `full_writer.deliver` with an offline backend. Scope serialization mirrors the pinned chat body; Writer uses its production wire. Do not run concurrently: the replay temporarily patches module attributes and restores them on exit.

1. Strictly reproduce the recorded arm through the first Writer request digest (or no-card end), including decisions and the pre-Writer answer/evidence. No invented appeal when there was no objection. All-veto fallback can still enter `recheck_*`.
2. Change only `guard_challenged_fills` on a separate copy. Consume only a contiguous sequence of matching stage **and** bytes. Both returned frontiers stop before the first mismatch, even if the source has later receipts. No lookup/rejoin by hash. `reusable` lists only the checked common observations **after** the captured pool; earlier work is frozen, not re-executed.
3. `triggered` means the ordered scope selections actually differ, not merely that a challenge occurred. `withheld` is OFF minus ON in selection order. `first_changed_request` includes stage changes and one-sided deterministic ends. `same_next_unobserved` is inconclusive beyond that request: Writer request hashes or derived drafts are not public response receipts. `both_ended` denotes termination, not a score or equality claim. `next: null` means that arm ended. At contrast the state is still pre-merge; use `selected`, not `state.answer`, for the proposed IDs.

## Controlled suffix handoff to 00

In the same isolated interpreter, insert the checkout root into `sys.path` before importing. Keep `pair` immutable. The caller must separately control provenance, permissions, budget, model, timing and any external execution. This module **never dispatches**. No past authorization transfers. Each invocation recomputes only local deterministic logic from the snapshot; it does not redo retrieval, planning or inference.

```python
from pathlib import Path
import sys
sys.path.insert(0, str(Path.cwd()))
from scripts.scope_pair import load_fresh, advance, Observation

pair = load_fresh(name, settled_sha256)
front = advance(pair, guard=False)             # OFF; True for an independent ON arm
suffix = []
if front.pending is not None:
    request = front.pending                    # .stage, .raw (exact bytes), .summary()
    # Only AFTER an independently controlled suffix has supplied a public receipt:
    suffix.append(Observation(request, fresh_public_receipt))
    front = advance(pair, guard=False, suffix=suffix)
```

Pass the **whole new arm-local suffix** on every step, indices 1..N, never the old common records. Each receipt has exactly `index, request` (SHA256 hex), `model, prompt, completion, finish` (`stop`), `status` (200), `error` (null), `content` (public JSON string). No reasoning or raw envelopes. Writer stages have the `full_writer_` prefix. Stop on any exception. Only `pending is None` gives a completed state. Paused states are diagnostics, not resumable by directly calling `finish` on them. Replay timings are not model costs.

## Fixed regression

A1 predates the snapshot. Only `check_scope_pair_a1.py` reconstructs its pinned state by offsets in the completed proof-b trace. It verifies the original OFF 00111 bytes and the ON digest from the independent completed `0.meter` (no ON raw body available there). Calls 108–110 match, OFF selects eight and ON four; first different `contrast` SHA256: OFF `c6e27d5c1989d3de6df102a6edfa55808aca5c0e048ebc0b74c72c4047d0d43b`, ON `24a507387534026ff15908b49135baf3b3c251520ea021ef37dad84b2afc92b6`. This tests the fork, not five-question performance or final answer quality.
