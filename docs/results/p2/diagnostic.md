# P2 | Does access to cited source sentences recover requested facts?

**Keep the control.** No target was gained or lost. SOURCE added one unsupported or partially supported sentence by the frozen screen, reproduced 14/18 answers and missed the thresholds for both quality and stability. No new competition questions were used. This result includes many incomplete choice calls. It does not rule out recovery by a more reliable method.

[Protocol](protocol.md) · [Scores](summary.json) · [Execution and dependence](execution.json) · [Votes and support](readings.json)

## All 18 archived W14 B2 questions

| Path | Both readers | Grounded | Full sentences | Extra logical calls | Extra tokens | Extra model seconds |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| STOP | 45/72 | 36/72 | 97/104 | 0 | 0 | 0 |
| CAND | 45/72 | 36/72 | 99/107 | 25 | 49,749 (+2.11%) | 14.42 |
| SOURCE | 45/72 | 36/72 | 100/108 | 35 | 65,447 (+2.77%) | 19.90 |

All comparisons tied on all 18 questions. Each path had 8/12 fully supported multi-report sentences, three overreach flags, one attribution warning from one reader only, two split targets and no blank answers. Neither reader changed credit on the four targets in one remasked retest. No insertion was needed for any new target. No insertion appeared in a fully supported sufficient group from either reader. Q12's insertion appeared in one reader's group that did not pass support. The annotation is provisional.

## Where adding a line was possible

From the 104 control sentences, 60 positions in 16 questions mapped uniquely to checked candidate IDs. The protocol wording “unique earlier accepted study or report check” needs clarification. We required a unique candidate ID with exact text and ordered citations and at least one matching acceptance. There were 57 positions with one matching acceptance, two with two and one with three. The count of positions does not measure independent corroboration. Structural checks left 51 possible insertion positions in 15 questions. Ten questions had at least one position permitting both candidate and source lines.

After the common nomination, six sites allowed both types. At these sites SOURCE inserted one original candidate, stopped once and truncated four choices. CAND inserted three candidates. Nine sites permitted only new lines. CAND had no action there. SOURCE inserted three verbatim lines at these sites. Three complete questions had no menu. Thus the comparison measures permission to emit additional IDs at a shared site. It cannot tell us how well a candidate-only selector could choose its own site.

## What each insertion contributed

| Question | Finding from the first pass | Limitation |
| --- | --- | --- |
| Q2 · SOURCE | The added line reports KEYNOTE-407 follow-up and survival detail. | The anchor already reports the hazard ratio. Both readers wanted metastatic status. Offered line L4 gave that condition. A different selection has no measured score. |
| Q3 · CAND | The new sentence repeats 6/441 and 12/223 and adds a trial title and statistics. | The anchor already states the counts. Both readers still needed antiplatelet therapy in the closure arm. SOURCE ran out of output tokens. |
| Q6 · CAND | The addition repeats the primary estimate of 0.77. | The proposal concerned treatment timing and a subgroup estimate of 0.96. The question requested the primary estimate. The existing comparison failed full support. SOURCE truncated. |
| Q9 · SOURCE | The original sentence reported RR 2.7 with its confidence interval. The insertion from PMID 22981952 line a2 defines at least 50% crying reduction. | Both readers still required exclusive or predominant breastfeeding in line a1. The raw menu contained both conditions in separate lines and no candidate alternative. A single permitted insertion could not express both. |
| Q12 · Both | The same candidate repeats the six-week CRPS comparison and the one-year result already in adjacent sentences. | The screen assigned partial support. PMID 25187584 line a7 says “no difference in the CRPS rate at any other time point” and line a9 addresses one year. The screen rationale questions this same wording. Keep the vote and flag for calibration. Neither reader pair newly credited a target. |
| Q14 · SOURCE | An editorial summary repeats inhibition of skeletal muscle regeneration. | It did not supply the missing satellite cell expansion detail. The existing comparison did not pass full support. |

Manual review did not identify a changed referent in the following sentences of these six examples. This is a limited review. The Q12 attribution warning already existed before insertion.

## Technical stability

First-pass physical effort was 44 model calls and 82,018 tokens with 16 shared requests. The repeat used 46 calls and 84,665 tokens. Scoring used 54,241 tokens for 110 distinct excerpt checks. Historical logical baseline cost was 2,362,061 tokens including cached work. Model time excludes scheduling, archive replay and evaluation. Server prefix reuse may affect time.

Ten physical choices and one check hit the first-pass cap. Eight of the 15 SOURCE choices and two of the six CAND choices were incomplete. Truncated calls count as unchanged answers, never as scientific rejections. The reverse-order repeat had four truncated choices and one truncated check. Of 10 SOURCE choice requests with identical hashes in both passes, Q6 truncated at 420 tokens then completed in 152. Q16 had the same insertion under review but the check changed its decision. Q3 changed the site itself. Returning just an ID could reduce output length, but no new decoding was tested. The incomplete returns contain no recoverable vote.

CAND repeated 17/18 answers overall, 2/3 among any edits. SOURCE repeated 14/18 overall and 4/8 among any edits. All four original SOURCE insertions repeated. Four additional edits appeared only in the repeat. Their quality was not scored. Neither the better-looking pass nor a hand-selected subset replaced the first pass.

## Audit

```sh
sha256sum --quiet -c docs/results/p2/{freeze,outputs,score,report}.sha256
python -m scripts.p2_checkpoint --archive /home/qiurui96/MedicalHarness/data/w14 --check
python -m scripts.p2_blind prepare --check
python -m scripts.p2_blind support --check
python -m scripts.p2_blind score --check --first data/p2/first.json --second data/p2/second.json
python -m scripts.p2_audit
python -m scripts.p2_report --check
```
