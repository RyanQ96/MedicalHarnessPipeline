# W18 citation review · coordinator guide

This optional one-item supplement is for a reviewer familiar with clinical trials. Send only the downloaded [blind form](w18_review/review.html). Keep the coordinator notes, answer library and scores out of the review. The [W17 assignment](w17_feedback.md) and its key stay unchanged.

## Decision under review

R29 is sentence 6 from the three-draft early graph replay on W17 question 2. The readers credited a maintenance condition using this sentence together with a results sentence. The independent screen marked the whole comparison partially supported. Inspect which treatment forms the numerator of each hazard ratio. Decide whether the cited methods and results support every clause, including the stopping condition. The source papers are [IFM 2009](https://pubmed.ncbi.nlm.nih.gov/28379796/) and [DETERMINATION](https://pubmed.ncbi.nlm.nih.gov/35660812/).

Use the returned label to identify a failure mode. A single deliberately selected claim cannot establish calibration accuracy. Preserve the original model verdict and record an independent justification before considering changes.

## Private intake

Run the first command to build the private key locally. Keep the original key with the issued copy. Place returns in a separate private directory with one latest JSONL export per reviewer. The last command applies only after a return arrives.

```sh
.venv/bin/python -m scripts.w18_review
.venv/bin/python -m scripts.w18_review --check
.venv/bin/python -m scripts.w15_feedback --key data/w18/review-key.json --out data/w18/feedback.json data/w18/returns/*.jsonl
```

Never commit individual returns, private keys, reviewer mappings or feedback summaries.
