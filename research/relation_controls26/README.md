# Shared noninferiority findings across two analysis sets

**The precommitted expectation is that both true joins preserve both whole facts.**
Each fact requires the reported noninferiority decision and the two rates with
their arm labels, all for the same report, analysis set, endpoint and comparison
direction. The two decisions in each packet are independent. Every object,
report and value is fictional.

## Frozen comparisons

R is in reference order. A 1 means the answer entails the entire fact.
Each row goes from source to variant.

| Context | Opaque IDs | Answer change | R |
| --- | --- | --- | --- |
| Orliven paper labels | `4003f21e74` → `763e4cb9e1` | Two sentences become one with the finding explicitly scoped to both sets | 11 → 11 |
| Kelvara ceramic tiles | `a732403592` → `1394556ff8` | One sentence repeats the finding, then one sentence shares it | 11 → 11 |
| Nimvale envelopes | `a752184e01` → `de714e7859` | Only blue envelope rates switch arms | 11 → 01 |
| Vardell metal disks | `7f468ae43b` → `144f2f036f` | Success on brass alone becomes success on both sets | 11 → 10 |

Both sets have their own explicit report finding. The rates alone never
determine it. Vardell even gives the same difference in rates for both sets
with opposite decisions. Failure to meet the criterion makes no further
claim about inferiority.

* **Nimvale** retains the blue finding. The report gives Birch 84% and
  Cedar 86% on blue envelopes. The variant gives Birch 86% and Cedar 84%.
  Both arm assignments conflict. The white result survives in full.
* **Vardell** retains Opal 97% and Onyx 98% on copper. The report says Opal
  did not meet the criterion on copper. The variant says it did. Neither
  correct rate supplies the missing negative finding. Brass stays correct.

For each pair, the question, facts, bibliography and excerpt stay fixed.
Every sentence cites the same sole report. In the first pair the two
`[1]` link rows collapse to one as the sentences merge. In `pairs`,
`sentence` identifies the first affected sentence.

## How to read the key

The primary outcome is `items[id].references[*].R` for **each full fact**.
U denotes the answer units a reader identifies. M checks entailment in two
directions. P uses facts to prove a whole U. R uses all U to prove a whole
fact, even when a unit fails P or E. E checks a whole U against only the
excerpts linked to its sentence. Evidence cannot repair the answer for R.
All indices start at one.

`expected_decomposition` illustrates one U per set. Its P and E vectors
coincide with R here. Only these illustrative units contribute to the
stored precision and E counts. The oracle retains the E25 example's
`E24` format marker and `adjunct_tolerant` keys. No qualifiers or exceptions
apply. Each anchor gives the finding and the set with its labeled rates.
E also quotes the supporting or conflicting sentence.

Each inner list of `proof_sets` is one inclusion-minimal sufficient set of
source indices. The outer list gives alternatives. `from` lists singleton
proofs. An empty outer list means there is no proof. Each negative has a
counterexample satisfying every allowed premise and contradicting the target.
For P and E the witness takes the report's values. For R it takes the
answer's values. Both assignments include the intact set.

## Flexible units

The `granularity` section gives additional readings and minimal proofs.
In each layout the prefix is the set position. `arm` and `comparator`
identify the first and second named arms. Each `*_proof_sets` array
follows its target vector. Other groupings work whenever they preserve
every binding. Record the reading and its P and E decisions separately.
There is no required claim count.

* With `paired_rates`, the first finding and its rate pair jointly prove
  fact 1 as `[[1, 2]]` in a correct packet. With `separate_rates`, the
  corresponding proof is `[[1, 2, 3]]`. Dropping either arm or borrowing a
  finding from the other set breaks the proof.
* With `shared_finding`, U1 states the decision for both sets. U2 and U3
  supply the respective rate pairs. On the Vardell variant U1 fails P and
  E as a whole, yet its explicit brass assertion plus U2 proves fact 1.
  No combination proves fact 2.
* On the Nimvale variant, P and E each have one success out of two with
  whole-set units, three out of four with paired rates and four out of six
  with separate rates. R stays `01` throughout.

## Offline verification and limits

Run from the worktree root with the Python standard library.

```sh
export CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES=''
export GIT_NO_LAZY_FETCH=1 GIT_OPTIONAL_LOCKS=0 GIT_ALLOW_PROTOCOL=''
python3 -IBS research/relation_controls26/test_fixtures.py -v
sha256sum -c <<'HASHES'
805f4f583e3b19890cab5435dc42ff193e21242e167077155f4d6d78f7c49cf9  research/relation_controls26/items.json
6d5e61a0f25e44e23872b6af75d4dede278d3107bbeb007e75491dc7b7052af8  research/relation_controls26/oracle.json
17a2434beedaf335789ecfa71cbd81ac1a8811f76d532731dbc20d1617340926  research/relation_controls26/test_fixtures.py
HASHES
```

Each ID is the first ten hexadecimal digits of SHA-256 over the record
without `id`, encoded as UTF-8 JSON with sorted keys, literal Unicode and
no extra whitespace. Tests pin these IDs, check the pair edits, enumerate
source subsets and check the counterexamples. A stress test regroups the
six scoped fields within sentence boundaries in all 1,446 ways across
the eight packets. It assumes the stated English bindings are retained.

Only one `items.json` record belongs in a reader context. Keep the other
records, key, tests and this guide separate. These checks establish fixture
consistency. Reader recognition, error frequency and generalization remain
untested. Any future blind study is controlled separately by 00.
