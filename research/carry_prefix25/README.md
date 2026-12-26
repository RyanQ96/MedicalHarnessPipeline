# Registration carry with a frozen Writer prefix

This measures one citation change between comparison completion (W2) and Local
admission (W3) at `5bbfd79`. It leaves selection, wording, order and defaults
alone. It gives no end-to-end quality estimate. The owner supplies the sealed
inputs, independent wire hashes, fresh transport and any evaluation.

## Public API

```python
from research.carry_prefix25.helper import prepare, run

prefix = dict(state=state, uses=uses, first_draft=first_draft, candidate=candidate,
              w1_sha256=w1, w2_sha256=w2, old_local_sha256=control,
              question_conditioned=True)
plan = prepare(**prefix)
result = run(**prefix, treatment_sha256=plan['treatment_sha256'],
             closure_sha256=plan['closure_sha256'], transport=transport)
```

The source must be question-conditioned Study Map with plain `uses_first`,
`preserve_explicit`, `relation_completion=True`, outcome map off and no prior
carry or other Writer intervention. The helper fixes this route, requires the
literal owner attestation `question_conditioned=True` and rejects a relation
offer. State alone cannot attest which mapper produced it.

* Supply a public `medharness.pipeline.State` sealed before Writer. Keep qid,
  question, native docs and spans, evidence in display order and the original
  pre-Writer answer including cross-report rows. Leave plan, rounds and done
  empty. Keep **all** occurrences of the following events in original order,
  including unsuccessful checks and competing maps. The allowlist in
  `helper._EVENTS` excludes terminal events, provider details and private history.
  * `report_read` carries key, sources and error.
  * `study_map` carries key, sources, error, name, edges, registrations and findings.
  * `study_check` carries key, candidate, result_ids, flags, error, accepted,
    repair, optional candidate_id and response with only the upstream
    `supported` boolean when present. The native suffix check needs this
    provenance. It cannot approve a Writer sentence.
  * `scope_pool` carries only stage.
* Supply normalized `uses` as one ordered list of one or two distinct card IDs
  per W1 position. Supply `first_draft` and the pre-carry W2 `candidate` as lists
  of exactly `{text, spans}` with original span IDs. Both must match native
  expansion position by position. Duplicate IDs within a path are errors.
* Supply three independently recorded lowercase SHA256 hex strings over the
  native request bytes for write, complete and control Local. The helper
  intercepts native admission at its first Local request, before a verdict.
  A control with no Local request cannot be authenticated. The control wire
  omits statically rejected positions, so the owner must seal the entire W2
  candidate independently of that wire.

## Reading the result

`prepare` has no transport. It returns the verified hashes, ordered aliases,
excluded State positions, control and treatment positions in Local request
order, and the native one-based `delta`. Each entry identifies the original
ordered span IDs and exactly one appended identity span ID. Its text is
`state.spans[change['added']]['text']`.

`input_sha256` gives hashes of `vars(state)`, uses and both drafts using UTF-8
of the contract's canonical JSON `line`. The closure hash binds the plan,
locked options, source attestation, ordered alias pairs and treated rows.
`run` rebuilds everything and checks both prepared hashes before any call.

* `no_op` returns the plan and empty requests. No verdict, answer or export
  is inferred from the control.
* Otherwise `transport(tag, raw_bytes)` receives exactly one `local` request
  and, only if native Local retains positions, one `whole` request. Return the
  fresh parsed JSON object matching that request's schema. The caller owns
  duplicate-key rejection during parsing, freshness and metering. Any error
  aborts without retries. A malformed reply cannot trigger fallback.
* `requests` maps actual tags to wire hashes. `flags`, `kept`, `final_indices`
  and `status` come from native admission. Positions refer to W2 even after
  filtering. `retained` lists exactly the carried positions in the final
  indices. Outcome `retained` requires at least one such position. `veto`
  means only unchanged positions survived. `fallback` means no positions
  survived and returns the original pre-Writer answer and evidence.
* Changed runs return answer, evidence and native `export.render` output with
  fixed measurement IDs `measurement` and `fixed-prefix`. The helper checks
  bindings, verbatim excerpts, sentence text and `export.audit`. A line in
  article-level references alone cannot establish position-level retention.

## Isolated checks

From the worktree root run `python3 -IBS research/carry_prefix25/test_helper.py -v`.
The direct test entry point installs an audit hook before package imports and
uses inert stubs for unused HTTP, LLM, indexing and worker imports. All examples
are invented warehouse records. The test pins W1, W2, both Local wires, Whole
and the closure. It uses only in-memory scripted replies.
