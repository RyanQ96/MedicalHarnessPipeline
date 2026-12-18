# W13 prospective decision rule

Freeze before opening any W13 question, answer trace, reference or vote for analysis. Control generation can run in parallel with engineering using the sealed question-only input. Development used the retired W12 H replays and synthetic attribution pairs. W13 cases must be retired after this analysis. No weight updates, gold-based rewards, or learning across requests.

## Split and arms

Three separate authors provided six clinical named, six clinical open and six basic open questions. Each group includes three mixed and three control items. Twelve questions use three reports and six use two. Check exact question and report overlap against earlier gold, verify quoted nuggets against indexed text and seal references separately. Labels are provisional. This deliberately enriched set cannot estimate the frequency of mixed findings in SPARK.

| Arm | Intervention |
|---|---|
| A | W12 candidate with legacy policy off |
| B | Same first draft, then S1 with up to two acquisition actions before verification |
| V | A then static review of its explicit two-paper synthesis. Remove a failed synthesis while preserving individual findings |
| C | V plus up to one decision |
| D | V plus up to two decisions |
| E | V plus up to four decisions |

C, D and E are checkpoints on one trajectory. The policy sees no future cap. A stop carries forward the same answer and costs. Operations add an unused finding, read one previously retrieved report with a specific request, compare a pair, or stop. An attempted reread permits one same-result correction. A failed operation consumes a decision. New rows must pass a source check and a separate question-scope check. The policy cannot rewrite unrelated facts. The two-paper check uses Qwen3.5 to decompose a comparison, GPT-OSS-20B to check each attribution in isolation and Qwen3.5 to check the interpretation. Neither of these grounding checks sees the question. The admission check sees it. Record incomplete calls and reject partial proposals. Stop the batch for transport failures.

## Evaluation and promotion

Use masked W8 packets with seed 781342 and arm order ABVCDE. Collapse identical answers. First obtain two separate context-isolated AI reviews of each supported target, accepting alternate citations, equivalent units, paraphrases and cross-sentence support. Both must agree to award credit. Then collect two new masked AI reviews of each conflict event. No credit for juxtaposition alone, a difference in significance alone or unsupported explanations. Both must see a supported explicit contrast on the reference event to count a TP. Without that consensus any explicit mixed vote counts as an FP. A missed positive also incurs an FN. Report negative-control false alarms separately. These reviews share a model family. Independently run the unchanged W7 Qwen3 sentence-local full-support screen across deduplicated sentences. Report all sentences and cross-paper sentences separately. This screen is fallible and does not train or control generation.

Primary comparison D versus V measures the added policy. Also compare D against A for the whole change and D against C for the incremental second decision. V versus A, B versus A, C versus V and E versus D are exploratory. Use per-question paired wins, ties, losses and two-sided exact sign tests excluding ties on credited fact counts. Include gained and lost facts, pooled conflict F1, false positives, full-support fraction, actual full-path tokens and calls. No invented composite or official score. Caps are decision counts, not equal compute.

To advance D require a strict gain in supported fact count versus both V and A, no decline in conflict F1 or full-support rate, no increase in false positives, and total generation tokens at most 1.20 times A. Prefer the shorter cap if a further round adds no supported facts or correct conflicts. Require fresh replication before any default change. The W8 S55 default stays fixed.
