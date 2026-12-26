# S23 · Relation review for fixed W2

Research only. Insert once after plain `comparison_completion.apply` and before
`_writer_contract.admit`. No Writer retry, model client, file I/O or state updates.

```python
from medharness import _writer_contract as p
from research.relation_slots26 import adapter

# state.answer still holds the original single-report card inputs.
# payload, aliases, _ = full_writer.project(state)
# uses = [sentence["uses"] for sentence in w1["sentences"]]
args = state, payload, aliases, uses, w2_rows
review = adapter.offer(*args)
sent = review.wire if review else None
value = independent_review(sent) if review else None
out = adapter.validate(*args, sent, value)
checks = p.admit(payload["sources"], out["rows"], payload["question"], native_ask)
```

The caller provides both callbacks. `review` exposes `system`, `data`, `schema` and
the exact `p.wire("local", ...)` bytes for a fresh GPT review (low, seed 0).
Pass the decoded JSON object from that request only. Enforce native transport,
model, finish, duplicate-key and token checks. Pass `None` on failure. Keep the
sent bytes for drift detection. No previous judgments enter either function.

`offer` returns `None` to skip the call. `validate` always returns a dict.
`no_op` returns the input rows and a reason. `proposed` appends only the chosen
missing IDs at one 1-based position. Text, order and original citations stay
fixed. Treat shared input rows as read-only. Always run fresh native static,
Local and Whole checks. Only native admission can decide what survives.

## How proposals work

- Replay native projection and W1 expansion. Use address edges from pre-scope
  `study_map` findings and sanitized `question_links` or `report_links`.
  A slot retains one observation's result and context IDs inside W1. A context
  line can live on another card. Report-wide hints alone cannot attach it.
  Titles, role hints and conflicting context lines cannot become results.
- Rank slots by explicit question links then word overlap with the question.
  Draft observations need no lexical match. Unused results require a native
  link to the question. Each eligible position must cover its original reports
  through original results or linked context and have a possible addition.
  Digit groups absent from its original excerpt text disable that position.
- The reviewer sees the whole draft and selects the exact studies, origins,
  result IDs and six role addresses or abstains. Only selected roles can add
  context. One report contributes at most one side. Shared DOI, PMCID, mapped
  study name or registration blocks pairing. Multiple registrations, duplicate
  maps and excluded publication types suppress a report. No registry is required.

## Limits

One relation, two to eight studies, up to four result lines per side. Supports
shared or opposite directions, descriptive significance contrasts and shared
nonsignificance. Single-arm findings, within-paper comparisons, pooling and
ambiguous independence call for abstention. Independent atomic rows can trigger
review. The reviewer must decline them. Software checks address provenance and
internal consistency. It cannot prove scope, scientific entailment, unreported
overlap or the truth of a confident selection. Missing or conflicting map links
can cost recall. Skip above 64 slots, 64 excerpts or 64,000 serialized data bytes
without truncating evidence. Byte limits do not guarantee token fit.

Run only the invented fixtures from the checkout root with
`python3 -B -S -m unittest -v research.relation_slots26.test_adapter`.
