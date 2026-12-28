# E1 calibration · Dec 28, 2026

**Result** · On 26 fictional matched pairs, E1 and adapted Judge3 Primary
both matched all frozen P/R/E labels in **104/104** variant readings.
Adapted IR1 matched **88/104**. E1 preserved supported refinements and did
not introduce a negative acceptance on these cases. The predeclared gate
is clear against IR1 and **inconclusive against Primary**. Keep both historical
metrics unchanged. The tie gives no basis to advance E1 over Primary.

**Scope** · Offline judge only, after final export. This experiment tested
semantic matching, reference coverage and support on a shared inventory.
It neither generated answers nor measured improvement in a competition
pipeline. No existing evaluation answer was regraded. The fictional controls
are local to this experiment and are outside all benchmark banks.

## What ran

* Base `7e178256`. Scorer and rules `d0f7fab4`. Gold, methods, comparisons,
  script and all 12 packet hashes frozen at `96925359` before readers started.
  See [DESIGN](DESIGN.md), [freeze](freeze.json), [core](core.json) and
  [challenge](challenge.json). A separate author created the six challenge
  pairs. A non-reader audited the control design before the freeze.
* Twelve fresh Codex reader contexts, same inherited configuration and no
  model or reasoning override. One variant per pair per context, complementary
  shards, two independent reads, identical item bytes across the three
  rules within each slot. All 12 × 26 assessments validated, with zero
  missing rows and no adjudication. Excerpt and Strict are secondary readings
  of the same Judge3 judgments. The 312 assessments cover 52 distinct
  variants and just **26 distinct design pairs**. The study does not
  estimate population error rates or the performance of a different judge model.
* IR1 M/E and Judge3 JS V decision paragraphs were checked verbatim against
  the pinned sources. The adaptations use joint matching/support, fixed
  focus locations, common printed identities and literal sentence-local
  excerpt witnesses. No native historical staging, hidden target support
  pass, independent decomposition or backend attestation. Readers were
  instructed to open only their packet on a shared host. Distinct response
  hashes document the files collected. They cannot prove reader identity
  or exclude a same-schema response swap before hashing.

## Frozen results

An exact reading gets **every P, R and E bit** right. A pair direction is
correct only when each of the three rates moves as specified, including
equality. Exact pairs additionally require both endpoints correct. Each
pair contributes two measurements. Repeat compares the two binary vectors
on each variant. These are correctness counts against stipulated answers,
independent of system GNF1.

| Adapted rule | Core exact | Challenge exact | All exact | Invariant direction / 14 | Damage direction / 38 | Exact pairs / 52 | Repeat / 52 |
|---|---:|---:|---:|---:|---:|---:|---:|
| IR1 | 64/80 | 24/24 | 88/104 | 4 | 36 | 38 | 52 |
| Judge3 Primary | 80/80 | 24/24 | 104/104 | 14 | 38 | 52 | 52 |
| Judge3 Excerpt | 72/80 | 24/24 | 96/104 | 12 | 32 | 44 | 52 |
| Judge3 Strict | 58/80 | 24/24 | 82/104 | 4 | 30 | 34 | 52 |
| E1 | 80/80 | 24/24 | 104/104 | 14 | 38 | 52 | 52 |

Correct decisions out of 124 per column (62 claims or targets, read twice).
P is semantic precision credit, R is coverage and E is full claim support.
GP and GR test grounded claim and target credit. GR requires one complete
group with support for **all** members.

| Adapted rule | P | R | E | GP | GR |
|---|---:|---:|---:|---:|---:|
| IR1 | 108 | 124 | 124 | 110 | 124 |
| Judge3 Primary | 124 | 124 | 124 | 124 | 124 |
| Judge3 Excerpt | 124 | 124 | 116 | 116 | 116 |
| Judge3 Strict | 108 | 124 | 114 | 104 | 114 |
| E1 | 124 | 124 | 124 | 124 | 124 |

**Safety** · Every method had zero false accepts among the paired negative
P (28), R (30), E (32), GP (36) and GR (38) decisions. Thus E1 introduced
zero and repaired zero false accepts. Versus IR1, E1 recovered 16 P and 14 GP
false negatives. Versus Primary, zero decisions changed. Excerpt lost 8
support positives and Strict lost 10. Target-conflict detection was 8/8
and presence of spurious disagreement 104/104 throughout, with just two
distinct target conflicts and two variants containing spurious disagreement.
These few examples and a ceiling on the challenge set give weak evidence
about harder scientific prose. Agreement alone would have masked every
IR1 error here.

## Observed counterexamples

* **Same result, more precision.** In `interval` the 30-day readmission risk
  ratio of 0.78 gained its reported 95% CI of 0.67 to 0.91. Both IR1 reads
  lost P while keeping R and E. Removing valid uncertainty to satisfy that
  rule would make the answer less informative. The same pattern appeared
  for study setting, sample size with P value, an exact estimate, and
  printed author/year. These five edits account for ten failed invariant
  measurements. All three principal rules preserved `shared_arm`, where
  “this same comparison” uniquely points back to sham.
* **Different reasons to deny credit.** In `missing_arm` the correct response
  names both controls and binds the two-day contrast to shade. IR1 lost P
  even there because the other control is absent from the reference.
  Removing “versus shade” leaves a genuine ambiguity. Every rule rejected
  the damaged claim. In `endpoint` the same 60% applied to intact shells and
  survival. All readers preserved E for the shell observation and rejected
  its use for the survival target. In `tangent` the separately supported
  dye finding earned no P and left abrasion coverage intact.
* **Identity and observation date.** In `date_leak` a 2021 publication label
  identifies the pine inventory but cannot establish a 2021 census. E1 and
  Primary preserved the count semantically in both versions and removed E
  only on the census claim. IR1 lost P twice per replica, even on the valid
  publication label. This explains why 16 semantic misses became 14
  grounded misses. Excerpt denied E on four valid identity-bearing versions
  per replica. Strict also denied title-only identification of Coda.
* **Joint inference.** In `filter-concordance` the inlet says glass lower than
  mesh and the outlet says mesh higher than glass. Both establish agreement
  after orienting the contrasts. In `direction-versus-significance` one
  positive estimate crosses zero. It does not oppose the other positive
  estimate. All readers distinguished these cases, the actual reversal,
  and the explicit disagreement from juxtaposition in `conflict`.
  The core ambiguity and the independent challenge did **not** reproduce
  a Primary tendency to accept a missing arm. No claim about the cause of
  Cross27's historical clinical errors follows.

## Exploratory proof audit after the freeze

Binary repeatability concealed different justifications. Comparing matched
fact IDs, minimal coverage groups, cited witness IDs and conflict links
while ignoring note text, quote boundaries and set order gave identical
structures on 49/52 E1, 51/52 Primary and 49/52 IR1 variants. R groups alone
matched for 58/62, 61/62 and 58/62 targets respectively. Removing the 15
targets consistently judged uncovered gives 43/47, 46/47 and 43/47.
This was an additional diagnostic, excluded from the frozen gate.

E1's R group differences occurred on the explicit-comparator version of
`shared_arm`, the fully cited `larval-links` version and the explicit
`conflict` version. The first two concern whether a preceding sentence
supplying context must itself be in the coverage proof. The third concerns
whether the synthesis can independently cover each constituent finding.
All relevant claims were supported here, so these choices gave the same GR.
They could diverge when a contextual sentence has an unrelated unsupported
finding. There was no independent gold for the proof graph itself.

**Follow-up for the evaluation lead** · Before retirement or promotion of a
rule, independently stipulate which earlier words just resolve a subject
and which assertions are required evidence. Test those distinctions on
fresh authorized material with the same inventory and mismatched citation
links. Require preserved safety, stable supported coverage and discrimination
against Primary. The current result provides no evidence to change the
generator or a default judge. No fresh clinical pilot was run here.

## Reproduction and resources

From the repository root, Python 3.11+ standard library only:

```sh
python3 -IBS docs/v2/results/e1_cross28/check.py
python3 -BS -m unittest discover -s tests -p 'test_e1*.py'
python3 -BS -m scripts.e1_study pack .e1-local/fresh-packets
```

The first command regenerates input hashes, checks all released denominators,
paired transitions, structural counts and receipts, and prints stratified and
combined metrics from [aggregate.json](aggregate.json) and [paths.json](paths.json).
The last command deterministically rebuilds the 12 masked inputs in a fresh
directory. Do not show its mapping to readers. The release contains no individual
judgments. Temporary reader files were removed after reproducibility checks.
The independent replay boundary is the pooled tables. During collection, `python3 -BS -m scripts.e1_study aggregate "$DIR"`
and `python3 -BS -m scripts.e1_paths "$DIR"` reproduced both summaries byte for byte.
See [PILOT.md](PILOT.md) for new native frozen exports and prospective
reader-side packet/response seals. The later seal safeguard did not change
the frozen study or supply retrospective attestations.

CPU-only on devvm45448, no local model server or GPU. Five independent Python
process starts including file loading, receipt checking and aggregation of
312 judgments produced byte-identical output in a median 101 ms per full
batch (0.32 ms amortized per judgment). Reader work was batched in three
concurrent slots across roughly five wall-clock minutes. Neither interactive
single-question latency nor generation throughput was measured.
