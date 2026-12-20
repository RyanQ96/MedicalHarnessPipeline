# P1 | Does keeping one request fixed recover an answer?

**Decision.** Retain the control. All three policies earned 18 of 48 grounded targets. No target gained or lost credit under either comparison. P1 reproduced STOP verbatim on every question in both passes. The only changed answer came from P0. It added one fully supported finding that did not answer the stated gap.

[Protocol](protocol.md) · [Preflight correction](preflight.md) · [Cost and exposure](execution.json) · [Scores](summary.json) · [Sentence judgments and target groups](readings.json)

## Design

The entire W16 A panel consists of 12 retired development questions and 48 provisional targets. We found no shared normalized question or checkpoint article identifier between W16 A and the prior P0 panel. W16 A used three early compositions. All three paths use its archived upstream results. This study estimates neither the value of a draft nor the official competition metric.

We checked all 12 trace hashes, matched the exact exports and preserved historical costs. Ten downstream replays matched directly. On Q9 and Q11 a modern date veto precedes an older negative contrast check. Representing the old refusal by that veto reproduced every later decision and the final answer. This is a documented compatibility adjustment. The underlying archives remain unchanged.

| Path | Both readers | Grounded | Full citations | Full across reports | Added calls | Added tokens | Overhead |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Archived STOP | 23/48 | 18/48 | 63/73 | 5/6 | 0 | 0 | 0 |
| Original P0 | 23/48 | 18/48 | 64/74 | 5/6 | 35 | 37,638 | 2.26% |
| Locked request P1 | 23/48 | 18/48 | 63/73 | 5/6 | 25 | 31,595 | 1.90% |

There were 12 ties on every grounded comparison. Each arm had 10 sentences without full support, one overreach flag, four sentence assignments flagged by at least one reader, two flagged by both, and no blank answers. Two masked same-family AI readers disagreed on three targets in every arm. Neither changed credit on the four targets of the single remasked question. These retests cannot establish calibration. The 74 distinct excerpt checks used 38,873 tokens. Original credits were never subtracted from fresh votes.

## What changed

There were 170 candidate occurrences, 130 exact earlier checks and 63 possible additions in ten questions. Two menus were empty and three first-pass choices stopped. Seven proposals passed the common source and date checks. P1 ended six at scope, including one truncated response, and one at novelty. No proposal reached the P1 restrictions call on either pass. This gives no evidence for a better restrictions check. The observed 6,043-token saving over P0 comes with earlier rejection.

* Q11 is the only different action, reproduced on both passes. The selector identified an induction-time question in the 2008 study. P0 changed focus to the 2017 experiment on Sox2 and accepted a statement about overexpression. Its citations fully supported that observation. Both readers had already credited the two Sox2 targets. P1 rejected the proposal at scope. Both answers still lacked the induction time. The original answer's third sentence, C7, already cited PMID 18234889 line a5, “Within 4 h after retinal injury, ascl1a is induced in Müller glia.” None of the eight candidates stated that time. The permitted additions all came from other reports.
* Q3 exposed a compound request. The reviewer recognized the DELIVER inclusion criterion but also demanded DAPA-HF. The proposed sentence included subgroup estimates. One cannot assume that accepting it would improve the answer.
* Q4 proposed a seven-trial meta-analysis for a comparison of two named trials. Q5 proposed missing percentages for 2023 when only the 2014 percentages were requested. Q6 described one paper as an aggregate of two trials, although every citation was from PMID 21288078. Report-specific attribution in the prose remained ambiguous.
* Q7 exhausted the scope response limit. This is a technical abstention. Q9 returned a valid numbered link despite a written explanation saying the requested amount was absent. Novelty rejected it. An identifier alone cannot certify semantic agreement.

## Repeatability and actual work

The two passes shared seven and five supported nominations respectively between policies. On repeat, two common nomination calls hit their output limit. Each policy repeated ten of twelve candidate IDs including stops. All final answers repeated exactly. The one modified P0 answer repeated. P1 has no modified subset to evaluate.

First-pass execution consumed 43 actual calls and 46,521 tokens including 17 shared calls and 22,712 shared tokens. The reverse-order pass used 34 calls and 39,091 tokens. First-pass logical model time was 16.06 seconds for P0 and 12.75 for P1 across 12 questions, with 21.30 seconds measured across unique model calls. These figures exclude upstream replay, evaluation and setup. They cannot establish an uncached latency improvement. The successful synthetic preflight used two calls and 603 tokens. Two earlier synthetic checks completed before a preflight logging error. Their token counts are unknown. No panel generation had started then.

The evidence supports investigating whether one can express a missing condition from a result's own cited lines, with the study association intact. It does not establish any gain from that alternative. No tuning, promotion or new competition questions followed from this panel.

## Offline checks

Run from the isolated worktree with the archived W16 directory available. Commands below make no model requests.

```sh
sha256sum --quiet -c docs/results/p1/{freeze,outputs,score}.sha256
python -m scripts.p1_checkpoint --archive /home/qiurui96/MedicalHarness/data/w16 --check
python -m scripts.p1_blind prepare --check
python -m scripts.p1_blind support --check
python -m scripts.p1_blind score --first data/p1/first.json --second data/p1/second.json --check
python -m scripts.p1_audit
python -m scripts.p1_report --check
```
