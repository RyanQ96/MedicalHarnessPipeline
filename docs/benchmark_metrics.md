# B1: local Grounded Nugget F1 proxy (not official)

This is an offline measurement boundary, not generation, a benchmark registry, or a
submission validator. It scores what `export.render` actually put in `sentences` and
`references`. It never reads traces, internal spans, model outputs before export, or a
corpus. A judge supplies semantic decisions; structural checks **cannot** verify that a
judge found every proposition, correctly interpreted a quote, or respected study identity.

## Administration

Run from the checkout. Use a **new** directory per arm. Lock the identical gold file
and judge tag (including model/revision, settings, or human protocol) across arms.

```sh
python -B -m medharness.benchmark_metrics prepare answers.jsonl gold.jsonl OUT --judge TAG
# Distribute only OUT/pass1.requests.jsonl. Collect one.jsonl.
python -B -m medharness.benchmark_metrics freeze OUT one.jsonl
# Distribute only OUT/pass2.requests.jsonl in fresh contexts. Collect two.jsonl.
python -B -m medharness.benchmark_metrics score OUT two.jsonl
python -B -m medharness.benchmark_metrics compare BASE_OUT OUT
```

* `gold.jsonl`: unique `qid`, `question`, nonempty `nuggets`, optional `conflicts` and
  `excluded_nuggets`. All three lists contain `{id,text}`. `nuggets` contains **only**
  scorable facts. Do not duplicate a target in the exclusion list. IDs can be strings
  or integers and are compared as strings. Extra fields do not enter prompts.
* Gold order fixes the cohort, not answer order. Missing answer rows and empty exports
  remain in macro and recall denominators with zero GN scores and all reference events
  missed. Both skip judging. For an empty request batch supply an empty JSONL file.
  Pass `--fallback-qid ID` repeatedly to flag known fallback exports privately; grade
  the actual submission as usual. There is no inference of fallback from wording.
* Standard ordered `sentence1`, ... entries are authoritative, not the rendered
  `response_str` bibliography. Empty citation lists are allowed but cannot support any
  claim. Malformed inputs (including duplicate IDs, dangling references, placeholders,
  scope or question mismatch) abort instead of dropping rows. This does not verify
  citation publication IDs or the original source of an excerpt.
* Keep `manifest.json`, `freeze.json`, `score.json`, original files, paths, arm names,
  IDs and any crosswalk **private**. Blind reviewers receive only request rows, never
  an arm directory. The administrator must isolate reviewers and ensure judge identity;
  the tag is an attestation, not authentication. Self-hashes detect drift, not malicious
  rewriting. Retain independently the hashes printed by each command. Locks are
  create-only. After an interrupted publication use a fresh directory, not edited locks.

## File and wire adapters

Each requests JSONL row is `{request_id,messages,schema}`. Follow the system message and
return `{request_id,judgment}` where `judgment` is the JSON **object** specified by the
closed schema. All strings must be nonblank. IDs are local, one-based; `0` means no
duplicate or no matching event. Rows may arrive out of order, but each requested ID
must occur exactly once. Identical blind requests share a content hash and need one
judgment. The administrator can shard by request ID and concatenate responses. An
ordinary nonempty export requires at most two calls, independent of target count.

For an injected local Qwen/gpt-oss adapter, use the same rows and call
`medharness.benchmark_metrics.respond(request, model, callback)`. `callback(body)`
receives `model`, `messages` and strict `response_format.type=json_schema`; it must
return a decoded chat-completions mapping with one `choices` entry, `finish_reason`
`stop`, and JSON text in `message.content`. The returned row goes into the same
judgment JSONL. The administrator controls decoding settings and concurrency. There
is no transport, model import, automatic retry, truncation or permissive parser.
Missing, ambiguous, extra, ill-typed or failed judgments are **not** zero scores:
validation fails and no new score is published. Resolve failures before advancing.

## Audit and counting contract

1. `manifest.json` locks the evaluator source, judge tag, exact input byte hashes,
   ordered cases, private reference and target maps, and request hash. Pass 1 sees only
   question, answer sentences and their linked excerpts renumbered by first use.
   Each sentence has claims or an explicit nonclaim reason. A unique exact answer quote
   locates each claim/event. Support requires verbatim evidence from that sentence's
   own linked excerpts. Duplicates point directly to the first equivalent occurrence.
2. `freeze.json` binds the complete typed first judgment set before releasing pass 2.
   Pass 2 sees answer text and frozen claims/events, not support labels, reasons or
   evidence. Scorable and excluded targets are mixed in text-hash order without IDs or
   labels. Require one decision per target in order, with reasons. Supply `groups=[]`
   on any gap. Each positive group must be minimal, complete, co-referential and preserve
   all qualifiers. Distinct sentences can jointly entail a target; unrelated studies,
   partial lists and isolated keyword overlap cannot. A conflict must map to one explicit
   event or zero, not a post-hoc inference from separate results.
3. `score.json` binds both stages and retains pass 2 judgments, per-question counts,
   `covered_by` (target → actual supported mention IDs), `neutral` IDs and `conflicts_by`.
   One grounded witness per canonical claim (earliest supported occurrence) suffices.
   A complete group gets credit only if **every** member has such a witness. Select
   one grounded group per scorable target, shortest then lexicographically smallest
   sorted IDs. `matched` counts the union of its credited claims across targets;
   `covered` counts unique complete scorable targets. Repetitions get no extra credit.

`raw_gnp = matched / raw_output`, where every claim occurrence counts, including
unsupported claims, extras and repeats. For `gnp`, subtract **only** supported occurrences
in a fully grounded excluded group whose canonical claim belongs to **no** complete
scorable semantic group. Never neutralize unsupported occurrences. Exclusions cannot
give credit. `gnr = covered / reference` uses only scorable targets. `gnf1` and
`raw_gnf1` are harmonic means with that recall. A zero denominator gives zero GN
precision/F1. These are claim metrics, not sentence support rates.

`cca_p/r/f1` measure explicit event identification separately on the fixed subset with
reference conflicts. One event can satisfy one conflict once; unmatched occurrences,
including repeats, are FP. Event claims still pay the GN support test. With no reference
conflict, CCA is null, not 0 or 1: report false alarms (mean per negative question,
pooled total and number of affected questions). `pooled.all_cca_*` also includes those
FP when any reference events exist. No T2QS weight is assumed.

Macro averages per-question metrics, including F1, over their defined strata. Pooled
metrics recompute ratios from counts. `compare` reports signed **candidate − base**
deltas for the exact paired cohort, never an intersection; judge, source protocol,
gold bytes and order must match. To run only the fictional tests:
`python -B -m unittest discover -s tests -p test_benchmark_metrics.py`.
