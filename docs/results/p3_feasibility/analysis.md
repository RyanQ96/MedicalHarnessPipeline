# Can a local evidence change improve a submission?

We compared the current Task 2 exporter with the local single-sentence screen. Across 66 archived answer paths, 24 ended with a statement citing more than one report. We kept all text and every report identifier fixed. We appended previously cited lines from those same papers to the local evidence for the final sentence in a copy of each record.

| Development paths | Final comparisons | Changed local material | Changed export bytes |
| --- | ---: | ---: | ---: |
| P0 | 6 | 5 | 0 |
| P1 | 6 | 3 | 0 |
| P2 | 12 | 10 | 0 |

The current exporter assembles one article-level excerpt from the ordered union of its used lines. It emits a list of article references for each sentence. The local screen sees only the specific lines attached to the sentence. Adding local links to existing material changes what that screen can see while leaving the submission identical. We made no new judgments. The six official examples have placeholder excerpts. Neither a two-paper limit nor an excerpt-length limit can be inferred from them. The exact multi-excerpt rule remains unconfirmed.

On P2 STOP the two readers credited 45 targets, of which 36 passed full support. Holding the recorded sufficient groups fixed, eight of the nine lost targets depend on the local support label for a final comparison. Q6 accounts for two, Q9 for two, Q13 for one and Q14 for three. Q14 target 3 needs the comparison for just one reader. A change in evidence presentation can alter both human interpretation and automatic screening. We do not credit any of the eight as recovered. The grouping is diagnostic.

In scope_synthesis.compare the writer can see all retained candidates. It names two IDs for the relationship. The blind comparison verifier and local final row then use the two chosen citation lists. Q13's internal comparison lacked 16625204#a5 and 16625205#a6. Q14's lacked 24797481#a3 and 26001423#a3 among other lines. The export already included those lines through the earlier findings. Other cases can involve actual unsupported comparisons or disputable judging.

## Output length

P2 first-pass SOURCE had 8 truncated decisions out of 15, versus 3 of 15 on repeat. Ten SOURCE choice requests had matching hashes across runs. One Q6 response reached 420 tokens and the next completed in 152. The local Qwen tokenizer encodes each compact choice-only JSON example in 5–7 tokens, excluding the end marker. This describes output size, not model reliability. The original schema included a free-text reason. Incomplete responses were not retained as votes. We cannot establish what their decisions would have been. No new model calls were used.

Reproduce using the local archived data with `python -m scripts.p3_feasibility`. See [audit](audit.json).
