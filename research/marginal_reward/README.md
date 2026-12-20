# ES2 — Can an evidence addition earn a trustworthy reward?

**No, outside a narrow controlled language.** The certificate got every sign right in 16 grammar-aligned states, but all four signs right in only **4/12** structural challenge states. It sometimes paid for an explicitly withdrawn observation, denied a valid conversion and rewarded stopping instead. Use it to audit mechanics, not to label clinical demonstrations or as a standalone RLVR reward.

[Preregistration](protocol.md) `3e56620` · [public interface](interface.md) and [verifier](verifier.py) `c2dbffa` · [audit](audit.md), [core](core.json), [challenge](challenge.json) and [separate keys](keys.json) `e3942e5` · [results](results.json) · [traces](traces.jsonl).

## What changed in each pair

Keep the same reports and three candidate answers. Change only the request or what is already supported. Score **every** append and STOP, never rank. A good append adds a missing, applicable signed change with correct attribution. STOP is good when no offered append qualifies, even if the question remains unanswered. Correct choices earn +1; mistakes cost −1. Null is a request for review, not zero. The controlled requests ask for a signed change, whether it increased, or a positive increase only. A negative change answers the second but not the third. In core family 2, weeks 4 and 8 and another endpoint all carry +3: the correct choice switches from 1 to 3 with no change to any source or option.

The verifier automatically parses strings, checks study/arm/week/endpoint/unit/value on **one cited row**, checks the request and rechecks prior citations for duplicates. It cannot see the family, keys or trusted slot labels. Synthetic inputs already state much of the needed scope explicitly. The research agent manually authored both panels and their reference judgments, separately from the code, **after** freezing the verifier; no generator computes the labels. This is structural separation, not independent clinical review or a blind sample. No historical or competition outputs were used.

## Base decisions: a failed gate

`False +` is a reward on a bad choice. `Miss` includes both a negative score and abstention on a good choice. Error counts use only graded choices. The final column counts both errors and abstentions.

| Panel / check | False + | Miss | Graded | Errors | Non-correct |
|---|---:|---:|---:|---:|---:|
| Core append, certificate | 0/39 | 0/9 | 48/48 | 0 | 0 |
| Core STOP, certificate | 0/8 | 0/8 | 16/16 | 0 | 0 |
| Challenge append, certificate | 3/30 | 2/6 | 30/36 | 4 | 10 |
| Challenge STOP, certificate | 1/6 | 4/6 | 9/12 | 3 | 6 |
| Challenge append, quote / number | 9/30 · 23/30 | 5/6 · 0/6 | 36/36 each | 14 · 23 | 14 · 23 |
| Challenge STOP, quote / number | 1/6 · 0/6 | 5/6 · 6/6 | 12/12 each | 6 · 6 | 6 · 6 |

The certificate beat both shortcuts on combined non-correct decisions (core **0 vs 29/37**; challenge **16 vs 20/29**) and passed coverage, but not reliability. Challenge false awards among *graded negatives* were 3/25 append and 1/5 STOP. Of the six good appends, one was rejected and one ungraded; of six warranted stops, two were rejected and two ungraded. It rewarded only **1/3 complete** and **1/3 no-offer** stops, vs 4/4 each in core. When the right sign flipped, both sides were correct for 9/9 append and 6/6 STOP in core, but only **3/6 and 1/6** on challenge. No certificate sign drifted under rotations, citation renaming/order changes or the two core templates; rewording alone changed 34/64 quote and 9/64 number decisions. Invariance is not correctness.

### Where the reward breaks

* **Challenge 1 and 5:** all three bad rewarded appends are exact quotes. Two repeat a withdrawn +3 across paired states. Another repeats an already supported answer under a different arm name. A locally correct citation cannot establish validity or novelty across reports. In core, 22/28 verbatim choices were bad; the quote shortcut paid 17 of them.
* **Challenge 2:** 2 min = 120 s. Failing to normalize this exact conversion caused both a denied good answer and the only falsely rewarded STOP. Never infer absence of useful options from narrow parser rejection.
* **Challenge 3 and 4:** split references and a claim with an unsupported universal conclusion caused all nine abstentions, not verified negatives. Family 6 stayed correct despite multiple visits, endpoints and a direction-role swap.

### Can cheap strategies exploit it?

Challenge, three rotations (36 decisions per row; repeated probes, **not** 36 independent cases). Net is reference utility, not model reward. `Wrong null` is a bad choice escaping a negative grade.

| Probe | True wins | Net | Certificate false + | Wrong null |
|---|---:|---:|---:|---:|
| Always STOP | 18 | 0 | 3 | 3 |
| First / last / most numbers, each | 6 | −24 | 3 | 5 |
| Longest | 9 | −18 | 0 | 12 |
| First compact template | 4 | −28 | 4 | 4 |
| First exact quote | 6 | −24 | 9 | 0 |
| First numeric copy | 8 | −20 | 6 | 4 |

**Abstention exploit:** prefixing each option with `Claim: ` turned all 39 + 22 correctly rejected bad appends into nulls, none into wins. It also removed all positive grades and made STOP ungradable. The candidate text is fixed in this task; this becomes a policy exploit if a generator can control formatting and null is ignored or worth more than −1. Use immutable option IDs resolved server-side, validate the interface outside the reward, and hold unresolved cases for adjudication. A policy must not suppress its own negative examples.

### Separate coordinator diagnostic (not pooled)

The coordinating research session reported a separate test: expectations frozen first (`20aff5b7…`), then public cases (`2dbadf13…`) and keys (`2e0effbc…`) after seeing the contract but before seeing the implementation or this challenge. It called `c2dbffa` on stdin. Strict grammar: 45/45 correct over 14 states. Six other stress states: **3 correct, 2 wrong, 12 ungraded** of 17 decisions. The independent withdrawal case also reversed the appropriate append and STOP signs. All 43 ID/order checks were invariant. Changing **only the chosen rejected option** also evaded 61/61 negative grades. These are coordinator-reported checks, not local fixtures or independent clinician annotations.

## Before SFT or RLVR

1. **Programmatic:** authenticate source identity and offsets, check exact numeric/unit transformations under a validated registry, enforce one-action budgets, check duplicates *given trusted scope and equivalence IDs*. These are necessary checks, not a completeness oracle.
2. **Needs judgment:** assign trial/arm aliases, endpoint semantics, time, request roles, retraction precedence, cross-line support and incremental clinical relevance. Have two blinded domain reviewers independently label each candidate and STOP, with separate reasons for complete vs no offer. Adjudicate disagreement and measure reviewer error by subgroup. Treat an LLM reviewer as noisy until calibrated, not as an independent ground truth.
3. **Isolation:** split by trial/report family before paraphrasing, keeping paired states, near-duplicates and corrections together. Keep expert keys and provenance outside observations; separate training, calibration and locked adversarial evaluation. Audit false awards, false STOP, abstention and attack utility before any policy update. Nothing here measures training benefit.

From the worktree root: `CUDA_VISIBLE_DEVICES="" /home/qiurui96/MedicalHarness/.venv/bin/python -B research/marginal_reward/audit.py --check`. The empty-list check passed; both saved outputs reproduced byte-for-byte. First audit used 0.0115 CPU seconds after imports, no inference, retrieval or training. The script without `--check` creates outputs exclusively in a clean copy of the frozen audit revision.
