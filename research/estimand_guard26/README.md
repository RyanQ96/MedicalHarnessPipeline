# S19b · Checked result → Writer (for 00)

The fallback for a paraphrased clause is restricted to a single alphabetic endpoint qualifier
and three immediately following shared words. The combined phrase must occur uniquely before
the identical estimate in both the result and card. Separately labeled CIs are compared by
level and literal lower/upper limits, preserving precision and percent marks. These are
necessary routing criteria only. A proposal still needs independent semantic and delivery
checks. In particular a shared phrase does not imply semantic identity or grammatical fit.
No shipping hook or automatic recovery is provided.

This offline adapter asks whether a qualifier still governs the observation the Writer kept.
The effect and its interval form one observation. A modifier belonging only to an omitted
statistic can disappear with it. No pipeline, client, admission or automatic edit is involved.

## Interface

Use `research.estimand_guard26.review.prepare(state, summary)` with native in-memory
`docs`, `spans` and upstream `events`. Pass the complete Writer `original`, `aliases`,
`excluded_positions`, `uses`, `candidate` and `flags`. Include `first_draft` when present.
The target is always `candidate` (W2 after completion, otherwise W1). Supply every position
in order. The adapter ignores the question, delivered answer, admission and later judgments.

`prepare` returns `status`, `skipped` positions with reasons, and a detached `request`
containing `system`, `data` and a closed JSON `schema` when ready. It replays
`context_witness26.provenance.project` and `Evidence`, including native Writer expansion,
source addresses and checked result/context order. Claims sharing a result span are grouped.
Only a unique matching estimate in the checked result, card and claim routes to review.
All candidate positions remain visible for interpretation. Only the assigned path supplies evidence.

`validate(state, summary, request, reply)` takes the exact request and a parsed JSON object
with unique keys. Give one record per routed claim ID. A negative or unknown record has
`role="none"` and empty `source`, `phrase` and `before`. A material loss needs a specific
role and a unique verbatim qualifier from the identified result and card. Empty `before`
records the finding alone. Invalid or stale replies abstain without a proposal.

Try this invented one-claim example from the worktree root. Importing the fixture first
supplies the test-only stub for the native index dependency.

```python
from research.estimand_guard26.test_review import example
from research.estimand_guard26.review import prepare, validate

state, summary, _ = example()
request = prepare(state, summary)["request"]
reply = dict(case=request["data"]["case"], C1=dict(
    status="material_loss", source="paper1#a1", role="endpoint",
    phrase="first", before="leaf"))
result = validate(state, summary, request, reply)
assert result["proposal"]["insert"] == "first "
assert result["admission"] == "not_run"
```

## Decision boundary

`review_recorded` records supplied judgments, including explicit unknowns. At most one
proposal can survive. It contains the one-based candidate position, original ordered
`uses` and `spans`, zero-based character offset `start` and exact `insert` string.
Removing that string at that offset reverses the suggestion. The insertion must recover
an intact clause in both the result and card, preserving all quantities and other text.
The interface cannot replace prose or citations. Keep the original pending independent
checks of the qualifier's meaning, the revised claim with its sources and the whole answer.

Coverage is deliberately narrow. Native provenance requires a replayable named study and
clean atomic check. Multi-card rows, qualitative findings and unmatched estimates stay
outside review. Supported anchors are a point adjacent to a labeled CI or a literal ratio
estimate. The complete review data budget is 24,000 UTF-8 bytes before the case ID, with
at most ten candidate rows. Oversize inputs fail closed. Repeated estimates, compound
claims, extra quantities, context-only qualifiers and most paraphrases cannot yield edits.
Literal checks cannot establish materiality, role, semantic equivalence or every ambiguity.
A consistently prefiltered summary cannot be detected without an independent original.

## Tests

Run `python3 -B -S -m unittest -v research.estimand_guard26.test_review`.
The tests use invented records and replies only. They exercise grouping, reversible edits,
omitted statistics, unrelated modifiers, unknowns, crossed studies and endpoints, changed
statistics, malformed replies, stale paths and budget refusal. They measure no model quality.
