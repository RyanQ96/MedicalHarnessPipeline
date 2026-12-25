# Frozen v1 API · conditional Writer only

Scope starts at a released pre-Writer State and ends at native export. No upstream
execution, scoring, control delivery, replay, storage, launcher or default transport.
Only 00 authenticates the release, projection, configuration and loaded source
identities, selects the single treatment and pins its expected W1 in advance.
This library supplies no permission, signature service or durable deduplication.

## Python boundary in paired.py

- `Release(qid, control_commit, pre_state_sha256, dependency_sha256, cfg_sha256, control_w1_sha256)`
  is a frozen value supplied by 00. Control commit is
  `105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d`. Pins are lowercase SHA-256 hex.
  `digest(value)` hashes compact, sorted-key, finite UTF-8 JSON, with non-ASCII
  intact. Pin the complete projected input, the ordered pre-Writer events array
  separately (including every retained dependency decision), and the full OFF
  config respectively. The control pin hashes exact protocol.wire bytes.
- `run(*, release, trace, option, science, cfg, expected_w1_sha256, transport)`
  accepts a detached JSON dict with exactly qid, question, plan, docs, rounds,
  spans, done, events, original, prior_evidence. Map the last two to State.answer
  and State.evidence. Only pre-Writer provenance may enter. No later answer,
  Writer events, raw messages, votes, private reasoning or receipts. Retain
  structured upstream scope provenance needed by the original guide. 00 owns
  faithful projection. No full historical trace API.
- `option` is exactly `pair_guide@cf55a72` or `clinical_measure@55f7cfd`.
  `science` is the corresponding preloaded medharness option module in one
  consistent caller-loaded package with its native full_writer, State, protocol,
  completion helpers and export. Only the selected boolean is changed on a private
  copy of the pinned plain P1 config (enabled, uses_first, preserve_explicit,
  relation_completion true, outcome_map off). The caller keeps inputs and
  modules frozen for the duration. No module path or data discovery here.
- Rebuild control and selected W1 with pure native helpers. Check each against
  its independent pin, including the no-op case. With no cards both pins must
  be None. Identical bytes or absent W1 return a zero-call no-op with no
  historical output. Changed W1 requires one native deliver invocation using
  its injected backend. Check actual bytes against the predicted request before
  every handoff, including the exact candidate W1 distinct from control.
- `transport(step, raw)` takes the logical step and immutable native bytes once.
  It returns exactly a dict with model, status, prompt, completion, finish,
  value (strictly decoded public JSON). W1/W2 use write and 2048, Local/Whole
  use their own roles and 3072. Require status 200, stop, positive integer
  usage, completion within cap, prompt + cap <= 32768, expected model and
  schema. Only an isolated scripted fake is used here. 00 owns transport,
  physical reservations, context preflight, retries prohibition, receipt/deny
  settlement, hardware, authenticity, signatures and publication.
- `Result(summary, answer_bytes, trace, attempts)` returns compact metadata,
  one native UTF-8 JSONL row, sanitized conditional trace data and ordered
  per-attempt metadata. No-op has None for both output objects. No raw request,
  backend value or vote leaves the adapter. Hash exact answer bytes and canonical
  trace. Identify coverage by positions, actual linked spans separately from
  accumulated evidence, path and residual fallback. No scientific scoring.
  `Abort` carries a fixed failure label and `.attempts` metadata only. A caught
  backend fault is terminal, never a successful fallback.

## Terminal verification and tests

Reconcile the ordered signed release inputs with native events and the derived
verdict. Zero means no_single_report or unchanged bytes (no spend). Two ends
after Complete with no static survivors, three after Local with none kept,
four after Whole with either an ordered safe residual or fallback. Both the
relation_completion offer and ordinary explicit completion use original
helpers. Only nonempty global_checked may replace the original answer.
Check unchanged upstream, citations, verbatim_issues, render and audit.
Use only fictional CPU controls with sockets, new processes and real compute
blocked before science imports. Exercise off path, drift, source mutation,
handoff, both completion paths, vetoes, malformed errors and limits. No real
release, model access, evaluation, persistence or end-to-end claim.
