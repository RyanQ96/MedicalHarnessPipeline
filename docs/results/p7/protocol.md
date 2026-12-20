# P7.v1 | Can choosing evidence before writing a sentence preserve scientific meaning?

**CPU preregistration only.** No P7 model has run. Read the [P6 full-answer study](https://artifacts.internalmeta.com/a/2314313395803353) and [P6.D checks](https://artifacts.internalmeta.com/a/1715006783624885) for the earlier evidence. This protocol fixes six retired questions and one full answer per Writer arm. The result of interest is a readable answer that preserves supported findings after admission. Citation identifiers alone establish no medical fact.

## Why run this comparison?

In the original P6 comparison all 32 raw actions were omit. The normalized plan offered no positive guidance. B still saw the full input evidence. For example, an exact GDF11 pointer at F4 and S10 in the P6.D manipulation coexisted with an omit action, and the original P6 B answer retained that finding after admission. The examples come from separate generations. The new experiment removes the model's plan and quotation step from both arms. The only manipulated feature is the order of two fields inside a sentence. The study cannot estimate the benefit of using aliases, of planning in general or of a larger model.

## Locked evidence

The selection specification and panel ledger include all 48 questions. Nine P5.S questions including M and six P6 questions are excluded. One remaining question has no historical selection. One cross-report selection is removed under the single-report rule. Retain the question in the sampling frame if other single-report selections remain. Two questions per historical panel were taken by the declared hash order. There are no replacements, new questions, scores, prior judgments, targets or earlier synthesized comparisons in the input.

The 31 cards contain the selected single-report prose in its original order, with exact ordered source aliases. They point to 90 links and 75 distinct question-local excerpts from 20 question-local reports. No additional sources or unselected candidates enter. Freeze the minimal private rendering map separately. A PubMed span must agree with its PMID and a full-text address with its PMCID. Report identity and scientific assignment need separate checks. Each card is a lead to test. A Methods row can establish eligibility. It cannot establish an observed effect. A location match, title, record year or same-PMID context supplies no independent proof of a scientific conclusion.

## What the offline checks establish

| Check | Observation |
|---|---|
| Full candidate order and source expansion through the actual exporter | 31 single cards and 74 pairs in both orders, 179 successful mappings |
| Two cards from the same report | 15 unordered pairs |
| Two cards from different reports | 59 unordered pairs, including seven that expand to eight through ten excerpts |
| Excerpt screening | Three title entries, eleven design entries and 61 remaining candidates. One card has no candidate outcome anchor. |
| Writer messages using the local tokenizer | 1,548–2,657 tokens per question, 13,988 per arm before template overhead |
| Synthetic ten-sentence repeated citation stress case | Up to 11,444 admission message tokens before template overhead |

The stress case repeats the largest serialized bundle with short artificial prose. Real text and template costs still require individual checks. The mappings used existing R sentences or synthetic text. Neither this table nor a successful structural check gives medical credit.

## Comparison and observable manipulation

| Version | Construction | Common admission |
|---|---|---|
| R | Replay the single-report selections with exact original bindings | R_post |
| A | One coherent full answer, text before uses in each schema object | A_post |
| B | One coherent full answer, uses before text in each schema object | B_post |

Both Writers get the same complete question, cards and sources, the same English system instruction, one fictional comparison and the same natural-language output contract. A language-model message is distinct from the API response schema. No JSON-order example is in either message. The separate decoder schema changes only the insertion order of the two sentence properties. Keep the required list in text, uses order for both. Compare the actual bytes, including ordered enums, and reconstruct each B request from A using only that change. Never recursively sort the POST. Record first public response field sequences as lists before storage. A manipulation counts as observed on an item only when both nonempty, valid drafts have the assigned order on every sentence. Always include all items in the primary comparison. No claim about internal reasoning order follows from the emitted keys.

Each entry must give original prose and one or two distinct card IDs. Expand each ID to its complete original evidence path. Keep the first occurrence of each repeated span in the order chosen. Repeated card IDs, any unbound ID, blank text, extra fields or lists outside one to ten entries invalidate a draft. Never shorten or automatically complete one. Record the initial proposal, ordered links, collapsed overlaps, local position, admission state, exports and all failed attempts. Report alias-like strings as a diagnostic without a new medical rule. Evaluate copying independently. Correct technical terms and exact estimates may need to be retained.

One or two cards can include multiple experiments. Cross-report relationships require the corresponding evidence on each side. Record a claim with only one side even when only one publication was cited. Do not copy other claims' sources into the local verdict. A report's original observation, an extension, a subgroup or composite component must remain distinguishable. The pinned cf43128 admission applies to all arms. Preserve structural flags, local checks, whole-answer checks after removals and sparse surviving indices. No extra judge, repair, best-of selection, silent fallback or replacement by R. R_post stays independently visible as the safety control.

## Call budget and stop conditions

| Proposed role | Maximum calls per question | Completion ceiling per call |
|---|---:|---:|
| Qwen3.5-35B-A3B, thinking off | 2 | 2,048 |
| GPT-OSS-20B low, local admission | 3 | 3,072 |
| GPT-OSS-20B low, residual admission | 3 | 3,072 |

Use greedy inference at temperature and seed zero. A first and B first each occur three times. R occupies each admission position twice. Execute all Writers before admission, with the question and arm order in cpu.json, no sharing across answers. The limits are eight attempts per question, 48 overall and 135,168 completion tokens. There are no extra probes, retries, repeat searches or new requests after a failure. Require tokenized messages plus a 2,048-token formatting reserve and the applicable completion cap to fit 32,768 before dispatch. A rejected request consumes its attempt. Incomplete, malformed and truncated cases stay in the denominator. Record actual tokens, time, stop reason and costs by arm. Never save private reasoning. The CPU code has no transport. A separate pre-execution lock and explicit GPU handoff are necessary before any real inference. Stop on any frozen input, byte, role, provenance, budget or service mismatch.

## Evaluation before viewing any votes

Lock all six generation records and actual render outputs before review. Independently mask and randomize two sets of packets. Deduplicate identical visible answers within each question. Include empty answers. First collect two independent whole-answer and sentence ballots under the P5 rubric plus separate citation judgments. Validate cited links, per-report support and claimed cross-report relations. Seal both first ballots and both citation ballots before releasing any target. Then collect minimal sufficient sentence groups for the four provisional targets per question. Seal both second ballots before decoding either crosswalk. Annotate both stages using independent readers, never as medical-expert consensus.

* Primary paired comparisons are B_post against A_post and each Writer post against R_post on the same six questions and 24 targets. A target is grounded when each reader supplies a sufficient group whose sentences are all fully supported by both readers. Also report agreement on an identical group and the stricter count excluding any reader's misassignment or overreach. Report gained, retained, lost, net and questioned cases by target. Preserve zero denominators as undefined.
* Identify losses from raw to post. If either reader loses every originally sufficient dual-full group to deletion, record dependence on deleted sentences. Otherwise distinguish loss of full support on retained groups from a changed group judgment. These are diagnostic associations. Report structural, local, whole and unresolved removals, incorrect assignment, overreach, insufficient or unrelated evidence, uncertainty, missing sides and empty drafts separately. Stratify single-report and multi-report citations by actual report identity and assess relationship meaning independently.
* Report paired overall preference including ties, split votes and abstention. Keep directness, coverage, sequence, referents, economy and relationship validity separate. Attribute a preference specifically to wording only with both readers' content-equivalence judgments and no safety discrepancy. Count raw and post sentences copied verbatim from any original R sentence and those with identical ordered citations too. Report fully copied answers and unchanged order separately. Compare local links and actual rendered bytes. A change solely in citation layout cannot establish better prose.
* A promising order requires the manipulation in at least five paired questions, a positive grounded difference over the other Writer and R_post, no lost grounded R_post targets, no increase in the counts of empty answers or sentences flagged by either reader for misassignment, overreach or missing sides over either comparator, and more joint preference wins than losses against R_post. Require at least one gain over R_post for which every dual-full sufficient group for each reader requires a sentence absent verbatim from the original R. This operational definition cannot distinguish cosmetic edits by itself. A wholly copied answer cannot demonstrate synthesis. Report each failed condition and costs even if coverage improves. If these criteria fail, stop and locate the first loss. Even a positive signal warrants only separately authorized replication on a distinct panel. This diagnostic cannot trigger a competition switch.

## Reproduction and responsibility

The competition development branch owns the input, Writer and paired diagnostics. The independent review session checks the freeze, observable field order and interpretation. Keep the historical controls sealed. Run the offline preflight with the project interpreter using `python -m scripts.p7_preflight --check` and validate `sha256sum -c docs/results/p7/freeze.sha256`. CPU checks exercise real rendering on original selections and synthetic mappings. Medical accuracy, generated answer quality and actual model cost remain unmeasured.
