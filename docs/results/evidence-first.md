# Evidence before writing

The research branch starts at `ced3a33`. The competition configuration stays unchanged. Keep the single early draft as the working control. The simpler no-draft path is worth measuring for cost. Neither the early selection rule nor the full prototype warrants promotion on these data.

## What the studies test

A question can specify an experiment, treatment, population, time, endpoint and statistic. A report may support one of these without supporting their combination. We want to identify missing evidence before composing a narrative. A verified result must keep its own context. A useful planner would protect the last finding for a requirement, reread an incomplete source, reconsider an overlooked report, and launch a targeted search only when necessary.

The current prototype uses planner facets as provisional requirements. The reader nominates source IDs. Each record has one result and up to four context lines from the same report. A question-blind check inspects those lines and assigns roles. A separate check sees the question and publication metadata and can accept a subset of the proposed links. Missing roles remain explicit. One additional pass may reread up to four abstracts from the window and open two from the existing pool. Additional search is recorded as pending. The writer receives accepted records in order. It has no authority to add, delete or reorder findings. Free cross-study comparisons and conflict explanations remain outside this prototype.

## How to interpret credit

EF1 and EF2 count a provisional target when both masked AI readers credit the answer and each has at least one sufficient group of sentences rated fully supported by the independent Qwen excerpt screen. The readers share a model family. These studies do not establish expert agreement or official competition performance. Reused model requests are charged at full logical cost. The support denominator counts emitted sentences, so a blank answer can artificially improve that percentage. Always inspect both figures.

### EF1 · Initial draft

[Protocol](ef/protocol.md) · [Paired data](ef/paired.json) · [Target audit](ef/diagnostic.md) · [Totals](ef/summary.json)

| Path on 12 retired questions | Both readers | Both with full support | Full sentences | Empty | Tokens |
| --- | --- | --- | --- | --- | --- |
| A · Single draft and checks | 22/48 | 20/48 | 57/63 | 0 | 1,483,333 |
| B · Protect draft citations only | 23/48 | 20/48 | 58/66 | 0 | 1,360,996 |
| C · No early draft | 24/48 | 21/48 | 57/64 | 0 | 1,316,254 |

C saved 11.3% of tokens against A. Three targets appeared and two disappeared, with two wins, eight ties and two losses by question. B and C produced the same answers on all nine deep paths. Their remaining differences arose on three narrow paths. Q1 illustrates selection loss. A verified the six-month duration but omitted it. Q11 illustrates a possible advantage of the draft. Only the early phrasing survived a repair. The limit check hit the output ceiling in all three Q2 runs. Support for multi-report sentences was 1/2, 0/2 and 0/1 respectively.

Four paired post-selection [timings](ef/timing.json) on two questions averaged 33.64 seconds for A and 28.37 seconds for C. The timing excluded retrieval, scoring and application caching. Server-side prefixes could still be reused. In [the historical comparison](ef/diagnostic.md), five previously credited targets lost credit even though their old supporting sentence groups reappeared. Context and judgments changed. Use within-study comparisons only.

### EF2 · Evidence retention

[Protocol](ef2/protocol.md) · [Exposure](ef2/exposure.json) · [Target audit](ef2/diagnostic.md) · [Totals](ef2/summary.json)

| Path on six fresh questions | Both with full support | Full sentences | Empty | Tokens |
| --- | --- | --- | --- | --- |
| A · Single draft | 11/24 | 18/18 | 0 | 663,990 |
| C · No early draft | 11/24 | 23/24 | 0 | 602,326 |
| W · Raw relevance | 12/24 | 21/22 | 1 | 604,084 |
| D · Requirement cues | 11/24 | 24/24 | 0 | 589,026 |

W and D retained up to six lines in a 36-line window. Report order and subsequent reading could change with their choices. D gained one grounded target and lost two against W. It missed the declared criterion for improvement. The sample intentionally stresses short comparisons. These questions are now development material. Q3 shows why coverage can fall even if the required articles were read. Two correct RENOIR findings passed verification, lost eligibility during scope selection and were never reconsidered after rejection of a different vaccine. W produced no answer for Q6. Three calls hit length limits across A Q2, D Q2 and C Q5.

### EF3 and EF3B · Requirements through final writing

[EF3 protocol](ef3/protocol.md) · [EF3 totals](ef3/summary.json) · [EF3B protocol](ef3b/protocol.md) · [EF3B totals](ef3b/summary.json) · [Case notes](ef3b/review.json)

These are four previously examined failures. There are no reference scores for these probes. X extracts original results and L attempts to rewrite the same findings with identical citations. A rejected edit falls back to the source, which can still depend on unstated context.

| Reading method | Requests with a link | Findings | Full X and L, each | Empty in each | Accepted edits | Tokens X / L |
| --- | --- | --- | --- | --- | --- | --- |
| EF3 · Multiple reports together | 13/23 | 6 | 6/6 | 1 | 1 | 34,356 / 37,840 |
| EF3B · Separate reports | 17/23 | 10 | 9/10 | 1 | 3 | 41,637 / 47,059 |

EF3B also tightened allowed IDs and skipped apparent pooled analyses unless requested. Its extra calls and different follow-up reads confound any single-factor comparison. The first EF3B export stopped when selected full-text passages were missing from the export validation context. The rerun verified every selected PMC line against its archived passage, exposed only the selected lines, and repeated all four cases. Both arms used identical source mappings.

* W17 Q1 produced no EF3B finding. The second read contained the duration and two results from PMID 32223112. All eleven requests returned empty proposals. The gap arose before verification.
* W17 Q11 went from empty to three findings. The tumour sentence was rated partial. Two accepted edits carry an extraneous opening brace in the archived output.
* EF2 Q3 included the correct reports but swapped vaccine labels on two internal links. A planner assumption of 95% confidence was too specific for the question. Several estimates had other confidence levels.
* EF2 Q6 moved from linking a pooled analysis to SKYLIGHT 2 to linking a different report's week 24 sleep result to SKYLIGHT 2 week 12. All six facets now had links, so the planner skipped the second read. The original week 12 request remained unanswered.

The next falsifiable change would keep a request open until the specific study, endpoint and time agree, and record partial evidence separately. Test recovery of already-verified alternatives before adding retrieval. Use these four cases for regression only. Freeze the matching rule, baseline, near-miss controls, blinded adjudication boundaries and cost budget before a fresh comparison.

## Rechecking the archived runs

Use the matching generation revisions (`10f981a`, `6035772`, `6ba0887`, then the EF3B study commit). The manifests in each results directory identify inputs and generation code. The local data directories contain the larger traces. Set `MH` to the read-only corpus checkout. Use that checkout's Python environment and the study worktree as the current directory. The commands below read saved judgments and never call a model.

```sh
for run in ef ef2 ef3 ef3b; do sha256sum --quiet -c "data/$run/outputs.sha256" || exit 1; done
python -m scripts.ef_measure --root data/ef --gold "$MH/data/w17/locked/gold.jsonl" --out docs/results/ef --check
python -m scripts.ef_measure --root data/ef2 --gold data/ef2/sealed/gold.jsonl --out docs/results/ef2 --arms A C W D --check
python -m scripts.ef3_report --check
python -m scripts.ef3_report --root data/ef3b --out data/ef3b/study.html --summary docs/results/ef3b/summary.json --review docs/results/ef3b/review.json --check
```

For a fresh run, use isolated output paths with `scripts.ef_run` or `scripts.ef2_run` and pre-register a distinct question panel. The `scripts.ef3_run` diagnostic runner reads four fixed C checkpoints by hash. Use `--separate-reports` for EF3B. The post-run notes are only used by the report renderer.
