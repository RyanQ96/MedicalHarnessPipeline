# 06 · One-question settlement readback

This is a local consistency check for the five IDs and the manifest configuration in
`fresh_five_01.py` (launcher SHA256 at implementation: `177917e8f428e3960b20f2d9f34698d18ccf6c4b3c6f67ea9ec9b02329b7c80b`).
It does not launch or import that file, `readback_fresh.py`, application code, a model or a client.
It never pairs questions, judges an answer, grants permission, or writes an acceptance marker.

## Operator

After the producer reports **settled for that question**, give one immutable, normalized
absolute question directory containing `settled.lock` (not the batch root). No need for a batch
`results.lock`. Do not point it at an active question. Use the directory itself, not a symlink.

```sh
cd /home/qiurui96/MedHarnessCompute/parallel-acceptance
export CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
# Set QDIR to the one finished question directory.
~/MedicalHarness/.venv/bin/python -IBu scripts/accept_settled.py "$QDIR"
```

The script writes only JSON to stdout. To save it, redirect to a **new** file under this
checkout's `data/local/`, never into the input. Preserve the exit code. If independently
available, append `--expected-lock HEX --expected-question HEX` (raw SHA256 of `settled.lock`
from the producer's settled line, and of the original question JSONL including its newline
from the frozen plan, respectively). The checker reads neither the batch nor sibling questions.

- **0 / consistent**: the checked records agree. This includes a legitimate nonempty fallback.
  Read `writer.outcome`, `writer.text_changed`, `scope.fallback` and `stages.fallbacks` separately.
  `delivered_changed` denotes a changed admitted row list, not necessarily changed prose or an improvement.
- **3 / review**: the report is available but has explicit review items, e.g. empty output,
  event errors, an absent optional stage or a normalized/unmatched receipt response. Do not label
  this a successful rewrite. An empty fallback is `fallback_empty`, with `nonempty=false`.
- **2 / rejected**: missing/unreadable seal, malformed/inconsistent data, unaccounted usage,
  unsupported format or a failed check. No answer is returned. Inspect `error` rather than retrying
  against a live directory. An unsupported rendering is not by itself proof of producer failure.

`export.response_str` is the full exported answer with bibliography. `export.sentences` maps to
`export.references` by ID; `ref_excerpt` is rebuilt from the trace. `scope.guard_triggered` means
nonempty `scope_merge.withheld_fills` (true), explicitly empty (false), or field not logged (null).
`withholding_recorded=false` alone does not prove that the guard ran or had no effect.
`cost.latency_seconds` is the producer's single-question monotonic `settled.elapsed`, excluding
shared boot/teardown. `manifest_seconds` is the CLI interval. The request envelope is a clock
sanity check, **not** latency. `trace_cost.seconds`, `llm_seconds` and per-model transport sums
can exceed latency because workers overlap. `cost.by_model` counts actual metered calls and
prompt/completion tokens, not reservations. No rates or per-question boot attribution are
available: USD and cold start are null. No unknown call usage is treated as zero.

## Evidence and limits

- The first file read is the seal, reread at the end. Regular files and real directories only;
  assume a stable local tree, not an adversary swapping files during inspection. Paths embedded in
  JSON are never opened. Check raw trace/export/pre-merge hashes, question/plan identity, clean
  pinned commit, hash of sorted manifest config (A1 plus Guard), index names, errors and counts.
  The seal is not a signature. It does not pin every file. No independent verification of launch,
  external assets, original corpus, batch config, service identity or whether another run existed.
- Upstream: exact 1..N inventories (1–200), start fields, request bytes, model/port, shared receipt
  fields, status/finish, usage multiset against trace, and raw JSON content against plan/explicit
  response fields where available. Parallel order and duplicate usage tuples do not establish
  one-to-one stage identity. Unmatched normalized content goes to review; the rest of the response
  bodies cannot be independently reconstructed. Check trace sums, settlement usage, stage order,
  error summary, captured pool boundary, recorded selection and withheld list. No recomputation of
  pre-merge nodes, selection, guard decisions or counterfactuals.
- Writer: exact 0–4 prefix of write/complete/local/whole; start and meter bytes, model, reservation,
  request digest and usage bound to the trace and seal. Delivery requires checked nonempty admitted
  indices from kept candidates. Fallback requires the actual original answer, never just a reason
  string. The producer stores no Writer request bytes or raw model responses. Digest agreement is
  not wire reconstruction; no replay of Writer decisions. A reconsideration rewrite may change the
  handoff. Do not assume A1's fixed four calls, three searches or STOP on every question.
- Independent export implementation for the observed `record_id` schema: first-use numbering,
  sentence references, ordered deduplicated excerpts, response and bibliography. Cited spans must
  occur literally in the trace title, abstract or corresponding full-text passage. This checks
  neither entailment nor scientific accuracy. Unseen punctuation, bibliography, passage-ID or other
  schema variants may require inspection; exact comparison fails closed. No production renderer
  or audit code is imported.

## Offline test

```sh
~/MedicalHarness/.venv/bin/python -IBu tests/test_accept_settled.py -v
```

Run from the same checkout with the offline environment above. Tests require the sealed sibling
`../e2e-24554/data/proof-b` only. They verify pinned A1 inputs, copy data into disposable directories
under `data/local/`, synthesize the new prefix, Guard, manifest and Writer/settlement records, and
mutate only copies. A1 is test-only; the CLI rejects that ID. The original answer, receipts and trace
are not evidence of a new run. Baseline fixture invariants: 116 calls, 124889 prompt and 18227
completion tokens, 1900.048 s reported elapsed. These are **old fixture values**, not Dev A results.
