# S57 offline context binding

After W1 and before native explicit W2, does restoring a missing evidence path
suffice when the optional S56 review is removed? This module prepares the
controlled input. It never runs inference, simulates votes, edits a draft,
fills a claim or role, or approves evidence. A successful binding establishes
readability only. Semantic validity and any downstream effect remain open.

## Interface and trust boundary

```python
from research.observation_store26.map_rebind import prepare

triple, sources, rows, audit = prepare(
    payload, uses, first, prior_complete_sha256, options, evidence
)
```

00 authenticates the signed inputs, original W2 digest and S56 masks, external
IDs, report and candidate eligibility, absence from the original sentence,
exact shared checked result and graph provenance. Only signed source history
may contribute. The W2 digest alone cannot authenticate unused cards, offers
or graph facts. This module receives decoded objects and reads no history.

The first five arguments follow `condition_recovery.prepare`. S57 calls its
empty-offer preflight to replay the ordered W1 card paths and check the original
explicit W2 bytes, then runs its option validator on the real list. This avoids
constructing the optional review. Supply 0–10 options, each with `position`
(1-based), `anchor` (an original non-title source alias there) and `source`
(the complete passage object). Every option must be valid, even if blocked.
Duplicate offers at one position, passage metadata conflicts, or a candidate
already on that position's path invalidate the batch.

`evidence` is a list aligned with the options. Each object has exactly these keys.

- `roles` is a possibly empty list of distinct strings drawn from `population`,
  `intervention`, `comparator` and `conditions`.
- `retained` is a boolean indicating an alternative path already retained upstream.
- `blocked` is a boolean marking a known result, identity or registration passage.

For the same (report ID, exact passage text, anchor) across positions, the role
set and both flags must agree. Role order has no significance. Distinct anchors
are checked independently.

## Selection and outputs

Check each option against the original binding. The first applicable rejection
is `no_roles`, `blocked`, `retained`, `visible` (same report and literal passage
anywhere in the native inventory, including unused cards), or `multiple_reports`
(any original source there belongs to another report). Otherwise append context
in option order, assigning the next S alias on first application. Reuse that
alias only at eligible positions. No addition can serve as an anchor.

Cards stay untouched. Rows retain their count, exact draft text, ordered alias
prefix and ordered distinct report references. Only selected excerpts are added
to their assigned positions. The triple uses the ordinary
`cc.request(payload["question"], sources, rows, explicit=True)` and
`wc.wire("write", *triple)` with the native prompt and schema. Graph metadata
never goes into the request.

| Audit status | Triple | Sources and rows |
| --- | --- | --- |
| `ready` | Native W2 triple | Detached proposed binding |
| `unchanged` | `None` | Detached originals, including for zero options |
| `invalid_input` | `None` | Both `None` for failed validation, replay, pin or invariant checks |
| `over_budget` | `None` | Both `None`. The whole proposal fails the adapter's write budget. |

The audit contains no raw text. `mask` has one bit per validated option.
`actions` lists 1-based `index` and `reason`, with `source_id` only for
`applied`. Invalid batches have an empty mask and actions. Valid batches include
`prior_complete_sha256`. An empty or all-rejected selection stops after original
pin verification. A serialized proposal adds `proposed_complete_sha256`, even
if over budget. In that case all bits are zero and would-be additions receive
`over_budget`. No partial request is returned.

## Synthetic CPU test from the worktree root

```bash
export GIT_ALLOW_PROTOCOL='' GIT_OPTIONAL_LOCKS=0 GIT_NO_LAZY_FETCH=1 CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES=''
python3 -IBS -c 'import os, sys, types, unittest; sys.path.insert(0, os.getcwd()); sys.modules["tantivy"] = types.ModuleType("tantivy"); unittest.main(module=None)' research.observation_store26.test_map_rebind
```
