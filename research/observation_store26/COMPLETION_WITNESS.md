# S55 · Source witness for explicit W2

S55 proposes a minimal whole sentence for each position that needs a consequential
correction. Choosing the source condition first gives the writer a reason to edit.
Generating the entire sentence lets it fix the grammar around that change.

## Caller contract

- The caller certifies that `relation_completion.offer` returned `None` and supplies
  the frozen Writer projection, W1 card uses and expanded W1 rows. Use the same
  inputs for both calls. Keep native token, finish, local and whole-answer checks
  and fallback with the caller. This module performs no I/O or admission.
- `prepare(payload, uses, first, prior_complete_sha256)` returns
  `((system, data, schema), audit)` when ready and `(None, audit)` otherwise.
  It validates the projection and replays the W1 bindings through `revision_delta`.
  The pin is the lowercase SHA-256 hex digest of `wc.wire("write", *native)` for
  `native = comparison_completion.request(payload["question"], payload["sources"], first, explicit=True)`.
- Use `wc.wire("write", *triple)` for the Qwen request. The user message retains
  exactly the native `question` and `positions` bytes. Only the single
  `completion_patch._NATIVE_OUTPUT` literal in `PRESERVE_EXPLICIT` and the response
  schema change. Each required `sentenceN` has exactly two required strings, in
  generation order `witness` (maximum 180 characters) then `text` (maximum 650).
- `apply(payload, uses, first, prior_complete_sha256, reply)` rebuilds the offer
  and returns `(rows, audit)`. Pass raw JSON as a string or UTF-8 bytes, or a plain
  dict already decoded with duplicate rejection. Raw decoding uses
  `full_writer._unique` at every depth. A dict cannot recover discarded duplicate
  keys. Fields are read by name, positions processed in W1 order.
- An unavailable offer, malformed JSON, duplicate raw key, non-object reply or
  missing, extra or misnamed outer position raises `ValueError` before any row
  can be returned. Otherwise each position stands alone. Only an accepted edit
  changes its text. All other positions retain W1 exactly, even if already
  malformed. Every row keeps a copy of its original ordered `source_ids`.

## Guard

Both empty strings leave the position alone. An edit needs a contiguous verbatim
substring with at least two alphabetic words (Unicode `\w+` tokens passing
`isalpha()`). It must occur once across the assigned excerpts' original `text`
fields, including overlapping occurrences. Matching preserves all characters
and spacing. A title view alone cannot supply a witness. Metadata, draft text,
card text, other positions and joins across excerpts supply no matches.

The whole proposed sentence goes through `completion_patch._sentence_error`.
Changed sentences must also have balanced parentheses in reading order and no
doubled opening or closing parentheses, even with intervening whitespace.
These checks use NFKC for syntax only and never relocate a witness.

Preserve W1's numeric groups. Every new Writer digit group must occur in the
witness. Also scan the original excerpt in context and require each new numeric
token to fit wholly inside the matched interval. This rules out borrowing the
`4` from `42` even if a separate `4` occurs elsewhere. Numeric comparison handles
NFKC, comma thousands, decimal trailing zeros and the Writer's middle-dot
percentage convention. The span check keeps an attached exponent with its
mantissa. These are set comparisons. They cannot establish multiplicity, sign,
unit, direction or which quantity belongs to which result.

**A match establishes location only.** A unique passage about allocated bins
can still accompany a sentence about analyzed bins. Invented qualifiers,
swapped values, lost nonnumeric facts and awkward prose can pass. The caller
must submit the complete candidate, including retained rows, to native checks.

## Audit

Both calls use the same top-level keys. All digests are SHA-256 hex strings.
No action includes reply text, quoted text, rejected digests or source metadata.

| Key | Meaning |
| --- | --- |
| `status` | Preparation returns `invalid_input` for failed validation, replay, encoding or system contract, `pin_mismatch` for unequal native digest, `over_budget` if `witness_bytes + wc.CAP["write"] + 1024 > 32768`, or `ready`. Application returns `changed` if any edit applied, otherwise `unchanged`. |
| `rows` | W1 position count. |
| `prior_complete_sha256`, `prior_complete_bytes` | Verified native write wire digest and byte count. |
| `frozen_sha256` | Digest of UTF-8 `wc.line([payload, uses, first])`. The native pin omits unused material. The caller can compare this digest to detect drift there. |
| `witness_sha256`, `witness_bytes` | Digest and byte count of the entire S55 write wire. |
| `changed`, `rejected` | Ordered lists of 1-based applied and invalid positions respectively. |
| `actions` | One object per position in W1 order, each with `index` (1-based) and `reason`. |

Preparation leaves all three lists empty. Counts and digests are `None` for
`invalid_input` and `pin_mismatch`. Only `applied` actions also contain
`sentence_sha256` for the complete UTF-8 sentence and a `witness` object with
`source_id` (assigned S-id), `start`, `end` (zero-based, half-open Unicode code
point offsets in that original excerpt) and `sha256` for the UTF-8 substring.

| Action reason | Effect or first failure |
| --- | --- |
| `applied` | Replace the entire sentence and include the index in `changed`. |
| `unchanged`, `no_op` | Both fields empty, or S54 finds text equivalent to W1 after normalization. Neither enters `rejected`. |
| `field`, `incomplete` | Wrong field names, shape or types, or exactly one empty string. |
| `witness`, `length` | Too few lexical words or witness over 180, or sentence over 650. |
| `missing`, `ambiguous` | No eligible match or multiple matches. |
| `format`, `identifier` | S54 sentence format failure, or a disallowed label, identifier or new embedded digit token. |
| `lost_number`, `static` | Lost W1 numeric group or full token, or a native `wc.issues` failure. |
| `parentheses` | Unbalanced or doubled parentheses. |
| `unwitnessed_number` | New numeric group absent from the witness or lacking a full token at that location. |

All failures enter `rejected`. The fictional CPU controls in
`test_completion_witness.py` exercise both successful changes and the limits
of lexical checks.
