# W15 private feedback intake

Give each reviewer only the generated `review.html`. Keep the coordinator key, exported JSONL, notes and report in a private directory outside version control. The example uses ignored `data/w15/`. Use one latest nonempty export per independent reviewer from the same packet. Replace an earlier export before rerunning. The random reviewer ID catches repeated exports with the same ID. It cannot establish who reviewed a packet or detect someone starting over with a new ID. Check independence separately.

From the repository root, verify that the local form and key match the builder, then read the returns offline.

```sh
.venv/bin/python -m scripts.w15_pilot --check
.venv/bin/python -m scripts.w15_feedback \
  --key data/w15/review-key.json --out data/w15/feedback.json \
  data/w15/returns/*.jsonl
```

Choose a fresh report filename for each run. The intake checks the version, packet hash, case hash, task, choices and reviewer ID before writing. A bad row or duplicate stops the whole import. Partial exports are valid. The report omits names, reviewer IDs, filenames, prompts and free text.

## Reading the report

- Each task counts one slot per reviewer and case. An absent row is `pending`. A flagged response counts as `flagged` regardless of the choice. Unflagged `unsure` and `skip` are separate. Only remaining labels enter `evaluable` and agreement counts. A flag excludes that rating. Other reviewers' unflagged ratings on the case remain visible.
- For each comparator, `cases` counts cases with that comparator. `agree` counts exact matches among `n` evaluable ratings on those cases. The two coverage readers and their consensus are separate comparisons. W14's broader contrast tag cannot resolve the four conflict categories. Preference and conflict therefore have no comparator. Task preference totals decode A and B using the private assignment for each case.
- `reviewer_pairs` counts all unordered pairs of evaluable reviewers on each case. Three ratings contribute three pairs. `agree` counts identical labels. When `n` is zero there is no comparison.
- The `adjudication` list gives case IDs and reasons for flags, reviewer disagreements or comparator mismatches. Its labels use the choices as displayed. Look up the original notes and flagged choices privately by case ID, examine the cited evidence, and record the resolution separately. The script leaves every return unchanged.

This targeted pilot on retired W14 examples can surface rubric issues and cases to investigate. Its counts do not establish general accuracy, judge calibration or a system ranking.

## Suggested first round

Use twelve primary judgments and four independent repeats. If two reviewers cover the relevant topics, the first can take 01, 02, 04, 05, 06, 07, 09 and 11. The second can take 01, 03, 06, 07, 08, 10, 11 and 12. Match subject expertise first. A reviewer can select items directly by number and leave other cases unmarked. Ask for the smallest correction only where it matters. Do not ask anyone to compose a complete reference answer. Use one private follow-up only when a disagreement would change a decision. An unanswered item stays open.

A short invitation suitable for copying into the agreed private channel follows.

> Please open the attached HTML locally. Review your assigned items independently, starting with the citation checks. Use only the supplied material. If a qualifier changes the meaning, please point to the exact wording or suggest the shortest correction. Mark uncertainty when the evidence is insufficient and skip questions outside your expertise. Please avoid names and patient details. Export JSONL before closing and return only your most recent file privately.

## Convert comments into testable decisions

Keep a private adjudication record for each resolved disagreement. Include the packet and case hashes, the relevant quote, the corrected label, the smallest necessary qualifier, an example where the principle would fail, and the module that should change. Preserve the original target and raw reviews. Mark a suspect target for separate adjudication before using it for calibration. Do not silently remove it from longitudinal scores.

1. For support or scope, turn an expert correction into a paired regression. Hold the source constant and change exactly one clinical condition, trial identity, endpoint or follow-up. Test both false acceptance and loss of valid partial answers.
2. For coverage, record which relations must appear in the answer and which may be implicit. Ask whether a different paper really supports the same fact. Treat flawed targets separately from missed targets. Compare the revised judge with the frozen version on independent papers.
3. For disagreement, record the common outcome and any material differences in study design. Ask which contrasts can coexist and which require explanation. A different significance threshold alone cannot establish a difference between studies.
4. For preference, code the smallest reason the winner changed. Use tie and both-poor separately. Counterbalance display order on subsequent pairs. One fixed-order comparison cannot select a policy or justify a learned reward.

Before using any labels as a reward, freeze the proposed rule and split by study identity and question family. Use fresh independent ratings to measure unsafe acceptances, mistaken exclusions, target-level agreement and pairwise ranking separately. Report numerators, denominators, abstentions and disagreement cases. Retire each calibration example from generalization claims.
