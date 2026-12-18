# W11 prospective protocol

Lock before running. Use all 24 newly authored questions (four targets each) without editing or excluding targets. Eight named clinical, eight open clinical and eight open basic science questions. Eighteen use two reports and six use three. The 54 reference papers have distinct PMIDs. Screen exact normalized questions, targets, topic labels and reference IDs against prior evaluation material. This guards against direct reuse. Semantic overlap, exposure in pretraining and selection bias in model-authored questions remain possible. Retire the split to development after opening.

## Interventions and budget

Start each question once with W10 combined (A). Carry the entire previous state into each intervention. B supplements missing original reports from the admitted pool. G adds a per-report, question-independent study map, later question-guided selection, checking and synthesis. D adds one corrective pass with same-source restrictions and fresh checks. Freeze weights, inputs, code, prompts and evaluation rules. Only question IDs and text enter generation. Use the fixed local retrieval corpus. Count cumulative model token usage per arm including shared prefixes. Increased compute and repeated synthesis confound attribution to representation alone.

## Primary comparison

D minus A on the sum of targets supported and covered in each question. Use two isolated AI reviews per question from the same model family with masked aliases and randomized order using the existing W8 blind protocol (seed 781342). Accept equivalent language, units, a reasonable implicit question scope, either explicit OR branch, cross-sentence coverage and any supporting citation. Require all material conditions, relations, comparisons, timepoints, outcomes and quantities in the answer with support from its own excerpts. Each reader may supply alternative sufficient sentence groups. Both must credit the answer. No expert adjudication or relabeling for this comparison.

Report gained and lost targets, question wins, ties and losses, the exact two-sided paired sign test excluding ties, leave-one-question-out sensitivity, each stratum and two versus three reports. B minus A, G minus B, D minus G and D minus B are exploratory. Check citation support independently using the W7 Qwen3-30B full-support screen.

A positive signal requires a positive gain with p < 0.05, a positive sum on deleting any one question, no net losses in either open stratum, and no decrease in aggregate fully supported sentence rate. Require independent replication for promotion. Keep W8 S55 as the default. This is an internal benchmark, with no claim of official competition scoring or clinician validation.
