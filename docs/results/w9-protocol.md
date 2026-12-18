# W9 prospective evaluation protocol

The development pool includes the public examples and every previously opened split, including W8. The W9 extension contains 12 locally authored questions on paired reports from the indexed literature. Two separate authors without candidate access prepared clinical and basic prompts. The implementation team received only the task structure and counts before locking the candidate. Require a question-only generation file, exact supporting excerpts in the corpus, no reused reference paper IDs and no normalized question or target duplicates against the checked pools. These checks cannot establish topic independence, absence from pretraining or representativeness of competition questions.

Lock the full generation code, configurations, question file, references, anonymous review code and this protocol with SHA-256 before generating. Inspect no W9 content or outcomes before lock. Run once with frozen weights. A retry after an infrastructure failure must retain the complete evaluation population and disclose the failure. Do not select random seeds, edit references, tune a policy or promote a default on these results. Retire this split to development after opening.

## Arms and estimand

Each question shares planning, retrieval, routing, title screening and core recommendations. Maximum eight papers, 49,000 characters in the focus reading window and 10 answer sentences. The extraction budget and soft 55% target for visible lines stay the same. Keep evidence identifiers and original quotations. For questions bypassing the focus route reuse the unchanged output everywhere. No new paper queries, model weights or optimization on labels.

* A uses W8 S55.
* B adds same-report context verification after A. Count a recovered sentence only after rechecking. No new synthesis.
* R replaces up to two tail papers before reading using topical and original-report signals in the admitted pool. Protect the leading half. Identity cues rank candidates only.
* C adds round-robin, relevance-ordered findings and local qualifier retention on R's evidence and extracted memory.
* D applies the same verification as B to C. This is the preselected candidate.

Primary contrast D minus A. For each of 48 targets, require **both** blinded model readers to find a sufficient bundle of sentences in the answer, with support from the cited excerpts. Accept alternative reliable articles, equivalent units or wording, explicit alternatives, implicit question scope and multi-sentence support. Require material conditions, study attribution, comparison, direction, time window, endpoint and quantitative values. Do not infer an answer from the excerpt alone or pool different studies or time periods. Randomize aliases and deduplicate identical outputs using scripts.w8_blind with seed 781342 in A B R C D order. Readers see only the question, target texts, anonymized sentences, bundles and cited excerpts. These judgments share a model family and are not clinical adjudication. Empty or failed answers receive zero coverage. No post hoc target exclusions.

Report hits, gained and lost targets, wins/ties/losses by question, exact paired two-sided sign test excluding ties and range of net gain after removing any one question. Report named clinical, open clinical and open basic strata separately. Open questions combined are a resilience check. Estimate uncertainty by question, never treating nested facts as independent. Secondary descriptive comparisons R−A, C−R, B−A, D−C and D−B are exploratory. Reference-paper recall in admitted pool, preview and reading window is diagnostic only. Report actual generation tokens including reused prefix, context rescues, strict verbatim checks and reference-free Qwen sentence support. The Writer-family semantic matcher, if used, is diagnostic only.

A positive result requires gains robust to any one question's removal, no loss in either open stratum, no reduction in aggregate sentence support and a paired sign test below 0.05. Even then run a separate unseen replication before adoption. Underpowered or negative findings remain public in the project record. This protocol does not estimate official scores.
