# S50 · One optional comparison after S49 delivery

`research.observation_store26.comparison_synthesis` checks one possible addition
to an unchanged answer. Import it explicitly. It has no runtime registration,
I/O, backend, state writes or export path.

The four prompts and the scientific checks come from
`b65a1b7d:medharness/full_relation.py` (SHA-256
`feb68a09e7e7e8ddc504b68f1932888bbc2c8d688297d122d3ac79b30245529d`).
That module requires `comparison_fidelity=True`. Its contract remains intact.
S50 uses a separate S49 gate and never constructs a legacy event or flag.

## What 00 must authenticate

Before any attempt, verify the historic pre-W1 scope, selected cards, ordered
lead and exact Writer wires against the original inventory. Require a completed
nonfallback S49 delivery, its actual Whole-approved rows in answer order, the
original citation and excerpt bindings, and the matching export. Keep the
delivery and inputs immutable. Skip if anything is unknown. Only 00 can
authenticate this history and enforce at most one attempt on the delivery.

Use the same five inputs as [S49](COMPARISON_LEAD.md). In particular,
`prior_writer_sha256` pins the **original S47** Writer bytes before attaching the
lead. Verify the S49 lead-bearing wire separately. A matching digest computed
from caller-supplied inputs alone cannot establish history. Supply `rows` as
a list of dictionaries with exactly `text` (string) and `source_ids` (list of
S strings). Include only the delivered sentences, with their actual citations.

## API

```python
from medharness import _writer_contract as wc
from research.observation_store26 import comparison_synthesis as cs

args = payload, roles, units, prior_writer_sha256, lead, rows
request, gate = cs.prepare(*args)
if request is not None:
    expected_first_wire = wc.wire("write", *request)
    addition, audit = cs.run(*args, ask)
```

Preparation makes zero callback calls. Use the first wire for comparison only.
`run` repeats preparation, then calls `ask(tag, system, data, schema)` itself.
The callback receives detached inputs and returns a decoded dictionary. Both
functions leave their inputs unchanged. On a refusal the first return value
is `None`. Success from `run` returns only `{"text": ..., "source_ids": [...]}`.

Both functions replay `comparison_lead.prepare`, including the pin, identity
and lead checks. Even a unique lead match among multiple surviving P units
is ineligible. For the sole P, take its original left and right result S IDs
and both full ordered U paths. A shorter lead path cannot shorten the evidence.
Another result on the same U cannot replace the chosen S.

Check the one-to-nine delivered rows with `wc.issues` against the original
inventory. Each chosen result must appear, and no row may contain both.
Each full U path must already be cited together in at least one row. Extra
citations on that row are allowed. Spreading a side across rows is insufficient.
The addition contains exactly the left U path followed by the right U path,
regardless of delivery order. It introduces no new excerpt.

## Conditional requests

| Tag | Wire role | What the callback receives |
| --- | --- | --- |
| `relation_write` | `write` | Question, delivered prose for duplication, and two excerpt maps with singleton `result_options` |
| `relation_left` | `local` | Left literal clause, required result and left path excerpts |
| `relation_right` | `local` | Right literal clause, required result and right path excerpts |
| `relation_local` | `local` | Only the new case at its final one-based index, both bindings and their evidence |
| `relation_whole` | `whole` | Question and exact prospective answer, each case with its own cited excerpts |

No request includes a separate lead, card prose, P label, earlier ballot,
rejected draft, verifier defect or audit. Original excerpt fields and the
required delivered text remain verbatim. The first request serializes exactly
as `expected_first_wire` for unchanged inputs. Each stage checks the complete
`wc.wire(role, system, data, schema)` using `adapter._fits`. Wire bytes plus
`wc.CAP[role]` plus 1,024 must fit 32,768. At most five calls reserve up to
2,048 + 4 × 3,072 = 14,336 output tokens.

00's callback independently checks request identity and actual token budget
before sending, then validates completion, usage, budget, duplicate-free
decoding and schema on receipt. Callback exceptions propagate unchanged.
There is no retry, alternate pair or fallback. S50 rechecks the closed reply
shapes, including exact integer and boolean types.

An abstention requires empty clauses, result arrays and sentence. A proposal
must avoid exact duplication, end in a period and contain each trimmed clause
exactly once at word boundaries, with disjoint ranges. Each side binds only
its own singleton result. Check each clause against its own full path and
the sentence against their union. Outside the clauses reject both native
number matches and stray numeric characters, including embedded digits.

Require both isolated votes to affirm observation, scope and support. Local
must keep the exact new index and affirm the same endpoint, comparability
and a warranted relation. Whole must keep **every** index, affirm residual
safety and find the addition necessary. Any rejection stops the sequence.

## Audit and acceptance

Audits contain only `status` and a fixed `reason` code. They contain no reply
text, defect labels or exception messages.

| Status | Meaning |
| --- | --- |
| `ready` | Preparation succeeded, reason `eligible` |
| `skipped` | S49 replay, pair, delivery or first request limit failed before any call |
| `abstained` | Consistent empty proposal |
| `failed` | Malformed reply, inconsistent abstention, invalid indices or later request limit |
| `vetoed` | Duplicate, binding failure, negative check, unsafe combination or unnecessary addition |
| `appended` | All checks passed, reason `accepted`. Only the proposed extra row is returned |

**00 must still verify the real export before accepting.** Compare the old
rendering with a separate rendering of the unchanged prefix plus the addition.
Preserve each prior sentence, citation edge, response prefix, reference number,
reference order and full excerpt text. Discard the candidate on any drift.

## Synthetic checks and limits

The tile workshop tests pin prompt digests, inspect all five wires and check
the first-use order of cited excerpts. They cover all four result pairs on
two paths, additional citations, ambiguous identities, changed inputs,
malformed replies, byte limits, early stops and exception propagation.

A negative case gives two true observations an unwarranted interaction.
Either Local or Whole can veto it. If both reviewers miss that inference,
structural checks alone cannot prevent acceptance. Numeric presence cannot
prove attribution, endpoint alignment or study independence. There is no
keyword scoring. Scripted votes establish control flow only. They provide
no estimate of real quality, eligibility or token usage.

Run from the assigned checkout with the offline CPU environment set.

```sh
python3 -IBS - <<'PY'
import os, sys, unittest
sys.path.insert(0, os.getcwd())
from research.observation_store26 import test_comparison_synthesis
unittest.main(module=test_comparison_synthesis, verbosity=2)
PY
```
