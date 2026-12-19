# W15 reviewer packet · coordinator notes

From the repository root, run the following commands.

```sh
.venv/bin/python -m scripts.w15_pilot
.venv/bin/python -m scripts.w15_pilot --check
.venv/bin/python -m unittest tests.test_w15_pilot tests.test_w15_feedback
```

Send only the generated **`data/w15/review.html`** to a reviewer. Keep `data/w15/review-key.json` and all returns private. The participant opens the HTML locally with JavaScript enabled. They can export at any point after marking an item, then import that JSONL file in the same packet to resume with the same random code. Closing the tab clears the in-memory draft. Follow the [private intake instructions](../w15_feedback.md) when a reviewer returns a file.

The generator reads the checked-in W14 report, sentence screen, removed candidates and coverage votes. Publication years are frozen from W14 trace metadata. If the original traces are available, add `--run data/w15/previous/run` to the check command to verify them. An optional browser test, `node docs/w15_review/check.js`, uses an existing installation of `puppeteer-core` and `@sparticuz/chromium` to exercise partial and complete exports, import rejection and four viewport widths.

## What this sample can reveal

- R01–R03 test citation support using only the cited lines. The W14 screen rated a Prkcz mouse finding full, a comparison of two breast cancer trials partial, and a synthesis of two autophagy studies none. The builder checks each rating against the original screen. These labels are hidden from reviewers. The same mouse claim reappears in W15 with the title added to the citation. Both masked readers questioned whether a qualifier could be inferred from the cited material. The pilot uses the literal W14 sentence and its W14 citation.
- R04–R06 revisit three removals. Two come from the same 2025 CLEAR report. The initial scope check inferred a 2023 publication requirement for the primary endpoint. The question specifies no year. The remaining case tests a change of endpoint. Compare the old filter and W15 linked decision separately. The endpoint control has an incomplete linked response and no linked label. Confirmation is evaluated only for candidates that reached it.
- R07–R08 test a split coverage judgment and a treatment-success definition supplied by a citation. Reviewers can flag a questionable target independently of their label.
- R09–R11 distinguish mixed conclusions, concordant findings and competing interpretations. The original binary contrast annotation cannot provide a four-way comparison.
- R12 compares two complete answers on vitamin C after wrist fracture. Both have the same question and access to their own linked excerpts. The side assignment is fixed for this pilot.

These are selected development cases. The key records prior judgments, which may be wrong. Support comes first, but the same file also contains later questions. Use separate releases and a fresh sample for a formally blinded study.
