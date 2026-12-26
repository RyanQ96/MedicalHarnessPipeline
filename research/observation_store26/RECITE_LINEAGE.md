# S37 — an optional comparison after readback

Readback can keep a sentence word for word while reducing its citations to
one report. That can be appropriate for follow-ups or multiple descriptions
of the same finding. S37 tests whether the first Writer should see a choice
to compare all sides when every dropped side has independent support for a
specific result address. The projection makes no judgment about whether the
results answer the same question, agree, disagree or warrant a comparison.

## Inputs and trust

```python
from research.observation_store26.recite_lineage import project

payload, aliases, excluded, companions, repairs = project(
    state, candidates, eligible, selected, retained, recites
)
```

The first five arguments follow the [S36 contract](SOURCE_COMPANIONS.md).
The coordinator authenticates those inputs together with the original
readback history. Supply only a list of `recite` transitions in `recites`.
Each entry has exactly three fields.

- `origin` is a unique nonblank string identifying the original sentence
  across projections. The coordinator supplies this stable ID.
- `before` is the original direct finding with exactly `text` and `spans`.
- `after` is the verified recited finding with the same two fields. Its
  nonblank text must be identical and its ordered path must differ.

Both paths must be nonempty lists of distinct, nonblank original span IDs.
S37 re-splits the cited documents with `scope_records._validate_sources`,
including full-text passages and addresses on unused records. Invalid shapes,
duplicate IDs within a path, repeated origins, changed wording and unknown
or stale sources raise `ValueError`. Replay checks addresses. Only the
coordinator can establish provenance and completeness.

## When a slot changes

S37 first builds a detached S36 projection. It resolves S labels through
the complete returned alias map because a companion can renumber existing
sources. All matches use exact text and the entire ordered path.

1. Exactly one history entry must match a retained native single-report U.
   Distinct origins ending at the same row make it ambiguous. The original
   path must cover two or three reports and the surviving report must be
   one of them.
2. `medharness.relation_witnesses.index` must supply a registered result on
   that U itself. Readback may have changed the result line. Every original
   report must have a registered result and the whole group must pass
   `relation_witnesses.distinct`. These checks cannot prove independence.
3. For each lost report exactly one pair of original SID and retained native
   donor U must qualify. The SID must occur in `before`, in the registered
   results on that U and in the verified result prefix for that exact finding
   from `scope_records._roles`. Two qualifying lines on one card or two
   qualifying cards for one line both veto the comparison.
4. The donor pool is fixed before edits. It excludes comparison targets,
   companions, removed rows, extra answer rows and excluded multi-report
   findings. Every appended address must already be visible on a donor and
   held in `state.evidence`. A missing side or context line leaves the
   entire target unchanged.

For a qualifying U, a conditional reading cue replaces the old summary.
Its current path comes first, then the complete donor paths in order of
first report appearance in `before`, keeping the first occurrence of each
address. No history-only excerpt enters the payload. All other cards, IDs,
source records, aliases, exclusions, companion audit and schema stay as in
S36. With no eligible repair the first four outputs are unchanged.

Keep both audits outside Writer. Each entry in `repairs` records `origin`,
`card`, the surviving `report`, ordered `donors` (each with `report`, `card`
and matching `sid`) and `added` (all appended original SIDs in order).
Repairs follow U order. The original state remains available for fallback.
The coordinator owns native invocation, verification and evaluation. This
research module changes no prompts, defaults, expansion, W2 or validators.

## Offline check

Run the invented paper boat tests from the worktree root.

```sh
CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES='' python3 -IBS - <<'PY'
import os, sys, types, unittest
sys.path.insert(0, os.getcwd())
sys.modules["tantivy"] = types.ModuleType("tantivy")
unittest.main(module="research.observation_store26.test_recite_lineage")
PY
```
