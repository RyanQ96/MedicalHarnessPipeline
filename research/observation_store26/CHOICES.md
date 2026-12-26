# S24e · Explicit decisions before W1

Import `research.observation_store26.choices as store` for this research arm.
Keep the original pre-W1 state, events, native triple and downstream baseline.
The interface matches `anchors`, including `Review`, `store.base` and
`store._hint`. Only the local review changes. Nothing runs or persists a call.

## One offer

`offer(state, native)` requires an available S24d offer. It preserves that
offer's question, cards, sources, roles and complete `numbers`. An ordered
`data["menu"]` adds up to 16 choices before any reply.

1. Traverse cards and paths in native order. Use only S24d catalog entries
   on that U's result path, or its original path when roles are absent.
   Titles and context-only sources stay excluded. Visit each S at its first
   eligible path. Each (S, original occurrence ID) has one entry with every
   eligible U, even when values repeat.
2. S24e.1 (rank-only): protect the strongest candidate of each `record_id`
   first. Rank remaining candidates by tier, within-report depth and native
   traversal order. Tiers: adjacent CI or P; matching marked number (decimal
   or percent/per mille); other matching number; remaining numbers. For
   admission only, normalize spaces, typographic minus and decimal middle
   dot. Never convert units or values. This is a navigation heuristic and can
   still omit important integers or over-prioritize incidental statistics.
3. Restore traversal order among the first 16 and assign V1 through Vn.
   Each entry gives `id`, `result` (S), `estimate` (original one-based ID),
   `value` (literal), and `cards` (eligible U IDs). Order assigns no meaning.

Card text only affects admission to the menu. Literal coincidences can
mislead, the scanner can miss or misclassify numbers, and the cap can omit
useful results. All original excerpts remain available to W1. A report ID
cannot establish study identity. No relevance or quality claim follows.

## Reply and replay

Supply the decoded object with exactly two required keys.

- `decisions` requires every V key, each with one listed U, `"skip"` or
  `"uncertain"`. All skips and all uncertain are valid. Object order has no
  effect. No question phrase, rationale, numeric value or new path is accepted.
- `labels` is an array of zero to n annotations. An optional annotation
  for a chosen V has all fields, for example
  `{"candidate":"V1","endpoint":"Sparkle","arms":[],"measure":"","analysis":"","time":""}`.
  Use short source literals and empty strings or arrays for unknowns.
  S24d's exact bounds, local windows and arm checks apply. A selection
  without an annotation is a bare reading pointer.

Keep the exact `review.wire` as `sent`. The caller checks transport, finish,
tokens and duplicate JSON keys before decoding to a dict (e.g. use
`object_pairs_hook=full_writer._unique`). On failure use `render(state, native)`.
Both `validate(state, native, sent, reply)` and `render(state, native, sent, reply)`
rebuild the offer independently and compare bytes. Only then are selected
rows replayed internally through S24d with empty `need` and the full catalog,
including omitted neighbors. Equivalent rows yield identical W1 bytes,
guide and schema. The menu and audit never enter W1.

The audit keeps S24d's keys and binding order. `invalid[].row` refers to
the one-based V position. Wrong decisions, duplicate annotations, labels
on abstentions and invalid targeted labels are isolated to that V. A bad
envelope, missing or extra decision keys, oversized array or unaddressable
annotation invalidates the reply. Keep the reply to distinguish skips from
uncertainty. Both yield `abstain` when unanimous. W1 falls back to baseline bytes if
no pointer survives, sent bytes are stale or Writer exceeds its budget.
Invalid input or a prior Writer event yields no request. The original and new local requests
and W1 must each fit `len(wire) + wc.CAP[tag] + 1024 <= 32768`. Menu overhead
can make the offer unavailable. Byte limits cannot guarantee token fit.

## Anonymous fictional loom replay

Run from the worktree root in the offline CPU environment.

```sh
python3 -B -S -m unittest research.observation_store26.test_choices
python3 -B -S - <<'PY'
from hashlib import sha256
from research.observation_store26 import choices as store
from research.observation_store26.test_store import state_for
from medharness import full_writer

state = state_for("Sparkle was 14%.")
native = full_writer.project(state)
sent = store.offer(state, native).wire
reply = {"decisions": {"V1": "U1"}, "labels": []}
print(store.validate(state, native, sent, reply))
for wire in (sent, store.render(state, native).wire,
             store.render(state, native, sent, reply).wire):
    print(len(wire), sha256(wire).hexdigest())
PY
```

Expect one unverified lead on U1, S1, occurrence 1, `14%` at `[12,15)`.
The digests cover serialization only.

| Wire | Bytes | SHA-256 |
| --- | ---: | --- |
| Local | 2828 | `368f58237bbd0f114cbe8642f80e8f95ffe9f6ce3566d03bd7aa69ced3ed5206` |
| Baseline W1 | 3105 | `b75867a5aadfd1740e6f5ddf15b2c8a04f2cb962942a9d59095681c49ad1d05e` |
| Selected W1 | 4048 | `6a09e5b396cfe117f3863e447dba20c9fad7db7dc320597e58e3435af189dab6` |
