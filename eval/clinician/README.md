# Clinician gold answers

`gold.jsonl` holds gold answers written by hand by the clinician of the group, in the challenge's submission format: one JSON record per line with the same fields as the official sample submission, and `team_id` set to `gold`.

- Only answers marked final are in the file. A question that is still being worked on is missing, so the file grows one question at a time.
- Every `ref_excerpt` is copied verbatim from the cited corpus document. Several passages of one document are joined with ` ... `.
- The file is written by the goldbench tool of the `spark` repository on every save. Do not edit it here, because the next save overwrites it.
- It is evaluation material only. The pipeline must never read it: the challenge forbids hardcoded answers to the sample questions.
