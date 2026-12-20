# Cited evidence audit

Complete this separate JSONL file during the first reading. Keep the ordinary ballot unchanged. Use one line per item, one entry per answer, and one entry per sentence in display order. An empty answer has an empty sentences array. Copy only the supplied item and answer labels. Use the excerpt labels shown beside that sentence.

Judge what each sentence actually asserts. Nearby prose can resolve a reference but cannot supply uncited evidence. Check which report, study, group, comparison, time and outcome each claim belongs to. A method can support an eligibility condition. It cannot establish an observed effect. A title or publication year alone cannot establish a finding.

* **links** gives a judgment for every cited excerpt, including repeated uses in different sentences. Use `relevant` for evidence bearing directly on a claim, its attribution or necessary context, including direct counterevidence. Use `irrelevant` for material with no such contribution, even within the right paper. Use `uncertain` when the connection cannot be resolved. Relevant evidence can still be insufficient.
* **reports** groups this sentence's excerpts by displayed record ID. Key each report by its first excerpt label in the sentence, even when another label appeared earlier in the answer. Rate the part attributed to that report as `full`, `partial`, `none` or `uncertain`. Full or partial support requires at least one relevant excerpt. A report with no applicable evidence receives `none`. Keep distinct studies and results within a report separate when judging support.
* **cross** concerns a claim connecting different reports. Use `na` if there is no such claim, even with extra citations. Use `supported` only if all sides have full support and the relationship follows. Use `missing_side` if a required side lacks evidence, including a comparison citing only one paper. Use `invalid` for a wrong attribution or unjustified relationship across reports. Use `uncertain` when unresolved. Two supported results can still yield an invalid comparison.
* **why** briefly explains the judgments. Identify any missing side, wrong condition, irrelevant material or ambiguity using the displayed evidence.

## Example

One sentence cites R3, R1 and R2 in that order. R3 and R1 belong to one report. R2 belongs to another.

```json
{"item_id":"itemX","answers":[{"answer_id":"answerY","sentences":[{"links":{"R3":"relevant","R1":"irrelevant","R2":"relevant"},"reports":{"R3":"full","R2":"partial"},"cross":"missing_side","why":"R3 gives the first result. R1 describes an unrelated endpoint. R2 lacks the stated follow-up time for the second result."}]}]}
```

## Evidence roles

Judge evidence against the specific claim. The same Methods row can directly answer an eligibility question, help identify a study population and still be insufficient to show an observed outcome. Verify report identity independently. Original results, extended follow-up, a subgroup, a composite endpoint and its individual components are not interchangeable. Where a publication covers several studies, assign each estimate to the study and conditions its own evidence establishes.
