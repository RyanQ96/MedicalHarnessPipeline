# W-01 first-write evidence placement

Base commit `3abe9068a65e853e839eed8f7bc4960d25798af1`. The opt-in view follows
`470c02e:medharness/full_writer.py` (SHA256 `72724324…`). Only the first
Writer user message changes. The default is off. P1 requires `enabled=true`,
`order="uses_first"`, `revision="preserve_explicit"` under `[full_writer]`.
Set `inline_card_evidence=true` to enable I. Enabling either outcome-map variant
as well returns the original answer with reason `inline_outcome_map_conflict`
and zero Writer attempts. The direct and map controls remain separate.

## Reproduce on CPU

Run from the session-01-main worktree on devvm24554. The CLI only prints digests
and counts. It has no dispatch option.

```bash
export CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 TOKENIZERS_PARALLELISM=false
py=/home/qiurui96/MedicalHarness/.venv/bin/python
PYTHONPATH="$PWD:$PWD/tests" "$py" -B -m unittest -q tests.test_inline_cards tests.test_outcome_writer tests.test_preserve_revision tests.test_writer_completion tests.test_writer_delivery
"$py" -B -m experiments.inline_cards
```

The pair uses the single signed proof-b trace and its rendering config. Only
`full_writer.original`, `prior_evidence`, question, qid, documents and spans
enter the restored state. Neither arm gets the previous Writer draft, answer,
admission decisions or events. The preflight checks all four recorded control
request hashes against constants. It reconstructs only the first request, both
with the flag absent and explicitly false. No control request is sent.

The separate six-input Dev A regression uses the original pre-Writer findings
and the signed P1 `shared.write.request` bytes. All six match, including the
question that has a different upstream state in proof-b. Total historical inputs
are 29 cards, 62 distinct within-question sources and 91 ordered edges.
The sum of user-message tokens changes from 9,670 to 9,767. These are regression
inputs only. They add no candidates or fresh trials to the proof-b pair.

## Handoff to a separately authorized supervisor

- CPU plan SHA256 `91abebef85df0aff1e0b845b1de71f292f4322290c949cba9d7c2a23c5f6b0d4`.
- CLI stdout SHA256 including final newline `5448f7dad5624aeb9a2fe7dc20a099a48ce5eddcf65767f691fffdeee591714c`.
- The C first request is `872163fe…`. I is `0f1660b3fdf0bf0b9987e16a88d49dd03cc95c288471c2f56e86d8deb14944a1`.
  Both have eight cards, 16 source IDs and 24 ordered edges. The cross-report
  finding excluded in C remains excluded. User-message tokens go from 2,558
  to 2,770 with the pinned Qwen tokenizer. Wire bytes go from 12,554 to 13,554.
  The content count omits the system message, chat template and special tokens.

`experiments.inline_cards.preflight()` returns the plan and digest. The external
supervisor must independently pin this digest before invoking
`candidate(expected_plan=pinned_digest, backend=callback)` once. There is no
automatic network backend. The callback takes `(stage, raw_bytes)` and returns
a fresh public `{finish, prompt, completion, value}` with a parsed JSON value.
It owns permission checks, correct model and template, pre-send context checks
(32,768 including the reserve), durable send intent, receipts, timing, stop on
unknown outcomes, and enforcement against a second invocation. Never retry or
supply historical responses. No permission is embedded in this code.

| Stage | Model and reserve | What to check |
|---|---|---|
| write | Qwen off, 2,048 | Only I reaches the callback. Repeated sources can increase attention to one report. Check for conditions borrowed across cards. |
| complete | Qwen off, 2,048 | The normal flat binding expands the new choices. An omitted card cannot be recovered here. Check direction, scope and strength. |
| local | GPT-OSS low, 3,072 | The static checks and actual local cases are unchanged. A model can still accept a misattribution or reject a valid claim. |
| whole | GPT-OSS low, 3,072 | Review the actual retained combination. Check whether a deletion removed necessary context. |
| export | No model | Compare sentence bindings separately from merged article excerpts. A visible excerpt from a neighboring sentence cannot establish support for this one. |

I alone uses at most four callbacks and 10,240 reserved completion tokens.
Early termination can reduce both. Identical downstream bytes are expected
only for equal intermediate replies. The return includes stages, events with
request hashes and validity, bindings, usage, fallback and reason, plus the
actual `export.render` row. P1 can return the original pre-Writer answer on
failure. Track this explicitly. Missing usage is unknown even when the event
counter shows zero metered calls. Use the supervisor ledger for physical cost.
The synthetic tests exercise decision paths and export. No model effect or
competition score is measured here.
