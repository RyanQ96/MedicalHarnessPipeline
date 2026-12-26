# S26b · One optional review of a fixed W2 draft

The boundary is after W2 expansion and before native admission. S26a could miss a
shared observation when the summarizing U lacked an exact upstream replay. S26b
enumerates possible omissions using original S addresses. A reviewer decides
whether any one of them is an unsupported cross-study conclusion that the answer
can safely lose. No model, verifier, admission, export or default switch runs here.

## Contract for 00

Import `research.observation_store26.footprint_slots as footprint`. Keep the
original pre-Writer state, exact `full_writer.project(state)` triple, ordered
W2 U lists and parallel expanded `{text, source_ids}` rows fixed.

* `offer(state, native, uses, rows)` returns `None` or one detached
  `adapter.Review`. Skip on no menu or budget failure. Use its exact
  `wire == wc.wire("local", *review)` once. GPT low, seed and temperature
  zero, completion cap 3,072. Both baseline Writer and Local must fit
  `len(wire) + wc.CAP[tag] + 1024 <= 32768`. Never truncate.
* The complete data keys are `question`, `draft`, `positions`, `paths`,
  `sources`, `slots`. Every draft item carries its original one-based
  `position`, full `text` and ordered `source_ids`. Eligible items also carry
  `uses`. Only those positions supply paths and complete original source
  objects. Each held U has `source_ids` and, when replayed, its own `result`
  and `context`. A title can establish attribution only. No off-card
  registration, additional excerpt, unused U, card prose, graph name, raw
  span ID, check verdict or rationale is added. The question never supplies facts.
* `slots[id]` has `position` and ordered `sides`. Each side has its surviving
  `position`, exact `result` S and `role` (`cited` or `missing`). IDs are
  deterministic menu ordinals suffixed with the first 12 SHA-256 hex digits
  of the canonical visible data with ordinal keys. The suffix helps catch
  replies mixed across drafts. Full sent-byte replay is still required.
* `validate(state, native, uses, rows, sent, reply)` takes bytes and a decoded
  JSON object. 00 owns transport, actual token limits, completion status and
  duplicate-key rejection before decoding. A failed request confers no authority.
  The seven output keys are `status` (`proposed` or `no_op`), `reason`,
  `withheld` ([] or one original position), `rows` (the original sequence
  minus that position), `eligible` (original statically eligible bound
  positions minus any omission), `independence` (always `unknown`) and
  `witnesses` (distinct ordered original positions, empty on every no-op).
  Static eligibility is retained on abstention or stale bytes when available.
  Unreplayable inputs do not establish eligibility. Static failures keep their
  places in the draft and returned rows. A statically clean unbound row blocks
  review. Existing S26 expansion replay recognizes a native completion suffix
  only in its exact original order. Its internal copy check only authenticates
  that existing expansion. Wording never selects a slot.
* 00 must independently run all original static, Local, Whole and export
  checks on the exact remainder. Map new indices back using the ordered
  original positions excluding only `withheld`. **Block export if even one
  witness is lost.** A proposal grants no admission, retry or restoration.

## What can become a slot

1. Require at least three eligible positions and two registered primaries.
   Replay each held report's unique read window and graph in the atomic prefix.
   Check a single native registration against the original same-report span.
   This is local exclusion metadata. No external registry lookup occurs.
   Exclude known derived types and titles, colliding identifiers, titles,
   primary names, registrations and copied mapped result lines.
2. Each possible target cites one report. Each held primary must have a
   separate surviving observation row, including the cited primary. This
   conservative choice can miss a named subset in a larger draft. A surviving
   row can carry an unregistered supplement only alongside the uniquely
   matching primary with the same nonempty normalized graph name. A mapped
   or checked result on the supplement vetoes it unless identified as methods
   by the native methods check. It supplies no witness. The reviewer must
   independently confirm background or methods only.
3. Require an abstract result in the study map, outside graph role edges and
   the native methods veto. On a typed U intersect with that U's checked
   results. On an untyped U use one unambiguous mapped result group, excluding
   context roles and respecting any known check restrictions. A typed context
   on the same row requires another typed direct path to that S. Repeated
   U leads do not create extra sides. A missing untyped side needs a complete
   group on its row and a repeated address on another eligible row.
4. The cited survivor and target must share exactly the same eligible S.
   For a grouped fallback one U on either row must show the whole group.
   If only the summary has [S,T], the survivor can witness S alone. T never
   transfers. Enumerate reverse directions and alternate addresses where
   structurally possible. Preserve the original position order of witnesses.
   No report may supply two sides. Duplicate observation text cannot fill
   two witness positions.

## Exact synthetic examples

From the checkout root run the following to print the complete request bytes
as UTF-8 JSON, the exact simulated reply and the seven-field result for each
fixture. The test import supplies the unused index import under `-S`.

```python
from hashlib import sha256
from research.observation_store26.test_footprint_slots import grouped, auxiliary, positive
from research.observation_store26 import footprint_slots as footprint
from medharness import _writer_contract as wc

for fixture in (grouped, auxiliary):
    args = fixture()
    review = footprint.offer(*args)
    sent = review.wire
    reply = positive(review, len(args[3]))
    print(len(sent), sha256(sent).hexdigest())
    print(sent.decode())
    print(wc.line(reply))
    print(wc.line(footprint.validate(*args, sent, reply)))
```

| Fixture | Target candidates | Proposed omission | Surviving position / S | Bytes | Wire SHA-256 |
| --- | --- | --- | --- | ---: | --- |
| A · grouped | 1, 4 | 4 | 1/S9, 2/S7, 3/S3 | 7279 | `2446d65e70b860a56d3f085bcc52ec1243ada42057d64b0f58ef036562ecaed5` |
| B · auxiliary | 2, 3 | 3 | 1/S8, 2/S5 | 6517 | `13a710ddb7c77d62246b94ff7a5f181c95b5fd0fd15115080473c0206f70e901` |

The exact positive reply for A is

```json
{"proposal":[{"conclusion":"cross_study_unsupported_as_cited","observations":"each_stands_alone_at_its_result","residual":"coherent_without_loss","scope":"all_named_and_implied_exactly","slot":"F2_55c41e5953fd"}],"votes":{"F1_55c41e5953fd":"standalone","F2_55c41e5953fd":"missing"}}
```

The exact positive reply for B is

```json
{"proposal":[{"conclusion":"cross_study_unsupported_as_cited","observations":"each_stands_alone_at_its_result","residual":"coherent_without_loss","scope":"all_named_and_implied_exactly","slot":"F2_e439195c87fd"}],"votes":{"F1_e439195c87fd":"standalone","F2_e439195c87fd":"missing"}}
```

A supported contrast in one cited report requires abstention, for example

```json
{"proposal":[],"votes":{"F1_e439195c87fd":"standalone","F2_e439195c87fd":"supported_as_cited"}}
```

The schema requires one vote per slot, no other votes and at most one
proposal. Other votes are `within_study`, `pooled`, `other`, `uncertain`
and `wrong_sides`. A proposal needs the only `missing` vote, confirmed scope,
standalone observations and lossless residual. Alternative slots for that
same target must have `wrong_sides`. Reverse targets used as witnesses must
have `standalone`. Any uncertainty or conflicting vote prevents an omission.

## Limits and checks

Registration uniqueness is limited to the native namespace and mapped
window. The map may misclassify design facts, omit background roles or miss
overlap. The reviewer must establish attribution, actual observations,
comparability, every implied side and preservation of caveats, qualifications,
results and supported synthesis. The validator cannot detect a consistent
but semantically wrong vote. In particular, a single report may discuss
all studies. Synthetic replies test veto handling only. No clinical case,
model accuracy, runtime throughput or quality effect was evaluated.

```sh
python3 -B -S -m unittest research.observation_store26.test_footprint_slots research.observation_store26.test_footprint
```
