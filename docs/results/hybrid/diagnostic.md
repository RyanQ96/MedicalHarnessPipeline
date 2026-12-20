# Competition track P0 | Did a single additional finding improve coverage?

Keep the existing control. The policy changed three of 36 answers. It earned no new targets and lost none. The primary contrast missed its prespecified minimum of two additional grounded targets. These are development results on two retired panels. No new questions, weights or competition submissions were used.

[Protocol](protocol.md) · [Scores](summary.json) · [Reader groups and sentence reviews](readings.json) · [Execution costs and repeated decisions](execution.json)

## What was compared

A retains one draft. C omits the draft. Within each pair, the upstream path, ordered candidate pool, original scope review, ID selection, comparison and any reconsideration were fixed. A1 and C1 can append one earlier checked observation after that complete path. Neither variant can change earlier wording, order, citations or decisions. This is a test of a single terminal addition. Stratification by admission status does not isolate separate interventions at the two earlier stages.

Reconstructing the earlier state from the last report or study merge, with original calls replaced by their recorded responses, reproduced 408 downstream events excluding time and the exact answers on 36 paths. Using the final answer as the earlier draft would have changed the earlier-answer flag for at least one candidate in 31 of 36 paths. Among originally eligible candidates the flag would change in 29 paths. Candidate order or IDs would change in 27 paths. The unordered sets of candidate text and ordered citations stay identical in all 36 paths. All 198 raw review facets were retained, including 19 with no IDs. Earlier prompts had no stored request hashes. The request hashes are reconstructions from frozen code. The two reads are separate same-family AI judgments. Each used independently masked order and IDs and received no run metadata. Shared answers were collapsed only within a question. Grounded credit requires each reader to identify a sufficient sentence group for a target and at least one such group per reader to pass the fresh excerpt screen in full.

| Arm | EF1 grounded | EF2 grounded | Grounded | Both readers | Full sentences | At least one reader flagged attribution | Both flagged |
| --- | --- | --- | --- | --- | --- | --- | --- |
| A0 | 16/48 | 11/24 | 27/72 | 28/72 | 77/81 | 1 | 1 |
| A1 | 16/48 | 11/24 | 27/72 | 28/72 | 78/82 | 1 | 1 |
| C0 | 16/48 | 7/24 | 23/72 | 25/72 | 82/88 | 3 | 2 |
| C1 | 16/48 | 7/24 | 23/72 | 25/72 | 83/90 | 4 | 2 |

Both comparisons had 18 ties and zero gains or losses at target level. The new excerpt screen covered 116 distinct inputs. All arms had 2/3 fully supported cross-report sentences, one overreach flag and zero blank answers. Each reader repeated one remasked question per cohort with no credit changes across 12 unique-answer target judgments. This small retest cannot establish judge calibration. Comparing A0 and C0, the entire four-target net difference disappears when EF2 Q5 is removed. Across all questions A0 had three wins, three losses and twelve ties. Do not infer general draft superiority or subtract historical credits from these fresh scores.

## Why the additions did not help

* EF1 A Q9. The stated gap was female lifespan in 2012. C5 concerned male IGF1. A scope check linked request 3, then novelty credited additional binding-protein and phosphorylation details. The answer had already mentioned lower IGF1 in transgenic males. One reader still needed unambiguous study attribution. The new sentence had full excerpt support but never addressed female lifespan.
* EF1 C Q8. The stated gap was the original modified Rankin threshold of 0–4. C4 reported 0–3 and passed under request 1. Both readers still needed the distinguishing 6–24 hour window and the 90-day endpoint. The screen confirmed the numbers in the new sentence. Those numbers do not answer the stated gap.
* EF1 C Q12. “The investigators” followed a sentence from Chen et al. (2022, PMID 35535997) and introduced a result from Wang et al. (2021, PMID 34582787). One reader marked a wrong antecedent. A separate partial-support decision questioned the inference from retrograde labeling as a tracing method to a claimed mechanism of viral labeling. The lack of reader unanimity is preserved.
* EF2 A Q2 shows the reverse problem. C7 was rejected because a FIDELIO-DKD result did not also provide FIGARO-DKD. Its exact text, ordered source IDs and excerpt strings occur as C0 sentence 1. Both fresh readers independently gave that sentence credit for target 1 and the excerpt screen was full. The sentence says sustained eGFR decrease, with the 40% threshold only in the cited text. This is an adjudication boundary, and the counterfactual effect of appending it to A is unknown.

The chooser's stated gap is not an input to the downstream scope, novelty or limits checks. Each can accept a different aspect of the question. In other cases the limits check rejects a valid partial contribution because it does not supply the entire answer. A future design should ask if the candidate satisfies the exact proposed request and whether the answer already supplies that same information. Evaluate the rest of the answer separately.

## Cost and stability

Of 412 candidate occurrences, 342 matched an earlier accepted claim with the same ordered citations. Structural checks left 186 options. Of 108 outside the original eligible list, nine were nominated and none was added. Of 78 unselected eligible options, 20 were nominated and three were added. These totals include repeated observations in different paths. The rule intentionally excludes context-dependent statements such as a bare treatment duration. It cannot recover a block of mutually dependent claims.

Three paths had no option, two stopped, two had truncated choices, and eight failed the verbatim question test. Of those eight, one differed only in typography, three resembled answers, one echoed the instruction and three used other wording. No downstream benefit can be credited to rejected options. Another three failed support, five failed novelty and ten failed restrictions. All three accepted statements failed to add grounded credit.

| Path | Incremental calls | Incremental tokens | Relative cost | Mean extra seconds | Same answer on repeat | Same among paths changed in either pass |
| --- | --- | --- | --- | --- | --- | --- |
| A | 54 | 57,498 | 2.68% | 1.86 | 17/18 | 0/1 |
| C | 52 | 56,918 | 2.97% | 1.74 | 17/18 | 1/2 |

Only path execution order was reversed. The model received unchanged candidate order, with no application-level cache. Wall times measure the intervention under concurrent load and can include server prefix reuse. Across both arms 31/36 nominated the same ID or both nominated none. Only 1/3 changed paths repeated the same answer. All three additions had identical reconstructed check requests on repeat. Two were then rejected by the final restrictions gate. This is a reason to examine the scope of that decision before spending more on candidate search.

## Separate correction after unmasking

In a [recorded replay](attachment.json), we applied one additional veto to the proposed last sentence. When the sentence starts with an unqualified subject such as “The investigators”, the immediately preceding sentence must cite the same single report. A missing predecessor or ambiguous source blocks the addition. A shared report still cannot prove that the same investigators or experiment are meant.

The rule suppressed only EF1 C Q12 candidate C6 in both passes. It retained the Q9 and Q8 additions on the first pass. No other answer changed in the 72 records and no replacement was attempted. This replay made no model calls and received no new rating. All performance numbers above describe the original policy. The veto is isolated from the competition configuration.

## Reproduction

The original worktree archives, masked packets and votes are local research data. Keep them separate from subsequent question panels. Verify frozen files and recompute the offline results using the isolated environment.

```sh
sha256sum --quiet -c docs/results/hybrid/{freeze,outputs,score}.sha256
python -m scripts.hybrid_checkpoint --archive "$OLD" --check
python -m scripts.hybrid_blind prepare --check
python -m scripts.hybrid_blind support --check
python -m scripts.hybrid_blind score --first data/hybrid/votes/first.json --second data/hybrid/votes/second.json --check
python -m scripts.hybrid_audit
python -m scripts.hybrid_attachment
python -m scripts.hybrid_report
sha256sum --quiet -c docs/results/hybrid/posthoc.sha256
```
