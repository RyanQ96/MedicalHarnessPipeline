# S36 — separate source companions before W1

This research projection tests whether an overlooked Scope finding supplies
additional material at an explicitly checked result address. It gives Writer
the whole finding as a separate fallible lead. Sharing a line establishes no
claim, arm, endpoint, study identity or independence. Only the retained
finding's check establishes its result pointers.

## Contract

`research.observation_store26.source_companions.project(state, candidates, eligible, selected, retained)`
returns `(payload, aliases, excluded, audit)`. The caller authenticates the
original pre-W1 `State`, signed history and Scope inputs together before use.

- Supply the actual pre-Writer answer and evidence, with sanitized events ending
  before `scope_pool`. Preserve the original `study_map`, `report_check` and
  `study_check` history. Map edges confer no result role.
- `candidates` is the insertion-ordered dictionary of original `{text, spans}`
  rows. `eligible` follows candidate order. `selected` is the ranked list **after
  preservation, before removals**, including challenged and withheld IDs.
  `retained` is its order-preserving safe subset. All three lists have unique IDs.
- Each retained finding must occur exactly once in the answer by exact text
  and ordered path. Extra distinct answer rows may contribute visible sources.
  Only retained single-report U cards with a unique, accepted, unmodified
  result prefix from `scope_records._roles` can anchor another card.
- Malformed lists, ambiguous or malformed findings and invalid source paths
  raise `ValueError`. All candidate and answer paths are checked against
  the supplied documents with `scope_records._validate_sources`. These checks
  cannot establish the provenance or completeness of the supplied history.

## Projection and audit

Consider eligible rows absent from both the selection and the answer. Require
one report, a complete path held in `state.evidence`, at least one exact
result ID shared with an anchor in that report and at least one ID absent from
**all original U cards**. Shared context, text or numbers alone cannot qualify.
Missing evidence withholds the entire lead. Uncertain or repaired checks
cannot supply an anchor. A companion needs no check of its own and gains no
verification status.

All qualifying rows retain their original wording and paths in eligible order.
They neither anchor nor suppress each other. If none qualify or the total
would exceed ten projected singles, return the byte-identical native triple
with an empty audit. Otherwise, `full_writer.project` runs on a temporary
replacement with the rows appended. Existing U IDs, resolved paths and
excluded answer positions stay fixed. Use the complete returned SHA-ordered
alias map since any physical S label may move.

The detached audit contains only additions. Each entry has `cid`, `card`,
`report`, `anchors` and `added`. Anchor IDs follow retained order, their shared
span IDs follow each checked result path, and new span IDs follow the
companion's path. Audit addresses are original span IDs. Keep the audit
outside the Writer payload.

The caller owns fresh selections, native W1/W2, verification and fallback on
the original state. This module changes no runtime path, prompt, schema,
model or generation limit. Its synthetic tests assess projection mechanics
only. Answer quality and cost remain unevaluated.

## Offline synthetic test

Run from the worktree root.

```sh
GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL='' CUDA_VISIBLE_DEVICES='' python3 -IBS - <<'PY'
import os, sys, types, unittest
sys.path.insert(0, os.getcwd())
sys.modules["tantivy"] = types.ModuleType("tantivy")
unittest.main(module=None, argv=["unittest", "-v", "research.observation_store26.test_source_companions"])
PY
```
