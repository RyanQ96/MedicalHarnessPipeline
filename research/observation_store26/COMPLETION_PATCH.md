# S54 · Quote-anchored completion at Writer W2

**Hypothesis.** Asking for whole sentences can disturb findings that W1 already got right.
Making the Writer name the exact words it needs to change may preserve more supported findings
while still completing comparisons. The control is plain `preserve_explicit` W2 on the same W1
and excerpts. A useful comparison must check both unintended changes and missed corrections.
A low edit count alone establishes neither fidelity nor completeness.

## Boundary

Use `research.observation_store26.completion_patch` only where the caller has certified
`relation_completion` was `off_path`. This replaces the ordinary W2 generation once for **all**
positions. There is no trigger, extra review, prior answer, default change or inference here.

- `prepare(payload, uses, first, prior_complete_sha256) -> (triple_or_None, audit)`
- `apply(payload, uses, first, prior_complete_sha256, reply) -> (rows, audit)`

Supply the exact Writer projection, normalized per-position card lists and ordered expanded W1
rows with `text` and `source_ids`. Both calls reuse the strict projection and path replay checks
from `revision_delta`, including native `full_writer.expand`. The pin is the lowercase SHA-256
hex digest of the bytes from

```python
native = comparison_completion.request(payload["question"], payload["sources"], first, explicit=True)
prior_bytes = wc.wire("write", *native)
```

Verify against a trusted pin. Computing a fresh pin from untrusted inputs cannot authenticate
them. Only after a match does S54 replace the output instruction in `PRESERVE_EXPLICIT` and
build its schema. The entire user message stays byte-identical, including the question, W1
positions and ordered local excerpts. Serialize the detached triple with `wc.wire("write", *triple)`.

A failed prepare returns `None` with `invalid_input`, `pin_mismatch` or `over_budget`. The byte
guard reserves the native 2,048 output tokens and 1,024 margin against 32,768 as in the adapter.
This conservative estimate can reject fitting prompts. It cannot guarantee that a maximum-size
answer fits. The caller enforces actual token limits, successful completion and duplicate-free
JSON decoding at every depth. Bind the sent wire, frozen inputs and reply externally. The old
wire omits card prose, aliases and unused evidence. Equivalent projections can produce identical
W2 bytes, and this stateless API cannot detect a reply taken from another request.

## Position transactions

Return every `sentenceN` in W1 order. Each value is an array of zero to three objects with just
`quote` (1–64 characters) and `replacement` (0–96). For a fictional wind rig, a reply could be

```json
{"sentence1":[{"quote":"always ","replacement":""},{"quote":"The rig","replacement":"At hour 4, the rig"}],"sentence2":[]}
```

Every quote must occur exactly once in the original draft, including overlapping matches.
No trimming, normalization or sequential search is used for matching. Anchor additions to
existing text. An empty replacement deletes the span. Whitespace-only fragments, overlapping
spans and rewrites covering all alphanumeric characters are rejected. Pair and combined no-ops
are checked after NFKC, case folding and whitespace collapse. Disjoint spans apply in source order.

`apply` repeats preparation. Unavailable offers and invalid outer objects, including missing
or extra keys, raise `ValueError`. Key order cannot move a row. A malformed array, bad edit or
failed final check restores **that entire position** to exact W1. An empty array keeps W1 even
if dirty. Changed prose must be printable, single-sentence, end in a period, pass ID and label
screens, retain all `wc.numbers` groups from W1 and pass `wc.issues` on its unchanged path.
Return every row to the caller for normal native admission, including unchanged and rejected
positions. No status in this module grants approval.

## Text-free audit and reversal

A ready offer records `rows`, `prior_complete_sha256`, `prior_complete_bytes`, `patch_sha256`,
`patch_bytes` and `frozen_sha256` over UTF-8 `wc.line([payload, uses, first])`. Apply reports
`status` as `changed` or `unchanged`. Inspect both one-based lists `changed` and `rejected`.
Each entry of `actions` has `index`, proposed `count` (null for a non-array), a fixed `reason`
and `edits`. Only applied rows expose edit metadata. In original order each entry gives
zero-based half-open Unicode code point offsets `start`, `end` in W1 and `new_start`, `new_end`
in the candidate, plus `quote_sha256` and `replacement_sha256` of exact UTF-8 fragments.
To reverse, verify these digests and restore the corresponding W1 slices from right to left,
or use the frozen W1 row directly. The audit alone cannot reconstruct text. Short fragments
may be guessable from hashes, so treat the audit as sensitive.

## Limits and CPU checks

Lexical checks miss meaning. In the fictional tests, swapping the two rigs' outputs or using
30 registered rotors as the analyzed count when only 18 were analyzed passes static checks.
Digit sets lose multiplicity, signs, units and arm assignment. Titles and years can supply
matching digits without supporting a finding. Missing numbers must never be guessed.
A real correction that loses a W1 digit group rolls back. A small change can erase uncertainty,
and leaving one letter untouched can evade the coverage rule. Unicode lookalikes, unusual labels,
abbreviations and embedded numbers can bypass checks or cause false rejections. Case folding
can reject a meaningful change of unit case. Grammar and scientific support still need checking.

Run the isolated tests from the worktree root with the offline CPU environment set.

```sh
python3 -IBS - <<'PY'
import os, sys
sys.path.insert(0, os.getcwd())
import unittest
unittest.main(module=None, argv=["unittest", "research.observation_store26.test_completion_patch"])
PY
```

The tests capture the native local admission request without supplying verdicts. They establish
mechanics only. Signed wiring, inference, full native checks and scientific evaluation are separate.
