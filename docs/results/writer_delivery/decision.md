# W-01 decision: hold the full Writer out of the default route

## Context

This closes the two bounded repairs in [the original contract](README.md). The original remains unchanged. Keep `complete_comparisons` as a default-off development candidate, not a promoted or externally submitted answer. Stop tuning on these six questions. The [paired review and examples](https://artifacts.internalmeta.com/a/2289834511918689) include all delivered answers, per-sentence references, article unions, structured prompts, retained indices, both sets of reader judgments and target-level changes. These are retired cases, not official scoring or an independent validation set.

## Q&A & references

**Did the component improve?** In the final reading of the same original, B0 and B2 deliveries, both readers found 14, 14 and 20 of 24 requested findings in the prose. Grounded counts were 8, 9 and 15. B2 gained eight and lost one over the original, and gained six and lost none over B0. Joint whole-answer preferences were 4 wins / 1 loss / 1 split versus original and 3 wins / 2 losses / 1 tie versus B0. All six B2 exports changed versus the full original, five versus B0, with no fallback. Compared with the original, B2 changed five sentence-to-paper mappings but none of the six per-paper excerpt unions. It did not retrieve new evidence.

**What was fixed?** The registered W16 07 comparison losses were restored. S1's assignment, endpoint window and 78.4% estimate use 32726528#a3/#a5/#a7; S2's corresponding 62.1% comparison uses 35235726#a3/#a5/#a8. Both explicitly state placebo and 150 days and correctly distinguish the intervals. Both readers grounded both targets. The separate 2023 comparison still lacks the trial-name line locally. The explicit analysis set in RESPECT and activation versus deactivation in EchoCRT also received credit. B2 retained the unchanged B0 delivery in W16 09, so that question's improvement over original is not a repair gain.

**Why not adopt?** One original target was lost (W12 05, T2). The PALLAS ratio and limits are present but joined to an ATHENA attribution unsupported by an explicit study identifier in the bound excerpts. One reader downgraded the whole sentence. A second recap, S3, names three trials but cites only two. The B0 local verifier rejected the unsupported ATHENA side; on B2, with identical bindings but expanded prose, both checks allowed it. B2 introduced one overreach versus zero in B0 and two missing sides versus one in each control. Both readers flagged a missing answer-level relationship in four of six B2 answers. Sentence-level dual-full support was 19/26, 14/18 and 15/20. Unrelated links flagged by either reader were 14/111, 21/84 and 24/95. No arm was empty. Do not attribute disagreement over one acronym to model incapacity.

**How stable are the readings?** First panel: original/B0/B1 grounded 10/14/13, B1 versus B0 +0/−1. The second reading on unchanged original and B0 exports moved to 8 and 9. B0 lost two credits in W16 07 and three in W12 05 across reader cohorts. Readers and the third alternative changed together. Do not subtract B2 from a previous panel or treat observed preference as style at matched content.

**What did the comparison cost?** One real original CLI run, 647 physical calls, 699,744 tokens. The first two Writer arms together added 36 physical calls and 80,114 tokens. The last repair reused six frozen B0 drafts and added 18 physical calls and 44,029 tokens. B2 as a standalone extension would cost 24 calls and 58,157 tokens above the original (+8.31%). The experiment therefore used 701 calls and 823,887 tokens in total, excluding offline evaluation. Reuse and paired control costs are not charged twice. The GPT bootstrap conflict occurred before any admission attempt and is included in paired wall time, not counted as a new model request.

**What would justify reopening?** Preserve the two authenticated comparisons but test report identity and all sides of a contrast against each sentence's actual references. An original trial cannot be replaced by a follow-up or a different effect measure. These are first-order requirements for a future independently frozen panel with stable adjudication. Do not resample the same panel, select a different answer by question, or use these votes as labels for training. New cases, external adjudication, and default changes require separate authorization.

### Provenance

- First inputs `6fb7038b`, first delivery `f936eb4a`, independent first recount `70850ff6`.
- Repair precommit `138c487`; implementation `19cd269`; [frozen repair](repair2.md); [transport](comparison.md); plan `3e05ed08`, results `d6ae0891`.
- Independent two-reader delivery review `a928e61`: first `2b374ed4`, citations `478bce36`, second `5bfde328`, keys `8b6680fa`, metrics `120fd0b9`, decision `af8eb456`. Independent final recount `85d5f68a`. The administrator packet must never be supplied to an independent reader.
