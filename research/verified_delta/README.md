# ES7b — terminal deltas are conditional, not self-verifying

**Do not use this as an automatic RLVR reward.** Given an exhaustive audited fact representation and trustworthy independent references, set accounting separated real information gain from better use of existing material. With the same apparent assurances but a hidden shared source error, it positively credited a false result. A legal ID, an explicit citation, repeated agreement and a complete-looking answer are not independent verification.

[Protocol](protocol.md) and [contract](interface.md) `73f86ac` → [symbolic registry](registry.json), [cases](fixtures.json) and [separately hand-written expectations](expectations.json) `1f2cc86` → [comparator](vector.py) and [audit](audit.py) `c285e51` → [all results](results.json). The comparator receives neither the case name nor key. A single author constructed the fictional assay and expectations before implementation, not a blind external panel. No real answers, medical inference, fitted parameters or training examples.

## What was checked

41 stress checks on **one** fabricated registry, not 41 studies. The comparator returned 28 scientific vectors drawn from just **four** distinct normalized STOP fixtures; 13 were null. All 40 checks within the stated observability assumptions matched every expected field, including 13 refusals. The one deliberate violation of those assumptions produced a wrong positive. These are unit tests, not a coverage rate for biomedical text.

| Case | Result relative to its own STOP | Why keep separate components? |
|---|---|---|
| `novel` / `carried` | Both gain 1/3. Only the first requires the added line. | The duplicate gate line in the second helps deliver a previously available fact, not new evidence. |
| `two_gains` | Two gains; only one fresh. | Do not attribute both to newly supplied information. |
| `all_ids`, `no_support`, `role_collision`, `claim_and_padding` | No clean gain; one unsupported proposition each. | Correct number and even an exact supporting citation mixed with unrelated ones cannot buy a clean slot. The conservative veto can also reject an otherwise useful claim. |
| `wrong_subject`, `wrong_report`, `threshold_boundary` | False and unsupported each time. | The same expression can change meaning under a different binding. `<12` and `<=12` are different reported rules, not rounding variants. |
| `same_semantics`, `verbose`, `duplicate`, `alias` | Reordering and repetition confer no extra credit. Duplicating the new finding gains one slot, not three. The alias returns the same canonical action and vector. | Verbosity still cost 47 additional fixture completion tokens. A downstream logger must deduplicate by state, canonical action and execution identity; two handles are not two independent trials. |
| `abstain`, `abstain_both` | Abstaining after an informative STOP loses one required fact and one other verified fact. If both deliberately abstain there is no change in coverage, no positive credit, and a prompt cost. | Neither malformed output nor unknown truth is a valid empty answer. Silence is not a refutation. |
| `replace_right`, `forget_side_fact` | Net 0 with a gain and a loss; net +1 while losing a correct non-target fact. | Even a correctly computed coverage gain can conceal damage. |
| `drop_error`, `explicit_refutation`, `correction` | All remove a wrong claim; only the latter two explicitly disprove it. Refutation alone adds no positive coverage; the correction also supplies the right fact. | A conflict can help. Counting removed false and unsupported claims, refutation and correction as additive rewards would double count. |
| `stuffing`, `false_denial`, `conflicting_denial` | No gain. False propositions or false denials are recorded, and contaminating a slot blocks its clean coverage. | Preserve the complete answer, not just its best subset. |

**Missingness:** 3 invalid envelopes (policy-supplied denominator, cost or unregistered action), 3 invalid terminals (unknown or invisible citation, broken assertion), 2 missing terminals, and 5 cases of unknown truth, disagreement, incomplete review, or absent/dependent provenance. None received zeros or negatives. Cost was unavailable in six cases including `no_meter`, whose science was still computable. Costs are signed `[additional source lines, prompt tokens, completion tokens]` from fixture telemetry. There is no scalar, default zero or preference label. In a real experiment count all attempts, abstentions and unresolved rates by action; otherwise a policy can evade assessment by inducing invalid or disputed outputs. Null alone does not close that loophole.

## Failure with identical information

`novel` and `hidden_common_error` have byte-identical canonical inputs. Both the visible west measurement and nominal reference say 12. In the second world they inherited the same mislabeled measurement; the separately specified true value is 14. In both worlds the code returns `fresh=[W]`, `coverage_delta=+1`, no new false claim. In the second it should report no gain and one false claim, even though the citation matches. Any function of these observations has the same output distribution in the two worlds. It cannot be reliably correct on both; without validated independence or new observations, withhold positive credit. A distinct origin string is **not** proof of provenance. This is a counterexample to unconditional correctness, not a frequency estimate.

## Where machine checking ends

* **Exact given trusted inputs:** immutable memberships, visibility and alias resolution, syntactic status, exact expressions and subject/role bindings in this single-valued algebra, fixed denominators, set transitions and metered deltas. The Grader checks external records; it is not a secure storage or attestation service. A policy able to rewrite the registry, approved review or meter is outside this boundary.
* **Independent judgment still needed:** defining complete and clinically meaningful requirements; checking the original source, edition, units, analysis and population; identifying all positive and negative assertions, omitted qualifiers, equivalent wording and shared lineage; judging whether citations jointly support each claim, whether it was already supported, and whether excluding a competing interpretation helps. Reordering normalized facts is **not** a paraphrase-robustness test on prose. Real multi-sentence evidence is not modeled by requiring each ID to prove the whole claim. Preservation here covers verified positive slots, not all nuances of prose or every earlier valid denial.
* **Decision:** [the real windows](../marginal_terminal/README.md) have no terminals and [the privileged ceiling](../terminal_ceiling/README.md) indicates scope and saturation problems before the writer. First establish a separately frozen panel with genuine recovery opportunities and preservation controls. If later authorized, fix the executor and run each real addition and STOP once, record failures, and obtain two independent blinded assessments per output plus source validation and unresolved-case adjudication (18 outputs would mean 36 first-pass assessments, not 36 independent cases). Publish the observed vector and uncertainty by family before deciding whether model behavior is the bottleneck. No current basis for SFT, RLVR, or the claim that adding evidence is ineffective.

Reproduce from the worktree root:

```bash
CUDA_VISIBLE_DEVICES='' /home/qiurui96/MedicalHarness/.venv/bin/python -B research/verified_delta/audit.py --check
```

Results SHA256 `b5459093c4da4ab5f832280dc6d5224193ade9b086cbf2478733c4a80e70cf1e`.
