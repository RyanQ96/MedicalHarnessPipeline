# B1 decision brief · can the new Writer replace the original?

## Context

**No. Keep the original competition pipeline.** We have evidence about the measurement error and the generation cost, not a valid estimate of the revised Writer’s effect. An unchanged outcome with a better judge is not a system improvement. The overnight decision closes this qualification attempt without changing any historical grade, model, threshold or default.

This is a local proxy, not the NIH result. The baseline is `ced3a33`. The preservation candidate P1 (`d335918`) is isolated. The signed [B1 gate](B1-gate.md) predates the runs. Neither a new prompt nor a better-looking score can substitute for a complete paired assessment.

## Q&A & references

### Is there a defensible score for iteration?

**For finding errors, use J1 as a diagnostic. For selecting a version, none qualifies.** J1 makes direct judgments from original text, cited excerpts, bibliography and targets. It was more repeatable than J2 on the real material. However, it sees the targets while deciding what constitutes a response unit. That can change the denominator. The prespecified release condition requires target-blind extraction.

| Setup | What was established | Decision |
|---|---|---|
| J0 · serial inventory then matching | The first stage inserted an unspoken comparator. The second inherited it. On fictional controls both repetitions missed the same six bibliographic-year-dependent facts despite 74/74 repeat agreement. | Historical only |
| J1 · direct | On 20 unique real submissions: 78/80 target decisions repeated, mean absolute F1 difference 2.35 points. One safety-window interpretation still moved one answer by 44.44 points. | Diagnostic only |
| J2 · evidence inventory then answer-anchor matching | On the same material: 74/80, 6.51 points. A shared quote could let the wrong proposition stand in for an endpoint. | Failed real-text repetition thresholds |
| J3 · answer-only inventory then joint verification | The two readings repeated all 80 target decisions on S4. The qualification key was invalid. The prepared 18-question independent transfer was not graded. | Unqualified; not a demonstrated failure on real text |

[Q1 experiment](https://artifacts.internalmeta.com/a/1715822500168533) · [R1 real submissions](https://artifacts.internalmeta.com/a/2283661223031347) · [S3 key incident](https://artifacts.internalmeta.com/a/1954737299022045) · [S4 ballots and source checks](https://artifacts.internalmeta.com/a/1693021399040469)

### Why did the apparent zero not settle the Writer comparison?

The old local Dev A grader reported 11.99%, 8.33%, 4.76% and 0% for original, shared draft without revision, existing revision and first preservation revision. The first preservation treatment **P is not P1**. In one example the first two result sentences and linked excerpts matched across B0 and P, though later sentences differed. Adding “placebo” in one inventory created a three-hit advantage. In the new sensitivity analysis, neither answer received that comparator. The B0 and P panel scores were both 19.41% with linked metadata and both 0% under strict suppression. These are different measurement policies, not an improvement in the exported responses.

The old whole-sentence double read gave 15/24, 18/24, 16/24 and 18/24 respectively. B0 and P hit the same 18 facts. P did not establish an advantage over using the initial full draft without revision. This does not imply the candidate's omitted conditions are harmless. Across the P diagnostics, exact study/arm relations and citation scope still require work. [Original answers and decisions](https://artifacts.internalmeta.com/a/2372811143512393)

### What broke beyond model judgment?

1. **Truth construction.** S3 awarded all distinct supported statements, not just the units in complete fact matches. The resulting 24 extra units affected 17/24 submissions. S4 then passed two independent arithmetic checks, but the key silently inserted a missing endpoint from outside the answer. Four judgments and two subsequent independent source checks rejected it. A parallel construction with an explicit antecedent was accepted. This is an evidence-boundary issue, not a reason to require verbatim repetition.
2. **Counting.** Choosing a proof of a reference hit and judging every response claim are different tasks. On one fixed graph, relabeling units changed F1 from 88.89% to 100% while all three targets stayed covered. Even with no tie, one target provable by A or B+C receives precision 1/3 while A is supported and 2/3 when only A loses support. The counter therefore increases F1 from 50% to 80%. This is a software counterexample, not a measured clinical performance swing. [Proof, bounded enumeration and code](https://artifacts.internalmeta.com/a/1164405219567474)
3. **Interpretation.** Correctly identifying an explicit conflict can add an answer unit without adding a reference fact. Do not omit uncertainty to increase fact precision. Keep conflict identification, evidence support and scientific safety separate; the official weighting is unknown.

### What did we actually run and how long did it take?

The 12 original development questions ran through the complete upstream system, with additional Writer runs on the same evidence and drafts. The queries' first-to-last metered spans provide lower bounds: **median 373.76 s, p90 394.86 s, range 363.47–402.93 s**. Six-worker CLI throughput was 67.78 and 63.27 s/question amortized. Cold service-inclusive batches took 788.07 and 673.01 s. No standalone end-to-end P1 latency was measured.

Logical tokens on the 12 development inputs: original 1,614,393; B0 1,696,092; B2 1,723,623; P1 1,726,065. P1 adds **6.92% vs original** and **0.14% vs B2**. These are alternative deployment paths, not four separate bills. All 4,902 physical generator calls totaled 5,512,150 tokens, including the interrupted first confirmation shard. Evaluator contexts are not included. [Per-query timings](https://artifacts.internalmeta.com/a/2369691390498080) · [Token and release audit](https://artifacts.internalmeta.com/a/29991011523845077)

### Why not resume confirmation now?

The public split is frozen: a six-question fast screen, all twelve development questions after at most two changes, then independent reporting for 110 non-tuning project questions and six samples. All six samples remain; 27 of 40 locally derived targets count and 13 lack complete provenance. The 128 questions have 526 eligible targets. They are not all fresh external holdouts.

The first 36-question shard stopped after 3,354 metered calls: 28 clean states, six partially consumed histories with 292 paid requests, two unstarted. No complete output. The controller passed an offline preflight and isolation tests. Its composite format is not the unmodified release assembler's input. The [offline accounting projection](E06-accounting.md) checks the meter boundary only; it is not admission, a live restart or a full interface test. There is no 110-question effect estimate, paired confidence interval, independent confirmation preference audit or sample comparison.

### What precisely has to change before the next decision?

- **Benchmark coordinator:** freeze how question context may resolve ellipsis and whether evidence is statement-local. Independently verify each essential answer-side qualifier, reference match and evidence link before using a key. Do not repair a scored test retrospectively.
- **Benchmark coordinator:** define correctness of each distinct response unit independently of which proof happens to cover a reference. Separately enumerate complete supported reference matches. Require invariant results under ID relabeling and no improved score from losing support at a fixed denominator. Protect against duplicates and off-reference filler. This is a requirement for a future version, not an adopted scoring rule.
- **Independent validation:** precommit a new version, with blind extraction, paired repeats, known-truth controls, real-text review and a hard stop on unresolved material differences. No substitute board within this attempt. Keep all old measurements for diagnosis.
- **Competition:** only after a trustworthy evaluator is demonstrated, return to the frozen same-component comparison. Evaluate the original, B0, B2 and P1 as complete sets, never selecting the best answer by question. Before a release recommendation require the full paired gate, scientific and citation safety, conflict handling, integration proof and costs. No current GPU authorization, dispatch, submission or merge.

[Versioned direction register](https://artifacts.internalmeta.com/a/1221364123912937) · [Iteration contract](R1-transfer.md) · [Recovery contract](B1-recovery.md) · [S4 stop rule](Q2b-dispute-review.md)
