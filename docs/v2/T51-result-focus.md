# T5.1 — result focus (opt-in)

**Boundary.** Use the same T5 configuration and add `result_focus=True`. The planner, retrieval, compact reader, source IDs, repair limits and exporter are unchanged. Omit the flag or use `False` for T5. The new flag requires `analysis_roles` and all of its prerequisites; it does not enable them implicitly.

```python
from spark2.pipeline import Pipeline, FailedSynthesis, to_submission

cfg = dict(bound_throughput=True, outcome_relations=True, relation_context=True,
           anchored_synthesis=True, secondary_scope=True, subset_witness=True,
           scope_binding=True, scope_bridge=True, analysis_roles=True,
           result_focus=True)
pipe = Pipeline(llm, retriever=None, reranker=None, cfg=cfg)
# Inside an async driver; frozen is a decoded T5 trace, not a path.
try:
    tr = await pipe.run_from_map(frozen)
    row = to_submission(tr, submission_id='t51')
except FailedSynthesis as exc:
    failed_trace = exc.trace
    raise  # log separately; never substitute the old answer
```

Supply the same non-default T5 runtime options, if any, in `cfg`; the method never imports settings from a trace. It accepts a full saved trace or a first-round-only dictionary with `qid`, `question`, `plan`, `packets`, `cards`. For a full trace only the ordered `reads[*].key` metadata determines the first packet prefix. Later cards and packets are excluded. A follow-up marker without first-read metadata is ambiguous and rejected. If projecting the five keys yourself, **do not** pass combined post-follow-up arrays. Original card order, IDs, roles and packet lines are preserved. The verifier recovers the first six publication types omitted from serialized packets from the corresponding T5 cards. No old map, response, draft, reader output, judgment or audit is used.

The first new call is `map`. Any nonempty `followup_queries` on frozen input fails explicitly, even if the old run searched. Log `exc.trace['map_round1']` for that case. There is no index load, second-round cache or quiet suppression. With retrieval available, `await pipe.run(qid, question)` uses the same synthesis path with normal follow-up. Both return traces; call the actual `to_submission` as above. Frozen timing excludes upstream stages and is not end-to-end throughput.

**Mechanism.** Map groups directly supported results by requested endpoint, with a role, analysis scope, matching conditions and exact card IDs. It has no point quota or general recap slot. The trace exposes these as `map.key_points`; `compare` describes the requested aspect rather than a second conclusion. The writer gets a single optional synthesis field per comparison plus independently cited findings, not a sentence count target. Its citations are constrained to the endpoint. Keep the protocol route and duration, defining eligibility, directed arms, uncertainty and requested pooled tests; do not confuse a factor with a named level or significance with interaction.

The independent source-only verifier adds `level_support` and `effect_difference` to the six original checks, including on recheck. Neither can rescue a failed axis. A covered relationship is left alone. Missing relationships can be inserted beside their support only without a competing synthesis. A misdirected one can only replace its exact tagged synthesis if the other findings retain its sources and numbers. The existing statement and whole-answer reviews must pass; the whole review additionally checks necessity, a single conclusion and unique content. Scope correction retains its independent checks and rollback, with extra removal protections for unique numbers and mapped pooled or interaction findings.

**Limits.** Typed slots constrain structure, not semantic truth. Aliased endpoints, misclassified analyses, omitted source lines or repeated conclusions hidden in findings can still cause errors. Conservative replacement and removal checks may retain a weak summary. A failed first map or empty supported selection cannot yield an unchecked answer. Dynamic schemas and longer verdicts may change decoding cost. No extra mandatory model stage. The CPU tests use only scripted replies; they demonstrate wiring, safety checks, replay isolation and real export, not model quality, timing or competition results.

```sh
PYTHONPATH=/home/qiurui96/MedHarnessRecovery/isolated-verify31-python CUDA_VISIBLE_DEVICES='' python3 -BS -m unittest discover -s tests -p 'test_spark2*.py'
```
