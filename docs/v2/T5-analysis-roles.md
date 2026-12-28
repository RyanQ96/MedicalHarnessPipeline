# T5: finding-level analysis roles

T5 is an opt-in full-pipeline candidate, not a postprocessing pass. Supply this JSON as the `spark2.run` `--cfg` value or as `Pipeline(..., cfg=...)`:

```json
{
  "bound_throughput": true,
  "outcome_relations": true,
  "relation_context": true,
  "anchored_synthesis": true,
  "secondary_scope": true,
  "subset_witness": true,
  "scope_binding": true,
  "scope_bridge": true,
  "analysis_roles": true
}
```

Keep T4's defaults for verification, follow-up, anchors, label checking and the identity guard. G1 remains incompatible. Incomplete T5 configurations fail at pipeline construction. Omit `analysis_roles` or set it to `false` to run the parent T4/Q5 path. The runner passes JSON overrides to `Pipeline` and records the resulting configuration in both the per-question record and batch summary.

## Scientific contract

A network may enroll every station, analyze dawn delay only among hill stations, then analyze noon delay across the full network. A later review may both repeat the dawn result and compute a new pooled estimate. Neither enrollment nor the review's wording determines who contributed to the dawn estimate. The pool is not a duplicate merely because the report is a review.

1. **Plan and retrieval.** Each facet describes a requested estimand and source role, including the actual directed comparison, outcome, time, analysis and test as applicable. These facets feed the existing retrieval and follow-up paths. No new retrieval stage or question-specific rules.
2. **Read.** Each finding starts with existing `evidence` IDs for the result, then three short pointers: `method` (analysis population for this estimate), `enrollment` (parent inclusion or assignment), `attribution` (whose finding or summary). Use an empty string when unavailable. One sentence may genuinely serve several roles. Additional supporting lines still fit in `context`. The claim carries all relevant qualifiers, arms, reference, values, direction, uncertainty and supporting detail; there is no second numeric decoding.
3. **Transport.** `card.analysis_roles.estimate` holds the original valid result IDs **before** numeric repair. Other pointers resolve against the same packet or become empty. Valid role lines travel in `evidence` or `context` through verification and export; they do not displace the reader's original context, identity witnesses, T4 arm lines or numeric supplementation. `card.role_sources` is a view of linked section names and verbatim text. A valid ID proves provenance, not semantic applicability.
4. **Map and write.** Each finding displays its own role-to-ID links. The source table prints each linked sentence once per paper without clipping off estimates or qualifications. `other` includes additional context and repairs, not new asserted role assignments. Paper identity is a hint, not a population default. The writer receives only selected cards (all on the existing empty-plan fallback), not other findings from their papers. Prefer direct findings to redundant recaps. Preserve relevant pooled results, secondary analyses, requested interpretations and supported detail. Compare like estimands; do not infer disagreement from differing tests or claim a majority of reports.
5. **Verify.** The existing parallel six-axis check sees the proposed sentence and cited original text in packet order, with section headings and publication types. It does not see reader claims, role assignments, the map, or a generated study label. It must locate each result and check the governing analysis rather than rely on enrollment. Headings and publication types cannot supply numeric support or license edit tokens. Scope objections use T4's existing bounded edit and independent recheck. There is no new role veto. For identical verified prose, prefer a direct source over review-only citations; reuse of a review card alone never deletes a distinct sentence.
6. **Relations, Q5, export.** The relation pass gets the same comparison guidance. Existing secondary-scope routing, subset proposal, independent binding, optional bridge, whole-answer check and rollback remain in place after relations. Submission format and verbatim excerpt construction are unchanged.

## Cost, validation and limitations

The 30 initial / 8 follow-up default reads, six findings per paper, request tags, decoding budgets, retry policy and conditional passes are unchanged. T5 introduces no calls. Actual token counts and routed work can change: especially the map may receive more text. The unchanged model context limit may be a constraint on long reports. Missing or valid-but-misassigned pointers, ambiguous methods, cross-analysis numeric coincidences and paraphrased duplicate recaps remain risks. Do not treat an empty pointer as proof of an unrestricted analysis. Q5 is a limited safety net, not a second extraction pass.

CPU-only command from the worktree:

```sh
PYTHONPATH=/home/qiurui96/MedHarnessRecovery/isolated-verify31-python CUDA_VISIBLE_DEVICES='' python3 -BS -m unittest discover -s tests -p 'test_spark2*.py'
```

`tests/test_spark2_analysis_roles.py` uses scripted clients and fictional reports. It checks real stage requests, runner configuration, independent scope repair, follow-up, source isolation, deduplication, Q5 acceptance/rollback and exported excerpts. It also checks that absent and false flags give identical requests, and that the enabled five-stage contract changes substance without changing request budgets. These tests do not establish model accuracy, competition scores, latency or throughput.
