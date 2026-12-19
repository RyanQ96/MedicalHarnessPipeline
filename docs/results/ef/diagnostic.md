# Where the EF1 credit changes occurred

All numbers refer to [fresh paired reads](summary.json) of the same twelve retired questions. Grounded credit requires both readers to find sufficient evidence in the answer, each with at least one complete group of fully supported sentences. A candidate ID is local to its own run. Sentence numbers start at one.

## Three narrow questions drove the difference between C and B

| Targets | Grounded arms | What changed |
| --- | --- | --- |
| Q1.2 and Q1.4 | C | A and B already had the Caravaggio results. Their candidate C5 said “The treatments were administered for 6 months.” It cited 32223112#a4 but did not pass scope selection. C admitted the identical sentence as C14 and selected it as sentence 5. Both readers needed this line for both outcomes. |
| Q9.3 | C | All three arms admitted the self-contained sentence identifying lower serum IGF1 in male Sirt6-transgenic mice, from 22367546#a7. A and B picked a shorter statement (“Transgenic males had lower serum IGF1 than wild-type males”). Only one reader credited it together with a partially supported lifespan statement. C selected the explicit version as sentence 4. |
| Q10.1 and Q10.2 | B | All first windows contained the 2001 F1-ATPase report 11309608. A and B protected lines a3 and a4 during expansion. The scope selector in A favored the shorter 90°/30° statement without an imaging label. One reader withheld credit. B selected C1 and C2, preserving high-speed imaging and ATP binding. C lost the report from the expanded window and report slate. It returned 80°/40° instead. Scope review flagged a 2021 paper for a 2001 request, an appeal cleared the flag, and the sentence survived. |

C gains three grounded targets and loses two against B. The other nine questions used the deep path and produced identical final answers in B and C. An extra initial citation can protect the relevant study or displace another useful line. A direct comparison of equal-sized retention policies is needed to separate that effect from planning.

## Two deep questions explain the losses against A

* **Q11.3 involves genuine loss of a result.** Both pathways read 18059259#a4 and a5. The later writer proposed the non-iPS background-cell reduction. Its proposed correction retained an unsupported year, the number guard fired, and A5 was omitted in all three paths. The report and study checks also rejected alternatives. Only arm A supplied a narrower statement through early claim D3. It reached the final answer as sentence 5, supported in context by another sentence identifying the Myc omission. B and C lacked a corresponding candidate at the scope step. A same-paper repair that preserves study identity merits testing here.
* **Q12.2 depends on the support rule.** All arms retained the same fully supported sentence 4 on efficient PTBP1 knockdown and lack of conversion, and both readers credited the result. One reader required a companion sentence. Arm A used the version of sentence 3 from D2 with 34582787#a6, a2 and a4. B and C used the same words from late claim A2 with a6 and a2. The screen marked this shorter citation set partial despite acknowledging direct support. Reader two had no fully supported group in B or C. This is a grounded-score loss with the core finding still visible, and a candidate for adjudication.

Together, B gains Q10.1 and Q10.2 and loses Q11.3 and Q12.2 relative to A. C gains Q1.2, Q1.4 and Q9.3 and loses the same two deep targets relative to A. The single net gain hides changes in research attribution, verification and review.

## Why historical W18 A1 scores are not a baseline for subtraction

The previous two-reader count was 37/48. EF1 A reached 22/48, with 17 lost credits and two gains. None of the twelve complete answers matched, even comparing only the ordered sentence texts. Twenty-two earlier sentences reappeared with exactly matching wording, ordered source IDs and excerpt text. One of those sentences changed its support label from full to partial (Q2 sentence 5 in W18, sentence 6 in EF1).

Of the 37 earlier credits, 12 still had at least one entire previously credited group per reader present verbatim in the new answer. Five of those 12 lost credit anyway (2.4, 6.2, 10.1, 10.2, 10.3). Their earlier group members were still available, but the surrounding context and the reviewing process could differ. For the other 12 lost credits, at least one reader's earlier groups no longer survived intact. This audit cannot assign a causal share to rubric drift. That would require holding the reviewed materials fixed.

[Overlap records](diagnostic.json) are reproducible from the committed notebooks and W18 masks with `python -m scripts.ef_diagnostic`. The script verifies the previous mask and votes, then compares membership without requiring adjacency or the same surrounding answer. Example groups use EF1 sentence positions. All labels remain unchanged. See the [EF1 notebook](notebook.json) for final claims and the local run traces for intermediate events.
