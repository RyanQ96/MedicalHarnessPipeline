# W16 and W17 follow-up review · coordinator guide

Give reviewers only the [downloaded form](w17_review/review.html) and their assigned **on-screen item numbers**. This guide and the dashboard contain study hypotheses. Keep them separate from the form during review. The form works offline. See the [review hub](calibration/README.md) for instructions to send with it.

The eight examples come from retired development questions. They test decisions that could change future verification and evaluation rules. They cannot estimate the prevalence of errors. Expert decisions remain pending until returns are received and checked.

## Assign by expertise

Ask for one independent judgment per item first. Give items 1, 6 and 7 to a reviewer familiar with experimental cell biology or metabolism. Items 2, 3 and 4 concern clinical trial interpretation. Items 5 and 8 concern oncology. A second independent read of 2 and 5 can help resolve how much context a citation can supply. Leave unassigned cases blank. Ask for a short correction only when it matters.

| Item | Return ID | Source | Decision to investigate |
| --- | --- | --- | --- |
| 1 | R21 | W17 Q11, R sentence 2 | Does the quoted evidence establish how the transmitted clone was selected? The generation check passed it. The independent screen marked it partial. |
| 2 | R22 | W17 Q8, R sentence 4 | Can this sentence's excerpts establish both enrollment windows and the comparison? A similar sentence with identical references received a different support rating. Only one wording is shown. |
| 3 | R23 | W17 Q5, R candidate C1 | Does the office measurement address a requested part? The first recheck allowed it and the final scope check excluded it. The sentence and citations also occur together in A. |
| 4 | R24 | W16 Q6, C target 4 | Can the neighboring statement establish the study identity of a per-protocol result? |
| 5 | R25 | W17 Q3, R target 2 | Is an explicit cutoff required in the response when the cited methods define the subgroup? |
| 6 | R26 | W17 Q9, A target 3 | Is the lower IGF1 finding adequately attributed? The original two readers disagreed. |
| 7 | R27 | W16 Q12, selected sources from A | Are the energy expenditure results compatible given treatment conditions? Keep the judgment focused on the outcome named on the form. |
| 8 | R28 | W17 Q4, two complete answers | Weigh endpoint choice, trial identification, timing and omissions. Answer order is fixed for this pilot. |

The citation tasks show only the flagged sentence and its own excerpts, without extra publication metadata. The scope task includes the publication year. The coverage and preference tasks retain each answer's complete sentence order and each sentence's own linked excerpts. A flag on a coverage item sends the target to separate review. All displayed identifiers and excerpts come from the archived sources.

## Rebuild and check

Run from the repository root. The first command builds the tracked HTML and the private key in ignored storage. The second checks the tracked page and any existing key against the notebooks. The optional third command also checks replay data built with `python -m scripts.pipeline_report --mode data`.

```sh
.venv/bin/python -m scripts.w17_review
.venv/bin/python -m scripts.w17_review --check
.venv/bin/python -m scripts.w17_review --check --packs data/pipeline
.venv/bin/python -m unittest tests.test_w17_review
```

Keep the matching key with each issued packet. This follow-up uses the original `w15-pilot-v1` JSONL format with a unique packet hash and new IDs. W15 reviewers should continue using their original file. Preserve all earlier packets and returns.

## Process private returns

Store one latest nonempty JSONL export per independent reviewer in `data/w17/returns/`. Keep the key, returns, reviewer mapping, comments and summaries private and outside Git. Use a fresh report path for each import.

```sh
.venv/bin/python -m scripts.w15_feedback \
  --key data/w17/review-key.json --out data/w17/feedback.json \
  data/w17/returns/*.jsonl
```

The intake validates packet and item fingerprints, choices, reviewer codes and duplicates. Anonymous codes cannot prove reviewer independence. It separates flags, pending items, skips and uncertain responses. The report omits comments. Check original comments privately for each disputed case. [Details of the shared intake format](w15_feedback.md).

For items 1 and 2, `generation_check` maps a positive support decision to full. This binary check cannot distinguish the other severity levels. Item 3 keeps initial scope and final limits separate. Items 4–6 compare both readers and their intersection. Items 7 and 8 have no external reference label. Any unconfirmed or inconsistent ruling remains open.

Before changing a rule, record the expert's decisive quote and a counterexample. Test the proposed fix on independent studies, retaining the original answers, targets and reviews for audit.
