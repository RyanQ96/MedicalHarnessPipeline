# W19B | Separate publication checks from excerpt selection

The first W19 results informed this revision. Freeze it before opening a second panel of six paired questions on distinct papers. Use the same fixed-claim protocol, two masked AI readers and sentence support audit as [W19](w19-protocol.md). Do not pool panels. Compare I against A for the primary contrast. Record all four arms, including ties, lost credit, empty answers, logical tokens and same-paper rereads.

* A runs the existing excerpt workflow.
* M checks report identity against the joined PMID independently. The locator sees the same input as A. A matching year alone cannot qualify a claim. Revisions cannot silently acquire an unsupported report year.
* I adds one request per eligible source to identify the study from methods lines. Generate the phrase and line numbers before deciding uniqueness. Keep the result body intact. Require both a preservation check and an independent citation check. Fall back to the original excerpt workflow if the proposal is unusable. Do not override a contradiction.
* P adds middle-dot decimal recognition for percentages. Preserve verbatim quotations.

Use W16 Q6 for development and regression only. The prompt and field order were explored on that question. The six new questions test the combined intervention. Results cannot isolate those two changes. The input construction deliberately supplies a leading report year and one result citation per claim. These are verification challenges, with no retrieval, competition scoring or final synthesis. Do not deploy from these data.
