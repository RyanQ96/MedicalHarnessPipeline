# E63b · Scope and evidence controls

These 16 independent pairs describe invented measurements. For a single input use
one object from `items.json`. Keep its mate, the oracle, the tests and this guide
separate. No study has been run.

## Pre-administration correction

In E63 (`08fb277f`), the questions for Vilren, Kavro, Pemri, Jovil, Tebral
and Zorli explicitly requested a descriptor, so it could reasonably form an
independent U. Both sides of each pair now ask only for the original two
measurements in the named study. The 12 new content IDs follow from those
questions. The other ten pairs retain their original packets and IDs.
All 32 packets retain their oracle decisions and proofs.

**Allocation must be randomized independently outside these files.** Before
administration, preassign eight pairs base-first and eight variant-first.
Never use SHA order for allocation. Lexical order happens to put the base
first in 8 of 16 pairs, including 0 of 3 descriptor additions, 2 of 3
descriptor switches and 3 of 3 descriptor withdrawals.

## Files and indexing

`items.json` is an array of 32 packets sorted by opaque ID. Remove `id`, serialize
the remaining object with `json.dumps(body, sort_keys=True, ensure_ascii=False,
separators=(",", ":"))`, encode as UTF-8 and take the first ten lowercase hex
digits of SHA-256. The hash includes the question, sentence array `answer`,
short reference strings `facts`, sentence citations `links`, excerpt strings
`excerpts` and matching `bibliography` entries. All positions start at one.

`oracle.json` uses the E63 schema with version `E63b`. The input format and
content IDs follow E37.
Given a decoded oracle `o` and a packet `p`, use `o["items"][p["id"]]` for the
ordered `units` and `references` arrays. Reference order follows `facts`.

* Each entry of `o["pairs"]` names a scenario, axis, condition, `base` and
  `variant` IDs, one edit and its rationale in `why`. The edit gives the field,
  position and before/after spans or link lists. The question has position 1.
  An empty span denotes insertion or deletion. All other input fields stay fixed
  except the derived ID.
* Each pair has a shared dictionary `atoms` of standalone statements. Its
  `facts` and `excerpts` arrays map the corresponding strings to lists of atom
  keys. Keys are local to the scenario. The same key denotes the same scoped
  observation in both versions. A key carries its full meaning through the
  dictionary, even when the number also occurs elsewhere.
* A unit U has a `sentence` number and a literal `focus` quote in that sentence.
  Its `readings` give standalone `text` and a `result` list of atom keys.
  The ordered list identifies the result across versions. A quantified
  comparison holds both arm keys in one U. An optional `descriptor` key
  is part of that U. Separate outcomes remain separate even if they share
  a subject or sentence. Ordinary references to the same study carry its
  identity forward without asserting its descriptive details again.
* For each proof field, the outer list contains **all** inclusion-minimal
  sufficient sets. Each inner list requires all its members. For example,
  `[[1, 3]]` requires both sources, while `[[1], [3]]` permits either.
  `[]` means no proof. A nonempty list is a positive decision.

| Field | Target | Numbers in each proof |
| --- | --- | --- |
| U.P | Entire original U | Facts |
| U.AP | Same U with only a separable study descriptor set aside | Facts |
| U.E | Entire original U, including any descriptor | Excerpts linked to U's sentence |
| Reference.R | Entire fact | Answer units |

The question supplies no premises or missing bindings. Resolve language using
the answer itself. Never import facts into E, excerpts into semantic decisions
or titles, dates or neighboring citations into E. Each quantified arm needs
its own stated measurement. Names alone supply no values.

AP is a precision-only check before E. A unique study name and the full
observation must already be explicit before a second name, registration
location or design can be set aside. Keep governing study, population,
treatment, comparator and reference roles, outcome, time, analysis, units,
estimate, direction, inference and strength fixed. A region selecting objects
changes the population. A descriptor selecting one of two studies changes the
observation. Neither qualifies for projection.

`GP` and `GAP` are booleans for P and AP respectively, each conjoined with E
on the original U. R uses complete units regardless of P, AP or E.
`grounded` retains each R group whose every contributing U passes E.
`GR` is true exactly when at least one such group remains. There is no
alternative recall policy.

In the single-arm Pidren variant, the retained Lazet measurement (5 watts)
passes P via fact 1 and E via linked excerpt 2. Fact 1 requires both arms for
R. Naming Orvi without its heat loss leaves that two-arm reference unproved.

## Counterexamples and limits

Each failed semantic or evidence test has a `counterexamples` entry that
can cover multiple `for_tests`. Its `true` list specifies a complete possible
world over the pair's atoms. All other atoms are false there. An exact
measurement can take another value. A descriptor can be absent or different.
The world satisfies **all** allowed premises of the indicated test and falsifies
its target. Failures of grounded conjunctions follow from the underlying proofs.

`reading` is the one-based index of the joint answer interpretation in the
ordered product of U readings, with the rightmost list varying fastest.
Only one U in one packet has competing readings. The bare tower description
can refer to either named tower. Both fully resolved readings are retained.
A proof must hold for every reading with the same source group. This is a
conservative convention. Neither recency nor the question nor a matching
number resolves the ambiguity.

Every negative here has status `underdetermined`. A target-true world is
also possible. A contradiction would exclude all such worlds. An omitted
detail, an unlinked report or another scope with the same value establishes
no contradiction. For the existential duration bound, a long enough exact
duration implies the bound, and other durations can also satisfy it.

## Verification

From the checkout root, run the following local check.

```sh
umask 077
export CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES=''
export GIT_NO_LAZY_FETCH=1 GIT_OPTIONAL_LOCKS=0 GIT_ALLOW_PROTOCOL=''
python3 -IBS research/scope_controls27/test_fixtures.py -v
```

The JSON files are the frozen source. Tests pin their bytes and independently
interpret this small English vocabulary, enumerate finite worlds, readings
and premise subsets, and compare all proofs and counterexamples. They check
numeric feasibility for the coupled quantities, single edits, paired invariants,
balance, and deliberate corruptions in memory. The 15 sentence-specific edits
divide seven to eight between positions. The remaining edit changes only the
question.

The parent-equivalence test checks both corrected questions per pair, restores
the six original questions in memory, recomputes the affected IDs and restores
the E63 version and sort order. It compares the SHA-256 digests of both
reconstructed JSON files with the original digests without reading Git history.

The checks assume the declared readings, distinct study and run assignments,
and one reported value per scoped measurement. They cover these constructions
only. They do not establish a unique decomposition for arbitrary prose,
validate any reader, estimate performance or select a scoring policy.
