# E24 · Granularity controls

Three independent fictional scenarios each have a source and a one-token answer edit. All six question–answer combinations are unique without IDs. Use **one record from `items.json` at a time** through the E23 input path. Keep the other records, this guide, tests and `oracle.json` out of reader context.

## Frozen expectations

Split results when each can vary independently as a complete answer to the question. Carry shared conditions into each result. Keep the arguments and qualifiers defining one contrast or decision together.

| Source → edit | Only change | Answer units in each | Decisions that become false |
| --- | --- | --- | --- |
| `2d461596b7` → `148feec306` | Second flight, 65% → 60% | 4 | P3, E3, R1 |
| `625907311a` → `dcc9b0f4eb` | numerator → denominator | 1 | P1, E1, R1 |
| `0ad97fc760` → `7663336873` | pilot → validation | 1 | P1, E1, R1 |

All source decisions are true. All unlisted decisions stay fixed.

* **Gliders.** Sentence two inherits the study, ring landing endpoint and set with both flights recorded. The arm order reverses. With 20 gliders per arm, narrow second-flight landings can change from 13 to 12 while wide stays at 16. The copied 60% is correct for narrow on flight one. Wide on flight two retains P4, E4 and R3.
* **Finishes.** The primary 95% interval identifies one ordered ratio. Reversing that same interval gives [1/0.80, 1/0.50] = [1.25, 2.00]. Neither arm has an absolute estimate here. Neither bound nor the confidence level earns separate credit.
* **Sorting.** The decision binds Swift against Plain, mean sorting time per tray, the prespecified three-second margin and the stated set. Document 1 gives the rule, document 2 the upper limits for Swift minus Plain. Pilot passes (2 < 3). Validation fails at equality. Either disjoint set can pass independently, so the edited P and R are underdetermined while E is contradicted. The margin and arm names are conditions only.

## Audit

E23 indices start at one. P proves a complete answer unit from facts. E uses only documents linked to its sentence. R proves a fact from all answer units, including failed units. In `proof_sets`, each inner list is a minimal sufficient set and the outer list gives alternatives. Pilot E needs `[[1, 2]]` with `from: []`. Every other positive proof is a singleton. Negatives have `[]` and a countermodel satisfying every allowed premise. Excerpt decimals use a centered dot.

Run from the repository root with the standard library on CPU.

```sh
umask 077
export CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES=''
export GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL='' HF_HUB_OFFLINE=1
python3 -IBS research/granularity_controls26/test_fixtures.py -v
sha256sum -c <<'HASHES'
094df2ac9521fd9e23054e388fc447ec9c4527e766ece394632cf1398c82ab3d  research/granularity_controls26/items.json
1586b5bca421e8a8b4da87d828642e9503ddbe031967fcc36705d89e6b5d3bb3  research/granularity_controls26/oracle.json
183350fb9b5b367b6709d651070e248a4d5ee9dde0ba809810836b04d31d63d4  research/granularity_controls26/test_fixtures.py
HASHES
```

Tests enumerate source subsets on finite alternatives and reject corrupted copies in memory. The checks assume the stated English readings and exact reported numbers. These paired controls cannot estimate error prevalence or establish reader behavior. No ratings were run.
