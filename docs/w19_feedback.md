# W19 citation review · coordinator guide

This optional item asks a clinical reviewer to judge one sentence against two quoted excerpts. Give the reviewer only the downloaded [blind form](w19_review/review.html). Keep this guide, the verdicts and the question library private until the reviewer has returned their independent judgment. Anyone reviewing [W17](w17_feedback.md) or [W18](w18_feedback.md) can finish their existing assignment in the original file.

## Decision under review

R30 comes from the second sentence of W19B question 3, arm I. The excerpts from [PMID 30157389](https://pubmed.ncbi.nlm.nih.gov/30157389/) describe the study population and report annualized bleeding rates for groups A, B and C. The sentence gives rates for A and C. Both AI readers credited the target. The sentence screen marked it partially supported, citing the omission of group B and the lack of treatment context.

Use the returned rationale to distinguish a claim that exceeds the cited evidence from an answer that could have supplied more context. The separate question of whether the answer fully explains the treatments stays outside this citation check. Keep the original model verdict for comparison. One selected disagreement cannot estimate calibration accuracy.

## Private intake

Build the key locally and retain it with the exact version of the issued form. After review, store one latest JSONL export per reviewer in a separate private returns directory. Run the last command only after receiving a return.

```sh
.venv/bin/python -m scripts.w19_review
.venv/bin/python -m scripts.w19_review --check
.venv/bin/python -m scripts.w15_feedback --key data/w19/review-key.json --out data/w19/feedback.json data/w19/returns/*.jsonl
```

Keep the key, returns, reviewer mappings and feedback summaries out of version control.
