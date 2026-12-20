# ES9 / R-01 — distinguish two report-retention failures

**Pause the neural-only pool change. Keep the two diagnostic interfaces.** The four missing primary reports at the first cut never reached the neural scorer. The four additional losses at the Writer cut *were* scored (including neural ranks 1 and 2) but received neither a context block nor a residual line. These are different problems. No terminal or task score was measured.

[Protocol](protocol.md) `2e96363` → [historical replay and anonymous control](replay.py) + [sealed pools](pools.json) `44e5a20` → [privileged diagnosis](diagnose.py), [audit](audit.json) and [support checks](checks.py). All twelve fixed [ES8](../opportunity_census/README.md) windows, including failures. Labels and prior observations were known to the researcher. Keeping them out of the control function and committing its outputs before the join does **not** turn this post-hoc audit into a blind test.

## R-01 decision ledger

| Finding | Interface | Can the next step run? | Real terminals | Disposition / restart gate |
|---|---|---|---|---|
| Four primary reports ranked 333–799 before neural scoring. None of the four has a stored neural logit. | First retrieval → `Harness._rank_articles`, **before** the 256 cutoff | Can test first-round metadata-only shortlist rules separately. Cannot replay an unscored article's neural result offline. | 0 | Keep diagnostic. Restart a prospective, fixed-depth shortlist trial only with a label-free rule, displaced-source accounting and authorized scoring for changed candidates. No new search implied by these twelve. |
| Anonymous top-30 neural order retained 8→8 primary reports, +0/−0. It replaced 143/360 document slots. | `candidate_pool` after fusion | Exact pool comparison completed. Changed-pool sentence selection is not observable. | 0 | **Pause.** Predeclared strict improvement with no source loss failed. Reweighting the same shortlist cannot introduce an unscored report under this control. Do not tune on these IDs. |
| Four eligible primary reports not in the detailed four-document queue missed all lexical fill slots. | `context_spans` → ordered 36-line Writer input | Historical allocation and realized exposure identifiable. Exact sentence replay only on 04 under stable passage identity. | 0 | Keep diagnostic, pause downstream counterfactuals. Restart with an immutable ordered round-zero passage/candidate snapshot or an equivalent exact log, plus exact reconstruction of all original ordered windows before varying allocation. |
| A shown paper may still lack the decisive binding. | Writer input → requirement-level support | Can independently review the two partial and two preservation cases. Cannot infer terminal improvement from exposure. | 0 | Before a Writer run require a separately locked informative contrast, preservation checks, independent reference review and execution approval. No learning signal from this census. |

## 1. Reconstructing the document boundary

Pinned W11 source `3e92100`: `pipeline.py:72–104,161–178,183–238,251–306`; `selection.py:50–88`; `index.py:13–22`. W11 D retains the first pipeline as its prefix. Only the first plan/retrieve/select and the first-round document projection are used. `rounds['0']` is the post-rerank per-round score, **not** cumulative `rrf`. No use of final priors, later `read` flags, later selections or answers. No new BM25 or neural calls.

* PubMed and PMC per-query ranks are initially fused. Their individual lists are not archived here. The first rerank `keys` give the top 256 of that lexical fusion, sorted with document-key tie break. Neural rank is the stable order of the stored question-conditioned logits. The original neural input may include a PMC passage; the logits are observations, not new predictions.
* For lexical rank `L` and neural rank `N`, the second fusion is `1/(12+L) + 0.9/(12+N)` inside the shortlist, `1/(12+L)` outside. For outside items only, inversion of that stored single term recovers `L`; this is not independent evidence for the raw search order. All recovered ranks form a permutation per question. Across **20,732** first-round document occurrences, the reconstructed scores matched exactly; all 12 ordered top lists with four-decimal scores and all 12 ordered pools matched. One tied-logit excess in 05, no cutoff ties in either arm.
* The only ablation takes the same 256 anonymized positions/logits and returns 30 in stable neural order. No extra articles scored or query-specific rules. The output set is always within these 256. Indeed every unscored item has a strictly lower lexical term than each of those 256; no unscored item can enter the first 30 under the historical nonnegative bonus either. **After the shortlist is fixed, the four recoveries are outside the tested action space.**

## 2. Allocation, not an invented second replay

Ranks are one-based. `Queue` is the position among eligible abstracts **after** promoting at most two syntheses from the first ten; only positions 1–4 receive a context block. `Priority + fill` counts all 36 slots, not target-specific evidence. `Positive` counts distinct eligible target abstract sentences with nonempty weighted-term overlap, sufficient for strictly positive lexical score but not a rank. Dashes outside the scored set mean unobserved, not rank zero. `Excess` is retained eligible candidate count minus the initial logged count.

| Q | Primary PMID | Lexical | Neural | Fused | Queue | Priority + fill | Positive | Shown | Excess |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
|01|26551272|36|13|20|20|33+3|8|0|272|
|04|30673543|27|10|14|14|27+9|13|6|0|
|05|34077499|468|—|468|—|31+5|—|0|42|
|06|36449413|47|6|12|12|35+1|15|0|261|
|07|28304224|333|—|333|—|30+6|—|0|103|
|11|23107252|675|—|675|—|32+4|—|0|159|
|14|34347860|53|1|6|7|33+3|14|0|91|
|18|16582428|30|2|6|5|28+8|9|0|242|
|21|7573395|25|1|1|1|30+6|11|9|54|
|22|21804566|26|8|10|10|30+6|7|1|25|
|23|23258413|73|1|4|4|24+12|6|6|32|
|24|14684828|799|—|799|—|29+7|—|0|157|

Original selection uses candidates of at least 30 characters. The first four eligible reports after the limited review promotion get up to eight result-tail sentences plus up to two lexically ranked setup sentences apiece. Without a results marker the tail starts at the last seven. Then come positive-overlap non-title candidates, with per-document cap 10, `(paper,text)` deduplication and final source-order display. Display order is **not** priority rank. Setup identity can be unknown while its capacity is known: enumerate the possible zero/one/two setup choices, deduplicate against the tail, and bound the occupied slots. Both bounds coincide in all 12 windows; mandatory tails agree with the log. **362/432** slots were consumed by priority, 70 by lexical fill, of which 54 went to other reports and 16 back to the priority reports.

* **01/06/14/18:** outside the first four, all with positive candidates, but none selected from the remaining 3/1/3/8 slots. Not a lack of eligible text, nor necessarily a zero score. Only 14 had review promotion among these four: it moved the target from eligible position 6 to 7, already outside the four. In 18 one preceding document lacks an eligible abstract, so fused 6 becomes queue 5. Removing promotion alone is not supported as the explanation for these four losses.
* **04/22:** outside the blocks yet retained via fill, six lines and one line respectively. Their binding gaps are the LEAP identifier/arm antecedent and the rice Hd3a link. **21/23:** in priority and locally sufficient under ES8. These cases refute both “outside four means unreachable” and “any line implies complete coverage.”
* **Observability boundary:** `retrieve` adds passages keyed by PID into the retained dictionary without recording which round first supplied each one. Counts on the same pool exceed the first-event counts by **1,438** total (11 windows; +25 to +272). Later passages alter document frequency, normalization and fill competition. No contaminated passage was used to compute a historical rank. For 04 only, under fixed PID content and append-only insertion, all 484 eligible candidates were accounted for; the pinned lexical/context path reproduced all 36 IDs in order and their text. This is conditional reconstruction, not a stored per-round passage certificate. Elsewhere exact setup/fill ranking, which other sentence beat a given candidate, and effects of a different pool are unknown.

## 3. Collateral and scientific counterexamples

| Source units | First round | Scored | Historical pool | Neural-only pool | Historical Writer | Pool gains / losses |
|---|---:|---:|---:|---:|---:|---:|
|12 fixed target reports|12|8|8|8|4|0 / 0|
|15 additional locked source reports in the same questions|14|12|11|12|10|1 / 0|

The sole additional source is 01's **other** trial (ACCORD, PMID 20228401; lexical 106, neural 16, fused 37), not the SPRINT target. One additional 07 paper was absent even from round zero, so 12/12 first-round availability does not extend to the whole questions. No previously pooled locked source was lost. Nonetheless the alternative excludes **27/87 previously visible documents across 10 windows**, including 10 priority papers, making 105 previous line IDs unavailable from the new pool. This is structural displacement, **not 105 lost facts**. Example: the new pool excludes all 10 lines of the specialty-clinic report in 06 and all 10 lines of the different upadacitinib trials in 14; the outcome can be helpful, harmful or neutral. Abstract loads 577,229 vs 578,147 characters, not equal contexts, token or latency costs.

Document/analysis checks from the frozen [ES8 source audit](../opportunity_census/audit.json): 01 E34 agrees numerically with SPRINT but comes from a later joint analysis. 05 has a same-registry subgroup TIR report, not the overall adjusted HbA1c result. 06 retains a safety update rather than the CDR-SB result. In 07 a review gives the same HR but lower CI bound 0.72 versus 0.79 in the primary paper. In 14 E36 is a different drug and week. In 18 generic N-terminal deletion is not explicit identification of Δ147. A matched acronym, registry, number, or citation ID is not itself successful retention of the requested analysis. No writer behavior, causal answer benefit or training preference has been measured.

## Reproduce from the isolated worktree

```bash
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
D=research/retention_cuts
CUDA_VISIBLE_DEVICES='' /home/qiurui96/MedicalHarness/.venv/bin/python -B "$D/replay.py" --check
CUDA_VISIBLE_DEVICES='' /home/qiurui96/MedicalHarness/.venv/bin/python -B "$D/diagnose.py" --check
CUDA_VISIBLE_DEVICES='' /home/qiurui96/MedicalHarness/.venv/bin/python -B "$D/checks.py"
```

`pools.json` SHA256 `92588f77f67036fe92cfc426597421dc835d8221ba54b58228524741ddaca1d4`; `audit.json` SHA256 `443faf0d50884c6c6f007702ffbfb5952592213a89a42683e77835a8ebfa9f47`. The ablation script does not import the reference join. No competition changes, retrieval, GPU access, trial terminals or training.
