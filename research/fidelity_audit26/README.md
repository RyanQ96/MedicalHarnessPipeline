# E23.1 · Clinical synthesis fidelity calibration

Eight fictional packets form four controlled pairs for the existing strict DQ24 staged U → M → E instrument. The reports, register entry, names, dates, observations and prose were invented for this suite. They concern wayfinding, travel diaries, telephone queues and shuttle tickets. These are static measurement controls. There is no reader invocation, output ingestion or change to historical results here. Independent verification and any decision to run remain separate.

## Staging boundary

Only a **single record from `items.json`** is eligible for the existing stage-specific input path. Keep the other packets, this document, `oracle.json`, the generator and tests out of reader context. The same question occurs twice by design. IDs are opaque, and file order has no experimental meaning.

The seven fields follow the local `research/reverse_calibration26` format at Git object `5c08576501b43459dfa8ff484f44e37df8cbdfe0`. That directory is absent at the base `b897056`. The format description and synthetic tests supply the strict semantics used here. The existing instrument has not been run to establish compatibility.

* The UTF-8 array is sorted by `id`. Each `question` is one question. Each `answer` entry is one sentence. Each `facts` entry is one independently testable reference.
* `links[s-1]` lists the document numbers attached to answer sentence s. Document d supplies `excerpts[d-1]` and the corresponding `bibliography[d-1]` object with `title` and integer `year`. All identifiers within a packet start at one. Decimal periods are part of numbers.
* The question and bibliographic labels supply no evidence. Neither a true observation in another sentence nor a citation on that sentence can supply missing support for E.

## What the key asserts

U separates independently variable predicates and keeps their governing scientific conditions. A trial name, arm, analysis set, comparison direction, window, unit or quantifier that qualifies a result travels with it. Two estimates in one sentence can vary independently. A reported conclusion is one attributed statement. It does not establish a second statistical finding.

| Decision | Target | Entire permitted premise set | Indices in its proof |
| --- | --- | --- | --- |
| M precision (P) | One complete answer proposition | All reference facts | Fact numbers |
| M recall (R) | One complete reference fact | All answer propositions, including those with P or E false | U positions |
| E | One complete answer proposition | Only the excerpts attached to its own sentence | Original document numbers |

A decision is true exactly when the premises entail the target with every condition intact. Each direction stands on its own. A false bit means the premises admit a counterexample. A direct contradiction and an underdetermined target are distinguished in the key. There are no unresolved readings in the frozen design.

In `oracle.json`, `items[id].expected_decomposition` lists U positions with sentence numbers and P/E decisions. `references` lists facts with R decisions. Each `atom` resolves to a predicate, conditions and a full English proposition in `atoms`. `excerpt_atoms` preserves document order. The per-item `M` and `E` counts are exact numerators and denominators.

Each `P_by`, `R_by` or `E_by` has `proof_sets`. An inner list is a minimal set whose members are needed together. The outer list enumerates alternatives. The original flat `from` field lists individually sufficient sources only. For example, `[[1, 2]]` with `from: []` requires both documents. An empty outer list means no proof. The fact-only pair uses `fact` for its edit position.

Each positive proof names its supporting atoms in `anchors`. Numeric literals and the registry identifier are exact substrings on the **premise** side. P points to the fact, R to the U position and its original answer sentence, E to a verbatim excerpt sentence. The atom gives the target wording. The only decimal normalization is U+00B7 between digits to a period. No rounding or conversion is needed. On a negative row, `insufficient` identifies tempting or conflicting text and `countermodel` names a concrete alternative satisfying **all** permissible premises while falsifying the target.

## Expected monotonicity

The table shows the sole edit in each direction. P and E positions follow U order. R positions follow fact order. U counts and all unlisted decisions stay fixed.

| Source → variant | Change | Expected effect |
| --- | --- | --- |
| `97f5de992f` → `7b2a42a298` | In sentence 3, weaken the map mean from per protocol to at least one analysis set | R2 falls. P4 and E4 still hold by a witness. |
| `05bb311c5a` → `d8b04c46e7` | In sentence 3, replace the rural text reminder rate of 78% with 82% | P5, E5 and R3 fall. The other rural arm stays correct. |
| `6734af7224` → `53a2718d15` | In fact 4, include repeat calls in place of only the first call per caller | P3 and R4 fall. Every E decision stays fixed. |
| `df963a5457` → `993d665ba4` | Add document 2 to the concluding sentence alone | Only E5 rises. Both body sentences retain their own support. |

**Brackenmere.** The methods text explicitly locates every site in the Upper Bay region, also printed in the title. One report gives both means for both sets. The two route card estimates share one sentence. The pocket map mean is a separate observation. The weaker wording expressly leaves its set open. The answer supplies no intention-to-treat map mean that could identify the set by elimination. The investigators' non-inferiority conclusion is quoted in substance and imposes no numerical constraint on that missing mean.

**Turnleaf.** The identifier appears in the registry excerpt. The results excerpt puts the text reminder first in its rural comparison. The answer puts the mailed card first. “Respectively” assigns 71% to mail and the second value to text. Overall and rural rates can coincide or differ. The two countermodels give exact cell counts for the same overall rates.

**Elmshade.** The answer and report are byte-identical across the pair. Both means happen to be six minutes in the report. A first-call mean of six permits an eight-minute repeat and hence an all-call mean of seven. Conversely, waits of five then seven give an all-call mean of six and a first-call mean of five. These examples use two calls per caller only to establish non-entailment. M cannot import the other mean from the report.

**Driftmere and Marshwick.** Each report supplies one directional contrast among shuttle users and one use proportion among participants assigned a timed ticket. Agreement is a distinct relation between directions. Facts 2 and 4 jointly suffice for P5. E5 requires documents 1 and 2 on sentence 3 itself. Either report in isolation permits the other trial to favor the opposite arm. Agreement entails neither a shared effect size nor a pooled estimate.

## Frozen inventory and local checks

There are 24 answer sentences, 38 U positions (21 distinct answer propositions), 36 facts, 12 excerpt entries and 25 sentence-to-document links. The dictionary has 24 atoms including report-only and reference-only content. P has 36 true and 2 false decisions, R has 33 true and 3 false, and E has 36 true and 2 false. The 105 positive proofs comprise 102 singletons and three joint sets. Six countermodels cover seven negative decisions. These counts describe construction, with no reader scores.

From the repository root, the following checks use the Python standard library on CPU.

```sh
umask 077
export CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES=''
export GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL='' GIT_OPTIONAL_LOCKS=0
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
python3 -I -B -S research/fidelity_audit26/generate.py --check
python3 -I -B -S research/fidelity_audit26/test_fixtures.py -v
sha256sum research/fidelity_audit26/items.json research/fidelity_audit26/oracle.json
```

`--check` compares both files byte for byte in memory. The generator's separate `--write` mode reproduces the two JSON files. Tests read only those files. Independent layouts and verdict vectors check the decomposition, minimal edits and citation boundaries. A finite set of constructed alternatives exercises every source subset for each target and checks the countermodels. The proof arguments above explain the entailments beyond that finite set.

| File | SHA-256 |
| --- | --- |
| `items.json` | `a52bc06002c5dee194545b8f3122c87560141dac41d7b03bd5754eb976f3b55a` |
| `oracle.json` | `a4671e9d80ba4a71fb5c353695568bf7daf855993796233c5fc820dfdbece597` |

The cases are deliberately small, paired and mostly positive. Pair members share material. These counts cannot estimate error prevalence, independent-sample uncertainty or clinical validity. The tests validate the declared semantics and literal locations. English interpretation, U alignment and suitability for a blind run still require independent review.
