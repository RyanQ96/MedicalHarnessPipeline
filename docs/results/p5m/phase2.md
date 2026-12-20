# P5 | Independent target review

Use only the current assigned packet and its matching original anonymous answers. The whole-answer votes are closed. Do not change them. Each item supplies the same item and answer IDs with a separate list of provisional targets. Each target has an opaque target_id and text. Do not use another answer to complete a target. Number sentences from one within the current answer. The test concerns what the answer actually expresses.

For every answer and target, list **all minimal sufficient sentence groups**. A group earns credit when its sentences together explicitly convey the entire target. Include any necessary study identification or antecedent sentence. Preserve study, population, intervention, comparator, endpoint definition, analysis, time, direction, denominator, magnitude and uncertainty when material. Equivalent medical phrasing and equivalent units are acceptable. Use citations to check assignment and equivalence. A different report can support the same fact if the evidence and conditions genuinely match. Explicit information only in excerpts, question text, title or target cannot complete the answer. Do not infer requested statistical significance solely from an interval. Do not require a single sentence to answer the entire question.

* Each inner list is a complete alternative group of distinct integers, in increasing order. If removing a member still suffices, remove it. No duplicates or supersets. Two separate sufficient sentences produce [[1],[3]]. Two jointly required sentences produce [[1,3]].
* Use [] for missing content, an empty answer or insufficient identification. Use null only for genuine abstention, with an explicit reason. Give a separate brief reason for every answer and target, including absent facts. Never share a rationale across answers.
* Return one JSON object per line. Preserve every original item, answer and target ID. Use the following shape with as many entries as needed.

```json
{"item_id":"opaque","answers":[{"answer_id":"mask","targets":[{"target_id":"t1","groups":[[1,3],[4]],"why":"S1 identifies the trial for S3. S4 stands alone."},{"target_id":"t2","groups":[],"why":"The comparison omits the enrolled age group."}]}]}
```

No support verdict edits or ranking are requested. Do not consult external materials or another reader.
