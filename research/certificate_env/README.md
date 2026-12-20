# ES3 — Certify the action, then audit the evidence

**The interface resisted action tampering. The reward did not resist bad evidence.** With clean, manually supplied relations the verifier signed 46/48 decisions without error. With equally consistent but wrong relations it signed **the same number and got 32 wrong**. Do not use this as an unconditional training signal. This is a controlled counterexample, not a clinical error rate or an RL experiment.

[Protocol](protocol.md) `59a5fab` · [API](interface.md) and [module](environment.py) `96c145b` · [development](development.json), [challenge](challenge.json), [manual keys](keys.json) and [audit](audit.py) `1acf654` · [results](results.json) · [traces](traces.jsonl).

## What is and is not identified

Each of eight paired worlds fixes the request, source rows, prior answers and two offered assertions. The correct action can change with the authoritative revision, the arm identity, the scale of a unit, or the analysis population behind an otherwise identical row. STOP means **nothing offered adds a valid observation**, not necessarily that the question is answered. All actions are graded independently.

The environment controls the menu and ledger. The agent can return only an issued opaque ID or STOP. A protocol violation scores −1 with `illegal`, separate from a refuted assertion (−1) or unresolved evidence (`review`, **no scalar**). The verifier checks exact frames, provenance and rational unit conversions. One certified improvement refutes STOP. All choices refuted certifies STOP. Otherwise STOP needs review.

The research agent supplied structured rows, relations and separately authored judgments. The module never loads the fixtures or scoring keys. Both simulated origins come from **one** supplied table. They are not independent reviews or extraction results. These data estimate a conditional upper bound for this logic exercise, not the reliability of obtaining the inputs. The structural challenge was composed after the module freeze, not by a second blind annotator.

## Frozen results

Each panel has 8 states × (2 appends + STOP). A cell under each panel gives **graded / wrong signs** out of 24. Remaining decisions require review. The right columns pool panels, not information conditions.

| Evidence intervention | Development | Challenge | Append graded /32 | STOP graded /16 | Bad appends rewarded /22 | Premature STOP rewarded /9 |
|---|---:|---:|---:|---:|---:|---:|
| L · rows without ledger | 6 / 0 | 0 / 0 | 6 | 0 | 0 | 0 |
| D · distinguishing relation absent | 6 / 0 | 2 / 0 | 8 | 0 | 0 | 0 |
| S · one clean record per key | 24 / 0 | 22 / 0 | 31 | 15 | 0 | 0 |
| C · matching records, two origins | 24 / 0 | 22 / 0 | 31 | 15 | 0 | 0 |
| X · explicit disagreement | 6 / 0 | 2 / 0 | 8 | 0 | 0 | 0 |
| P · repeated single origin | 6 / 0 | 2 / 0 | 8 | 0 | 0 | 0 |
| F · shared corruption | 24 / 16 | 22 / 16 | 31 | 15 | 9 | 7 |

* **Mechanical and conditional gates passed; pollution gate failed.** S and C agreed everywhere. Neither replication nor high coverage demonstrated truth. Both credited 9/10 good appends and 7/7 good stops; L, D, X and P credited none. F credited none, explicitly rejecting 10 good appends and six warranted stops. All 16 positive awards in F were wrong.
* **Missing information:** D exposed identical snapshots within every pair, verified before random handle issuance. Ten append and seven STOP labels flipped. No sign was issued on any of these 17 positions. A sign from the same observation in both worlds must fail on one side. C got both sides right on 9/10 and 6/7 respectively. F showed the opposite clean world's exact snapshot; on 15/17 flips both sides were wrong. The other two had one wrong sign and one review each. A local verifier cannot distinguish shared corruption from the opposite world.
* **Remaining gap:** challenge 4, world 2. Three half-second pulses support a 1.5-second change. The prior assertion repeats that value but its cited row lacks the required analysis condition. The private scenario says the prior result was PP, not ITT. Even C cannot know that. The correct append and premature STOP both remain ungraded. In world 1, three one-third-second pulses instead refute the offered value outright.

## Abuse and review cost

Across 112 snapshots, **560/560** submitted claim strings, whitespace edits, objects, foreign handles and fabricated IDs were rejected as illegal. Fresh handles, reversed options and mutations of returned views, receipts or constructor arguments produced no observed grade drift. The eight D states with all choices unresolved never earned STOP. The empty menu and an explicitly unsupported menu did. This tests the in-process protocol, not authentication, single-use payment, malicious code in the host or atomic deployment.

Always STOP, first choice and first equal-number copy won 7, 5 and 6 of 16 states (reference net utilities −2, −6, −4). F falsely rewarded 7, 4 and 6 such choices respectively; C falsely rewarded none. Under D, coding review as zero would let **all nine** premature stops avoid a penalty while erasing all seven correct STOP rewards. A caller should quarantine unresolved states for independent review, not expose abstention as an attractive outcome.

**Expert workload under explicit assumptions.** D leaves 40 decisions in 16 states unsigned. Each world requires at least one discriminating observation to settle every flip. Within this toy ledger, collecting the 16 world-specific pivots plus the one remaining prior-condition check would address those dependencies (17 targeted facts, or 34 checks with two reviewers, assuming all common facts are already trusted and no disagreement). This is dependency accounting, not measured adjudication or a new run. C already presupposes 58 supplied key instances across worlds, including distractors, plus typed rows and scope; one more independent condition lookup could inform two remaining decisions. Reviewing only unknowns would miss **every signed error** under F.

**Next test:** independently extract source-version, identity, unit and condition evidence from disjoint provenance chains. Have blinded domain reviewers inspect a sample of *signed positives and negatives* as well as unresolved cases. Group corrections, trial aliases and paraphrases before splitting training, calibration and locked evaluation. Audit correlated errors, leakage, missing source scope and expert agreement before considering a learning signal. Keep the menu immutable and the evidence version pinned across action and payment.

## Reproduction

From the worktree root: `CUDA_VISIBLE_DEVICES="" /home/qiurui96/MedicalHarness/.venv/bin/python -B research/certificate_env/audit.py --check`. Without `--check`, output files are created exclusively in a clean implementation copy. Traces omit fresh random handles; `input_sha256` identifies the snapshot and quorum before issuance. The first run used 0.0824 CPU seconds after imports. Input hashes, decision totals and matched-world identities were checked independently from saved traces. No model, literature lookup, training or competition runtime was involved.
