# Conditional P1 Writer adapter

This CPU-only work covers Answer Generation on one released pre-Writer State.
The question, planning, retrieval, Atomic Findings, verification, scope merge
and subsequent pre-Writer decisions stay fixed. The only intervention is
`pair_guide@cf55a72` or `clinical_measure@55f7cfd` turned on for W1. There is
no upstream run, control spend, model client, launcher, storage or evaluation.
The test results establish the conditional software behavior on invented depots.
They give no evidence about real answer quality, scores, costs or throughput.

## Files and offline verification

Run in `~/MedHarnessCompute/cmp25-w1-paired-offline` on devvm24554.

    sha256sum -c SHA256SUMS
    python3 -I -S -B test_cpu.py

The suite has 30 tests. It requires the permitted local source files listed in
`INPUTS.sha256` relative to MedHarnessCompute. Every consumed science file is
digest checked. The inventory itself is pinned in the test. The library has
no filesystem dependency on any other directory. `PLAN.md` is the original
frozen interface. `paired.py` is the only adapter module.

The test process requires isolated Python with site and bytecode writing off.
It clears the environment, hides accelerators and installs a fail-closed Linux
seccomp filter for sockets, process and thread creation, exec and io_uring
before loading any science code. The audit hook permits only standard library,
test files and pinned input reads, blocks writes and rejects compute imports.
The loader takes native definitions from the allowed files, omitting the HTTP
implementation, retrieval, model classes and CLI. It uses native State,
Harness.spans_of, project, protocol, both completion routes, deliver, verbatim
checks, render and pilot.audit. A strict test double follows the review meter's
closed JSON Schema subset. It fails on unknown keywords. Use the real
Draft202012Validator for a separately authorized integration.

The differential checks compare the unchanged control Writer, the candidate
Writer and the adapter on the same scripted inputs. The first two are separate
test oracles. No control delivery is implemented in the adapter. The tests
also check fixed fictional W1, attempt and export hashes without saving any
messages or replies. Other tests inject source, dependency, option, request,
order, terminal, usage, schema, audit and export mutations. No real data,
receipts, models, service, GPU or publication was involved.

## Loader contract for 00

00 authenticates release provenance and the exact selected package before
calling this module. The Python objects convey the results of those checks.
A digest or a Release object alone cannot authorize a dispatch. The control
commit is `105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d`. The control Writer
SHA-256 is `110598b28fcbe069f5a3ad1c0f6c5137b28f136d00d934f7309aaafa44b2213d`,
also pinned by both candidate CPU controls. The two candidate Writer and
option file digests are the last four entries in `INPUTS.sha256`. Shared
definitions used by the tests matched the control tree byte for byte on
inspection. Git identity and any additional loader dependencies must be
verified independently by 00.

Use a single consistent preloaded medharness namespace. Bind the selected
option module as `science` and load its matching full_writer, pipeline, export,
_writer_contract, comparison_completion and relation_completion plus their
dependencies and jsonschema. The adapter checks module and function identities
during the call. It does no package discovery, patching or provenance lookup.
The caller keeps the loaded code and inputs immutable, with no overlapping
changes in the process. Trusted caller code must provide fresh plain JSON data
and reject duplicate keys and non-finite values on decode.

`paired.run` is keyword only. All arguments are required. See `PLAN.md` for
the exact signature. The authenticated control W1 pin and the independently
frozen selected W1 pin are SHA-256 of native protocol.wire bytes. Do not
reserialize these requests. Both are None only when there are no single-report
cards. A no-op with cards still requires two matching pins. Pin the full
OFF configuration with `paired.digest(cfg)`, including the authentic upstream
settings, models, team_id, submission_id and export.citation_field. The adapter
changes only the selected full_writer flag on a private copy. The injected
transport receives only the step and native bytes. All attempt metadata
relates to this conditional path alone.

### Projection

00 supplies exactly `qid, question, plan, docs, rounds, spans, done, events,
original, prior_evidence` as a JSON dict. Preserve State field values and
list order at the handoff. Pin this whole object with `paired.digest(trace)`
and its ordered event array separately with `paired.digest(trace["events"])`.
Use the pre-Writer answer for original and its evidence for prior_evidence.
Preserve docs and span addresses, including registration anchors used only by
relation completion. All spans must match native sentence addresses. Plan
uses queries, facets and min_year. Rounds are tag/queries objects and done
contains action signature strings. No full trace, downstream answer, terminal
events, verifier vote arrays, private fields, raw replies or history are inputs.

Keep every upstream stage marker in sequence. The stage list is explicit in
`_MARKERS`, `_DETAILS` and `_RESPONSES`. Each event may keep seconds, a public
error indicator and usage with model, prompt, completion, seconds and finish.
For stage-only markers omit all other fields. Keep fields actually present from
the following groups, preserving the values required by the option.

| Stages | Permitted additional provenance |
|---|---|
| study_map | key, name, sources, edges, registrations, findings |
| scope_pool | candidates, eligible, facets, years, new_reports |
| scope_merge | view, selected, relation, fallback, answer, withheld_fills |
| scope_pick | response.ids |
| scope_revision, scope_appeal | response.violations with id and reason |
| contrast | response.left, right, text, kind |
| contrast_check | response.supported |
| dependency_decision | index, removed, reports, reason |
| pair_split, pair_side, pair_relation | spans and response.left/right for split, key and response.supported for side, spans and response.faithful/compatible/kind/basis for relation |
| policy_audit | row, removed, supported, kind, sides |

These limited upstream fields are needed by the native guide. Retain its
explicit error=None for successful decision events. Preserve vetoes and
missing stages faithfully. Fabricating an eligible pair or filling gaps
would change the treatment. 00 must check the released projection against
this contract before any use. The adapter cannot detect a semantically false
but consistently authenticated projection.

### Terminal signatures

The caller's strict transport returns exactly model, status, prompt, completion,
finish and value. Value is the public decoded JSON object. Check the actual
wire model, one completed public assistant response, refusal/tool and private
content handling, and duplicate keys at the transport boundary. The adapter
checks the model, status 200, stop, positive integer token counts, completion
cap, prompt plus cap at most 32768 and exact schema. Context preflight before
a physical attempt belongs to 00. The adapter can verify reported usage only
after the callback returns.

| Attempt | Logical step | Wire role | Completion cap |
|---|---|---|---:|
| W1 | write | write | 2048 |
| W2 | complete | write | 2048 |
| W3 | local | local | 3072 |
| W4 | whole | whole | 3072 |

The adapter accepts only those ordered prefixes with the following outcomes.

| Attempts | Terminal interpretation |
|---:|---|
| 0 | No single-report card or identical W1. No deliver, transport, render or output. The no-op records fallback=None. |
| 2 | no_valid_input after completion. Static checks admit no case. Export the original pre-Writer answer. |
| 3 | local_checked with no survivors or local_unresolved with incomplete or mismatched indices. Export the original. |
| 4 | global_checked with a nonempty ordered residual delivers those positions. Reject-all, bad_indices or residual_unresolved retain the original. |

Complete uses the original relation_completion offer and application when
available, otherwise ordinary explicit completion. The adapter independently
expands the scripted draft, including duplicate card collapse, and reconstructs
each next request with the original helpers. It verifies exact bytes before
each handoff. Static, Local and Whole decisions use the native admission
contract. Schema-valid unresolved indices follow the native fallback rules.
A transport, malformed value, unexpected caught exception, drift, lost event
or failed export produces Abort and no result. Abort.attempts counts handoffs
to the injected callback, including one with unknown usage. The valid field
describes response validation only. 00 reconciles any physical attempts,
including ambiguous starts, before settlement. This code does no retry,
reservation, signing, deny checking or persistent deduplication.

### Reading a changed result

- answer_bytes is the native one-row UTF-8 JSONL serialization including its
  trailing newline. Its export_sha256 hashes the exact bytes. On fallback
  the row is newly rendered from the original pre-Writer State.
- The summary counts eligible cards, unique drafted and admitted cards,
  candidate and surviving positions, exported sentences, linked spans and
  references. The usage totals exclude all upstream work. A zero final count
  can accompany a nonempty fallback export.
- The trace retains ordered terminal call events and a sanitized terminal
  verdict, source aliases, card addresses, position flags and indices, and
  draft, candidate and answer digests. final_indices are one-based candidate
  positions in exported order for an admitted answer. Evidence is the
  accumulated list. linked_by_sentence and linked_evidence come from actual
  final sentence citations. Only additions on an admitted relation position
  count as exported additions. A pair's joint_admitted positions describe
  actual card use. Linked measure sources describe cited excerpts, including
  on fallback. Neither measure establishes scientific correctness.
- trace_sha256 and attempts_sha256 use canonical JSON. Native event times
  vary. The fixed regression hashes therefore cover the deterministic
  attempt metadata and rendered output. No draft prose, completion reply,
  relation vote, verifier defect text or transport envelope is in the trace.

The remaining integration work is 00's release and loader verification,
projection compatibility, real validator and strict transport conformance,
independent authorization, accounting, signing and publication. No live
integration or end-to-end experiment was attempted.
