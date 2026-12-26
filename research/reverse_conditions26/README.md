# E37 · Reverse coverage of reported measurements

These ten self-contained packets form five minimal pairs. All studies, reports
and values are fictional. The decisions below are frozen expectations.

**For blinded use, give the reader one record from `items.json` in isolation.**
Keep its mate, this guide, the tests and the oracle out of the reader context.
The records follow the E24 packet format and are sorted by opaque ID. Each ID
is the first ten hex digits of SHA-256 over the record without `id`, serialized
as UTF-8 JSON with sorted keys, literal Unicode and no extra whitespace.
Only one span of the answer and its derived ID change within each pair.

## Reading the oracle

Each answer has one sentence. U lists the asserted results in reading order.
A measurement method or uncertainty interval attached to an estimate stays
in that U. A separate outcome has its own U even when it shares the study,
population and sentence. Each U has one point value. Confidence levels and
bounds describe that point.

`oracle.json` keeps the E24 format marker and the strict `items[id]` layout.
`expected_decomposition` holds U, P and E. `references` holds R.
`excerpt_atoms` maps documents to reported statements. The `M` and `E`
counts describe these decisions only. The separate `AP` and `after_E`
sections replace the older combined sensitivity for this bank.

| Decision | Target | Allowed premises | Group field |
| --- | --- | --- | --- |
| Strict P | Whole U, including all stated details | Reference facts | `P_by.proof_sets` |
| Semantic R | Whole fact | Answer units, even if P or E fails | `R_by.proof_sets` |
| E | Whole U, including all stated details | Excerpts linked to the sentence | `E_by.proof_sets` |
| Semantic AP | Exact requested scientific core of U | Reference facts | `AP.items[id].AP_by[i].proof_sets` |

All source numbers start at one within their own premise type. Each inner
list is a minimal sufficient group. The outer list gives all alternatives.
For example, `[[1, 3]]` requires both documents. `from` lists singleton proofs
only. An empty outer list means no proof. Anchors identify premise text.
E quotes the whole excerpt. Each negative names a countermodel satisfying all
permitted premises while falsifying the target. An underdetermined target can
also be true under those premises. A contradicted target cannot.

The question identifies the requested result. It supplies no missing measurement.
P and R are independent directions of entailment. Neither can borrow excerpts.
AP is a shadow **precision-only** decision made before E. `AP.items[id].AP` and
`AP_by` follow U order. The `core` in each certificate identifies the target
even when the match fails. AP can set aside only an attached uncertainty interval
or the requested measurement method here. Study, population, time, endpoint,
estimand, point, units, contrast, direction, quantifier and scope must agree.
Each separate outcome still needs its own match. AP never revises U, P, R or E.

`after_E.items[id]` records conditional decisions separately. P and AP each
require E for that same whole U. R requires at least one complete R proof in
which every contributing U passes E. `AP_proof_sets` lists the surviving
alternatives per U with separate `facts` and `documents` arrays. An empty list
for a U denies grounded AP even if the core matches.

## Frozen pairs

The arrows run from source to variant. Bits follow U order except for R,
which follows fact order. In the E column, a plus joins required documents,
a comma separates units and a dash means no sufficient group.

| Study and IDs | Strict P | R | E documents | AP before E | AP after E |
| --- | --- | --- | --- | --- | --- |
| Talvero `542d24a42e` → `078a3b640e` | 1 → 0 | 1 → 1 | 1 → 1+2 | 1 → 1 | 1 → 1 |
| Arvessa `84411692e4` → `181e648a10` | 1 → 0 | 1 → 1 | 1 → 1 | 1 → 1 | 1 → 1 |
| Renvik `075324ce83` → `22ab5e6611` | 1 → 0 | 1 → 0 | 2 → 1 | 1 → 0 | 1 → 0 |
| Kestalo `3a6604ef7f` → `16f26e7ff3` | 1 → 10 | 1 → 1 | 2 → 2,1 | 1 → 10 | 1 → 10 |
| Ormelle `2be5d89dfd` → `19f3506c84` | 0 → 0 | 1 → 1 | 1+3 → – | 1 → 1 | 1 → 0 |

* **Talvero** reports 64 seconds in document 1. Document 2 gives the bounds
  for the sole estimate for those beads in that run. The fact leaves the
  interval open. Neither excerpt alone verifies the qualified answer.
* **Arvessa** asks how groove depth was measured. The report specifies optical
  profilometry on every plate. The fact gives a mean of 43 micrometers and
  leaves the method open. Omitting it still covers the concise fact but leaves
  part of the question unanswered.
* **Renvik** reports 28 milliseconds at both startup and shutdown. Each mean
  can vary independently. Switching time changes the supporting document
  and breaks both semantic directions and AP.
* **Kestalo** asks for flight distance. A separate report supports the
  mean mass of 18 grams. Adding it leaves all proofs for the mean flight
  distance of 32 meters intact.
* **Ormelle** gives only the morning point in the fact. Both answers add
  an interval, so both fail strict P. Document 3 identifies the only morning
  interval. Document 2 gives evening bounds that also contain 372 hertz.
  Substituting them preserves the stated morning point for R and AP but
  invalidates the entire U for E. Both conditional R and AP therefore fail.

## Local checks and limits

Run from the worktree root with the Python standard library.

```sh
python3 -IBS research/reverse_conditions26/test_fixtures.py -v
```

The checks pin both JSON files, check separation from the two example banks,
verify each edit and enumerate premise subsets over independently specified
finite alternatives. They check minimal proofs, countermodels, paired decisions
and rejection of corrupted keys. They assume the stated English readings and
one reported value per named attribute. No interval is inferred from a point.

These checks establish internal consistency only. They do not exercise a reader
or an evaluator, test alternative decompositions, estimate error rates or
select a scoring policy. Keep any blinded evaluation separate.
