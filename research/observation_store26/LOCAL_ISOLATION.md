# S39 · Isolated local Writer checks

This research module changes the grouping of local verification requests at
the `medharness._writer_contract.admit` callback boundary. It has no default
integration, fallback, cache or backend of its own.

## Interface

- `admit(src, answer, question, ask)` returns the native dictionary with
  `flags`, `kept`, `final_indices` and `status`. Supply the native source map,
  ordered rows with `text` and `source_ids`, question and synchronous
  `ask(tag, system, payload, schema)` callback. The callback returns a decoded
  response. Treat the native prompt and schema as read-only.
- `local_inputs(src, answer, question)` returns a list of the same singleton
  payloads in call order. It uses an in-memory callback that collects each
  request and returns no verdict, so Whole never runs. It needs only the CPU
  and performs no I/O or model calls.

Native admission still checks the rows, applies the ten-row limit, assigns
one-based indices before filtering and reverses the valid cases. For example,
if row 2 of four fails, the local indices are 4, 3, 1. Each request contains
only `{"cases": [case]}`, with the original text, index, aliases and full excerpt
metadata. Each payload is copied to protect caller inputs and shared excerpts.
The callback receives the native `local` tag, `ATOM` prompt and `LOCAL` schema.
Using native `wire` preserves the model, settings and per-request limits.

## Decisions and failures

Each returned object must contain only a `sentences` list of length one. The
verdict needs exactly `index` (the requested integer), `supported` (boolean)
and `defect` (string). The wrapper checks each reply against its own request
before concatenation. Two exchanged indices therefore fail even when their
combined counts match. The check operates on decoded objects. Detection of
duplicate JSON keys during decoding remains the callback's responsibility.

A missing, malformed, duplicate or mis-indexed verdict invalidates the entire
local batch. Remaining local requests still run once. Native admission receives
`None`, reports `local_unresolved`, keeps nothing and skips Whole. A raised
exception or interrupt instead propagates immediately, without retry. Native
input errors also propagate.

For complete replies the native local gate gets the concatenated votes.
All-negative votes yield `local_checked` with no Whole call. If anything is
kept, native Whole checks exactly that subset in original answer order once.
Its index checks and residual safety decision still control `final_indices`.

## Cost and limits

Zero valid cases make zero requests. One valid case has the same wire request
as native. For **n** valid cases, the wrapper makes **n** serial local calls
plus at most one Whole call. For n > 0 this adds n − 1 local requests and
repeats the prompt and schema. The local completion ceiling is 3,072 tokens
per call, up to 30,720 across ten calls, excluding Whole. Actual token use
and latency are unmeasured.

Changing unrelated neighbor text leaves a fixed case's local wire bytes
unchanged if its index and excerpts stay fixed. Shared evidence, renumbering,
backend state and Whole can still affect decisions. Synthetic tests establish
request isolation and parity for consistent verdicts. They establish neither
model behavior nor clinical quality.

## Standalone synthetic tests

From the checkout root, with the offline CPU environment set, run

```sh
PYTHONPATH=. python3 -S -B research/observation_store26/test_local_isolation.py -v
```

This loads the sibling module directly and avoids unrelated package imports.
All fixtures describe fictional spools of cord.
