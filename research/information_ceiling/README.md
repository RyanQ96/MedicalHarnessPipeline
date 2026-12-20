# ES5 — What information was available to recover?

**Of eight initially unresolved findings, two were supported by the full exposed batch, three more by the stored abstract, and three remained unproven.** The two batch gains share one methods sentence. These are information sets, not competing actions, scored answers or eight independent experiments.

[Protocol](protocol.md) `a34c49a` · [19 masked packets](packets.json) and [source map](mapping.json) `bcbc4bf` · [Reader A](reader_a.json) `19c46cd` · [Reader B](reader_b.json) · [paired results](results.json). The [ES4 rubric](../local_read/rubric.md), original questions, local requests, fixed A lines, years, 11 nominees and negative control are unchanged. Four unexposed targets and one unnominated target remain outside the 11. Larger context does not repair absent nominations.

## The ceiling depends on the missing fact

| Information given to the judge | Identity | Result | Binding | All three, both readers |
|---|---:|---:|---:|---:|
| ES4 B · carried context | 5 | 10 | 3 | 3/11 |
| ES4 N · one nearest line | 5 | 10 | 3 | 3/11 |
| ES4 Q · one question-cued line | 11 | 10 | 3 | 3/11 |
| E · all originally exposed lines | 11 | 10 | 5 | **5/11** |
| F · entire archived abstract | 11 | 10 | 9 | **8/11** |

E added two joint supports over B or N for each reader. Relative to Q, A had already accepted both while B had not: **E resolved the prior disagreement**, not two previously unanimous failures of Q. No earlier grade was changed. F differed from E on only six main targets, all in two questions: three became supported, two stayed supported and one stayed open. For the other five, E and F are the same packet. No agreed support was lost. A full-context judgment is an empirical sufficiency check, not a mathematical maximum over every possible subset.

### 1. A better sentence was already available

**3.2 and 3.4, one paper.** Both readers independently cited `38091530#a2` with each fixed result (`#a9` or `#a10`). It says the investigators randomly assigned adults aged ≥60 to one dose of mRNA-1345 or placebo. This directly establishes original-study provenance, age, product, dose and comparison. The earlier choice `#a14` named these conditions in a conclusion but did not establish provenance for Reader B. Both archived planner requests were discontinuous. A single extra methods line is a **post-hoc sufficient witness**, not a separately tested sub-packet, an automatic selection rule or a new runtime closure.

### 2. The exposed batch lacked material

* **3.1 and 3.3:** both readers cited `37018468#a1` (bivalency) and `#a2` (own trial, single injection, subgroup components, age, placebo). Neither line was exposed in E. The cited pair is sufficient, not proven minimal: `#a2` already describes both A and B components. The original publication year comes from metadata, not the interim cutoff date.
* **6.2:** `39557487#a10` supplies frequency difference and CI; `#a5` was already carried. The shared witness also cites `#a3` (eligibility and random assignment, outside E) and `#a4` (45 mg once daily vs placebo, inside E). **One extra sentence from B cannot meet this contract.** Inspecting all 18 sentences, only `#a4` gives the 45 mg daily regimen; only `#a1` and `#a3` establish randomization. Those sets are disjoint and neither requirement is in the B bundle. This is a two-addition lower bound for this exact starting point and abstract segmentation, not a general minimum or a test of the two-line subset. From E, the cited group lacks only `#a3`.

### 3. Even the abstract did not establish the requested condition

* **1.2 and 1.4:** `32223112#a4` states six months of treatment. `#a5` says recurrence during the trial period without specifying its length. Neither establishes a numeric observation window for the requested endpoints. Arm percentages, HR, CI and identity are not the missing facts.
* **6.4:** F establishes randomized regimen and population. `39557487#a11` has the sleep estimate and bounds but no confidence level. `#a10` attaches 95% to frequency. No text states a common convention. Binding improves, but the result tuple remains incomplete. More retrieval or expert review may help; neither was tested.

**Control:** both E and F explicitly contradicted the swapped product. The E witness was the RSVpreF conclusion `37018468#a12`, the F witness the assignment `#a2`. The latter completes other design conditions without changing the identity conflict. This is one control, not a false-positive estimate.

## Verification and limits

Both research sessions froze their readings before exchange. They agreed on all 19 IRB codes and cited groups, including unresolved nulls. This is not independent clinical validation; both had seen ES4. In the 11 nominees, two had previously failed binding and three mapped to discontinuous requests. A packet judged sufficient here need not be reachable by a writer. The five new supported targets cluster in only three reports.

E uses 57 distinct abstract lines across six reports. F has 75; 18 were reconstructed from the same hash-pinned documents, not historical reader inputs. No title or full text entered. For each report `mapping.json` records exact abstract hash, offsets, exposed IDs and packet-to-source correspondence. Every sentence was unique, matched literally and covered the stored abstract in order up to whitespace. All six abstracts were available. The only proper cost comparison here is information supplied; there were no new model calls, searches or answer evaluations.

From the worktree root:

```sh
D=research/information_ceiling
PY=/home/qiurui96/MedicalHarness/.venv/bin/python
CUDA_VISIBLE_DEVICES="" "$PY" -B "$D/pack.py" ../wt-evidence-first-97478af1/data --check
CUDA_VISIBLE_DEVICES="" "$PY" -B "$D/score.py" --check
```
