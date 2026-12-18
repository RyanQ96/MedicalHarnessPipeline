# MedHarness research dashboard

For the GitHub-native view, open [the progress report](../README.md). The repository file viewer does not execute JavaScript. Keep `index.html` here as the single interactive copy. After refreshing the study snapshots, run `python3 docs/dashboard/github_view.py` from the root and commit `docs/README.md` with them. `--check` detects stale output. Register new cohorts and update the interpretation in `github_view.py` when the study changes. The [offline expert pilot](../calibration/README.md) has a separate, blinded export.

Open [`index.html`](index.html) directly in a browser. This is the self-contained **English offline report**; no server, model, package install or API key is needed. Use **Workflow → Full run · Q6** or open `index.html#workflow/run/6-plan`. The question selector keeps the same step when switching samples. `#workflow/run/6-claim_decision` opens the candidate decisions, and `#workflow/run/5-focus_core` shows the ASPREE cutoff.

## Update the page

The HTML is both the distribution file and the portable snapshot. JavaScript, CSS and the outer shell live under `src/`; edit those rather than the generated UI. The W6 execution snapshot is pinned to the six saved questions in the report, not to the latest Git HEAD. The research diagram describes intended capabilities separately from the recorded path.

From the repository root, with Python 3.11 or newer:

```bash
python3 docs/dashboard/build.py --check
# After editing src/:
python3 docs/dashboard/build.py
python3 docs/dashboard/build.py --check
```

No archives are needed to rebuild the UI. `build.py` reads the inline JSON in `index.html`, validates it and atomically replaces the page. An older copy can supply the data using `--snapshot /path/to/report.html`. To refresh the execution layer for the **same recorded answers**, use:

```bash
python3 docs/dashboard/build.py --run data/w6/release/end_to_end
```

This reads the saved traces, exports and score files only. It checks question IDs, the answer file hash, targets, judge protocol, round rankings, scored claims and token totals. It never invokes generation. A new experiment needs a new version label and corresponding plan, evidence audit, candidate decisions, prompts and scores. Do not attach a new run to old target judgments. For a new snapshot, `build.embedded()` returns the current report data, `build.read_run(data, run_dir)` attaches the event layer after updating related records, and `build.render(data)` creates the standalone HTML. Review any narrative counts and the assertions before publishing an updated snapshot.

## Interpretation

- 29 display steps group 555 generation events across six W6 questions, plus each archived export and offline Judge v2 result. A saved plan does not incur a planner call. The short and registry paths did not execute on these questions.
- Each generation event is assigned once. Rerank time is nested in the retrieval event; the explorer subtracts it from retrieval and displays it on the corresponding rerank row. Timings are sums of logged durations, not elapsed time. Zero is the timer's recorded precision; missing timers are not estimated. Encoder batches are not chat calls. Judge costs are separate.
- The two rerank views expose the recorded top input IDs and logits. Per-round final ranks are reconstructed from the document scores with article ID as the tiebreaker. The logs do not contain raw dense similarities or every initial keyword hit. Only the final answer has a v2 score. Candidate and result-memory text is unverified model output until checked.
- D = initial draft, A = focused alternative, S = final answer sentence. The per-candidate view links the actual readbacks and verification calls with final selection. Exported references can pool multiple source spans from one paper.

## Tests

`python3 docs/dashboard/build.py --check` is the deterministic content check. Each `tests/check*.js` file is a standalone browser-console function; evaluate it as `(<file contents>)()` with the dashboard loaded. Run separately at desktop and mobile sizes. Expect `errors: []` for each. `check_run.js` walks all 174 question/step views and all 91 candidate histories. `check_map.js` exercises the architecture and `check.js` covers the older tabs. Browser back/forward and hash URLs use client-side state only. Commit the refreshed HTML, assets and tests together. Do not commit local indices, original run directories or model caches as dashboard dependencies.

## W11 paired trial

Open [W11 study](index.html#w11) to compare four variants on 24 synthetic questions, each with four targets. A applies the combined W10 approach to these questions. B can add up to two primary studies that match explicitly named trials. G extracts an evidence graph from each report before seeing the question and verifies its synthesis. D adds a bounded correction step. The primary comparison is D against A. **Coverage by number of source papers** splits the questions into 18 built from two papers and six built from three. Expand **Question groups, study design and prompts** for the three groups of eight questions each.

In the [question inspector](index.html#w11/1), the example evidence graph links one study to its recorded roles and candidate decisions. Expand a role or candidate to read the original excerpts. Match line IDs within that report. The answer cards below use separate reference IDs for each variant.

The build reads `src/w11.json` when present. Use `--w11 PATH` for a different copy of the same study. Each question adds an integer `papers` count to the paired format. An optional `graph` records the report title, study identity, source lines, role edges and candidate claims. Both edge IDs and claim references must resolve to lines in that report. The build checks the cohort, linked excerpts, votes and primary comparison. Run `tests/check_w11.js` to exercise each question, graph, decision and citation.

## W10 paired trial

Open [W10 study](index.html#w10) for the four variants on the same 12 synthetic questions. The primary comparison is D against A. W applies the W9 approach to these questions. The W9 tab keeps its own cohort. Expand **Paired comparisons and coverage by question** for the secondary comparisons and links to each answer. Use **Question groups, study design and prompts** for group totals and prompt text. In [question 3](index.html#w10/3), select an answer sentence to read each quoted passage.

The build reads `src/w10.json` when present. Use `--w10 PATH` to supply another copy of the same study. The build checks paired targets, reader votes, citation excerpts and the primary gain, loss and leave-one-out counts. The optional `notes` field holds a list of plain-text findings. Run `tests/check_w10.js` in the browser alongside the earlier checks.

## W9 paired trial

The W9 tab reads the retired cohort in `src/w9.json` and keeps W6 execution data separate. Use `#w9/3` for the third question and expand its Writer draft to inspect the original decision and citations. Run `python3 docs/dashboard/build.py --check` and the `check_w9.js` browser checks. The [W9 study notes](../results/2026-12-17-w9.md) include the locked comparison, limitations and commands to reconstruct results. The interpretation and examples correspond to this recorded run. Review them before changing snapshots.
