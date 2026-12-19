# Medical expert review

**Current round · W19** &nbsp; [Optional one-item blind form](../w19_review/review.html) · [Coordinator guide](../w19_feedback.md)

W19 asks for one independent judgment about the support for a single statement. No new full assignment is needed. Anyone working on W17 or W18 can continue with the original file. Keep all exports separate.

This private page helps the coordinator choose a packet and process returns. On GitHub, open the form and choose **Download raw file**. Send only the downloaded HTML and the assigned item numbers. Hold the dashboard, keys, comparison pages and experiment notes until the independent review is complete. The downloaded form works offline without a GitHub account.

| Assignment | Items in packet | What to use |
| --- | ---: | --- |
| W19 · optional citation review | 1 | [Current form](../w19_review/review.html) and [W19 intake](../w19_feedback.md) |
| W18 · optional follow-up | 1 | [Original form](../w18_review/review.html) and [W18 intake](../w18_feedback.md) |
| W17 · ongoing review of W16 and W17 | 8 | [Original form](../w17_review/review.html) and [W17 intake](../w17_feedback.md) |
| W15 · reviews already under way | 12 | Continue in the original private HTML. [Rebuild the same packet](../w15_review/README.md) · [W15 intake](../w15_feedback.md) |
| W11 · archived pilot | 30 | [Original form](review.html) · [Coordinator comparison](compare.html) |

An expert who already started W15 can finish that assignment with the original file. The form checks a packet fingerprint on import. Keep the original HTML with its exports. Never import a return into a different round.

## Instructions to send with the current form

> Open the attached HTML in a browser with JavaScript enabled. Review only your assigned items, using the numbers shown on screen. Use the supplied evidence and judge each item independently. Start with any assigned citation checks.
>
> Choose **Unsure** when the material cannot resolve the question. Choose **Skip** to pass. Leave unassigned items unmarked. For a correction, quote the relevant phrase or suggest a short edit. Use the flag after choosing a label if the review material itself is flawed. Omit names, patient details and other identifiers.
>
> Choose **Export JSONL** before closing the tab and confirm the download. To resume, open the same HTML and choose **Import JSONL**. Return only your latest JSONL file privately to the coordinator. The form sends nothing automatically.

## Reading after independent review

Use the [question and reference library](../questions/README.md) or download the raw [expert reading copy](../questions/reading.html) to discuss the source material once independent judgments are complete. It contains the six organizers’ examples and 152 project questions. A separate verification filter includes six W19 and six W19B questions. Answer variants and provisional reference targets are visible. Keep the reading copy separate from the blind form.

## Coordinator workflow

For W18, assign the single citation check to one clinical reviewer. Use the [W18 intake instructions](../w18_feedback.md) and the W18 key for this supplement.

For W17, assign by the numbers visible on screen. Items 1–2 check citation support, 3 checks scope, 4–6 check target coverage, 7 compares studies and 8 asks for an answer preference. An expert can review just one of these groups.

1. Assign one primary review per item, matching subject expertise. Request an independent second opinion where a decision could change the rubric. A short correction is enough. Partial exports are supported.
2. Keep one latest nonempty file per reviewer and packet. Use separate restricted directories such as `data/w17/returns/` and `data/w15/returns/` under the ignored `data/` tree. Keep keys, notes and reviewer identities private. Exclude returns from Git, issues and distributed reports.
3. Validate returns with the matching guide above. W17 shares the W15 importer. Pass `--key data/w17/review-key.json` for W17 because the default key belongs to W15. Packet hashes detect a version mismatch. Random reviewer codes cannot establish independence. Keep a separate confidential assignment record.
4. Read flags and disagreements before changing rules. The current and earlier W15–W19 packets exclude flagged ratings from agreement totals and keep pending, uncertain and skipped items separate. These targeted development cases support rubric refinement. Estimating general performance requires a fresh independent sample.

## Archived W11 pilot

Open the [W11 comparison page](compare.html) locally and import one matching JSONL at a time. Preserve all 30 exported rows, including pending items. The first 16 items check a candidate or a sentence against its source. The remaining 14 add the research question. Six scope items have no system comparator. The full packet contains both sections, so release them separately for a study that requires enforced blinding between sections.

From the repository root, verify the frozen forms with `python3 docs/calibration/build.py --check`. Rebuild with `python3 docs/calibration/build.py`. The tracked `pilot.json` contains the original private key. Keep reviewer returns separate. With the W11 archives, project environment and zstd available, `.venv/bin/python -B docs/calibration/extract.py data/w11 --check` verifies the source against the archived traces without running inference.
