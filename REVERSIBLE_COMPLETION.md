# Reversible QMap Writer completion

Set `full_writer.reversible_completion: true` to opt in. The existing Writer must be enabled with plain `uses_first`, `preserve_explicit`, `relation_completion: true`, no relation offer, and `study_binding.question_conditioned: true`. Registration carry runs independently first. A changed citation path disqualifies that position.

Only a single inserted statistic qualifies. The allowed forms are a labeled interval, p-value, SD, SE or sample size in parentheses or after a final comma, or ± after a percentage. Removing that exact annotation must reproduce every byte of W1. Reject collapsed or invalid uses, any mismatch with the ordered expanded paths, dirty W1, clean W2, any W2 defect besides sole `unlocated_number`, or no newly missing numeral inside the insertion. This deliberately skips paraphrases, corrections, multiple edits and unrecognized formats. The lexical check cannot establish entailment or detect an error already shared by both drafts.

`first_draft` retains W1. `reversible_completion.w2` records completion with any existing carry. `proposed` and `rolled_back` are one-based. `candidate` goes through unchanged native admission. See `positions[].outcome` for restored rows and the outer `reason`, `fallback` and `final_indices` for delivery. No additional request stage or retry. A restored row can make Local or Whole run when filtering would have skipped it.

## Offline

From the checkout root, supply a JSON object on stdin with `cfg` (historical config), `payload` and `aliases` (first two outputs of `full_writer.project(pre_writer_state)`), and `snapshot` (the corresponding prior public `full_writer` event including `first_draft`, `candidate`, `uses` and aliases). Use the exact original projection. The hook recomputes proposals only, ignores prior votes and returns null for inapplicable paths.

```sh
CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES='' python3 -IBS -c '
import json, sys
sys.path.insert(0, ".")
from medharness.reversible_completion import propose
print(json.dumps(propose(**json.load(sys.stdin))))
'
```

Run the socket-blocked fictional delivery and replay tests with `CUDA_VISIBLE_DEVICES='' python3 -IBS tests/test_reversible_completion.py -v`.
