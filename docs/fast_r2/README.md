# Fast R2 CPU handoff

Run `bash docs/fast_r2/check.sh` from this sparse worktree. It checks the manifest and uses only the new inventory fixture, including a direct comparison to the Fast module in local Git object 523c21f. Set PY to a local Python environment with the project dependencies if needed. No retrieval engine, inference, real data or deployment.

## Interface

Use configs/fast_r2.toml with the existing Harness.run interface. One opt-in field fast.reader_pointers changes the first Reader and any supplement. Their observations contain exactly facet, result and context. Search still belongs only to the first read. Writer receives id plus these fields, the source table, and one facets map restricted to the IDs in the cards. Its obsolete Reader-prose clause becomes an evidence constraint on quantities and conditions. Writer output and both verifier contracts remain unchanged. No placeholders or source sentences are used as fallback answers.

First possible divergence is read. Only the common prefix is guaranteed identical. New evidence choices can change the search decision, later aliases, case sets and verdicts. A used U stays an evidence address. Only D cases may receive a Local verdict. Whole sees only the ordered surviving draft and uses the original safe-residual gate. No old votes are reusable.

## Audit and stops

* fast_summary.reader_pointers=true and atomic_fallback=false apply to R2, including early failures. An invalid or truncated write stops as invalid_write. Unknown calls consume the attempted slot and stop without retry. An invalid supplement can leave primary evidence available under V3 policy.
* fast_static.alternatives is empty. omitted lists units not used in the draft. flags carries static losses, including a static_empty stop before voting. When Local returns a valid ballot, fast_route.without_alternative maps failed draft IDs to their U IDs, including static failures. This records exposure only. Whole decisions and the final retained set are separate.
* The same ordered facet and paths can represent multiple observations that now collapse. The raw lines survive but the Writer may miss a distinction. In the rejection counterexample V3 independently verifies an alternative and retains two positions. R2 retains only one. In the reversed-arm counterexample, both simulated checks falsely accept a wrong pairing. The structural checks alone cannot prevent this.
* Reject any efficiency claim based on fewer supported facts, missing sides, dropped counterevidence, new misbindings, extra empty responses or skipped validation. This package measures no model tokens, quality or wall time.

## Fixed inventory measurements

| Path | Delivered V3 / R2 | Request bytes V3 / R2 | Fabricated reply bytes V3 / R2 | Reserved output |
|---|---:|---:|---:|---:|
| Normal | 2 / 2 | 14516 / 14017 | 765 / 520 | 2944 |
| Conflict | 3 / 3 | 18156 / 17162 | 1159 / 793 | 3584 |

The fixed drafts happen to coincide with the V3 atomic alternatives, so the successful pairs also have identical Local and Whole requests. This isolates serialization on these fixtures. The failure comparison separately exercises the lost recovery path. The real Writer may generate longer prose or fail entirely.
