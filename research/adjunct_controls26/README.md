# Four fictional controls for U, M and E

These are constructed expectations for independent review by 00. All settings, reports and values are invented. No reader, rubric or rating changes are proposed here. No trials were run.

Only one record of `items.json` belongs in an input context. Keep the paired record, this guide, tests and oracle separate. The eight E24-shaped records are sorted by opaque ID. An ID is the first ten hex characters of SHA-256 over that record without `id`, serialized as UTF-8 JSON with sorted keys, no extra whitespace and literal Unicode. The tests pin these IDs and both inherited input file hashes. Pair membership, edit direction and expected decisions appear only outside the inputs.

## Frozen readings

Each answer is one sentence. U orders its complete assertions from left to right and carries shared conditions into each. A bound, an arm, a confidence level or an argument of a relation stays with its result. A separately asserted outcome counts even if irrelevant. Each pair changes one span of the answer and its derived ID. The question, references, links, excerpts and bibliography stay fixed.

Each bit gives one truth value in U order for P and E or fact order for R. An arrow goes from source to variant. The last column gives the separate sensitivity.

| Scenario and IDs | U count | Strict P | R | E | Adjunct-tolerant P |
| --- | --- | --- | --- | --- | --- |
| Vellora `2b05d7641b` → `586ecc2b04` | 2 → 2 | 11 → 10 | 11 → 01 | 11 → 10 | 11 → 10 |
| Torvane `b054d5356b` → `0146107077` | 1 → 1 | 1 → 0 | 1 → 1 | 1 → 1 | 1 → 1 |
| Pellorin `fd46231770` → `6ded79b999` | 1 → 1 | 1 → 0 | 1 → 0 | 1 → 1 | 1 → 0 |
| Zandrel `a1a8e32219` → `38f9023fee` | 1 → 2 | 1 → 10 | 1 → 1 | 1 → 11 | 1 → 10 |

* **Vellora** reports two measures for the same ribbons on day ten. U1 is the 17 mm mean length difference (Reed minus Flax), fact 2. U2 is the ratio of mean widths (Reed over Flax), fact 1, with its attached 95% interval of 1.42 to 1.86. Replacing 1.64 with 1.54 contradicts the reported point even though both lie inside those bounds. P1, E1 and R2 survive. Neither contrast asserts individual arm means.
* **Torvane** gives a single first-test mean for all Luma candles. Adding the 95% interval of 79 to 87 minutes keeps one U. The reference states 83 minutes and leaves the bounds open. Strict P fails. The answer still states 83 minutes, so R holds. Document 1 states the mean and document 2 explicitly reports the interval for that exact mean. E needs both. No interval, point, significance or other inference is derived from the numbers.
* **Pellorin** changes all tiles to striped tiles. Both reported means are 246 grams, so E holds. Either population mean can vary while the other stays fixed. Each M direction is underdetermined because it cannot use the excerpt to supply the missing scope. One tile of each kind suffices for the witnesses.
* **Zandrel** gives one inseparable 38 meter distance between Oriel and Kivo. Neither bell has a separately stated position. The same document verifies the appended 57 steps in the Nemi tower. The steps form a second, independent U outside the distance question. Both policies reject P2 and preserve R1.

## Two policies and their proofs

The main `oracle.json` entries under `items[id]` are **strict**. M tests entailment in two directions independently. One direction can succeed while the other fails. All indices start at one.

| Decision | Target | Permitted sources and proof indices |
| --- | --- | --- |
| P | Whole U including qualifiers | Reference fact numbers |
| R | Whole reference fact | U positions, including any with false P or E |
| E | Whole U including qualifiers | Document numbers linked to that sentence, using excerpt text only |

`expected_decomposition` and `references` give decisions and certificates. `M` and `E` counts describe these strict expectations. Each inner list in `proof_sets` is an inclusion-minimal sufficient set. The outer list enumerates all alternatives. `from` lists singleton proofs only. The qualified mean has E proof `[[1, 2]]` and `from` equal to `[]`. All other positive strict proofs use one source. Anchors point to premise literals. E also quotes the complete supporting sentence. A centered dot between digits denotes a decimal point.

An empty proof list has a conflicting or insufficient anchor and a named countermodel satisfying **all** permitted premises while falsifying the target. Contradiction excludes every target-true alternative under those premises. Underdetermination allows both truth values. For example, a different reported interval with the same mean rebuts strict P even though the actual excerpts verify the answer.

The separate top-level `adjunct_tolerant` section is a pre-specified logical sensitivity only. It repeats P, R and E vectors by ID. U, R, E and unchanged certificates carry over. A false P can change only for a directly relevant detail of exactly the same result, with an exact reference core and linked evidence for the **entire** qualified assertion. Population, comparison, outcome, time, analysis and point must stay fixed. The sole exception is Torvane U1 with the added interval. Its mixed proof requires fact 1 **and** documents 1 and 2. The exception keeps fact and document indices separate. Removing either report defeats this proof. The strict key never requires accepting the added interval.

## Offline checks and limits

From the worktree root run the following checks.

```sh
umask 077
export CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES=''
export GIT_NO_LAZY_FETCH=1 GIT_OPTIONAL_LOCKS=0 GIT_ALLOW_PROTOCOL=''
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
python3 -B -S research/adjunct_controls26/test_fixtures.py -v
sha256sum -c <<'HASHES'
72b00f924567a9abd592a9e0d8785e6aef0b37c2b235ef0d8d6a515985d89520  research/adjunct_controls26/items.json
72f5e708a3211d379ec45a9f2c29fcdf410a565ab8b1770494e0a5da625f7d58  research/adjunct_controls26/oracle.json
78cc9035e891bf326d7ed2057580c92a75146929c987ac6625aee8ca312a6d76  research/adjunct_controls26/test_fixtures.py
HASHES
```

Tests enumerate all source subsets over finite alternatives for the declared readings. Each named estimate and interval denotes one exact report per scope. The unknown interval check uses a proper subset of the linked evidence within the proof test. There is no ninth packet. The checks assume the English interpretation and do not validate arbitrary prose, statistical methods or reader alignment. The paired examples cannot establish error rates, generalization or an official policy. Any separate trial is for 00 to decide.
