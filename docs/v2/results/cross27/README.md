# Cross27 · Paired clinical scoring crossover · 2026-12-28

**Owner:** 00, offline evaluation. **Status:** Complete, diagnostic only. No model, prompt, runtime or evaluator setting changed. This is a fork from the v2.1h source snapshot, not a candidate pipeline. See `DESIGN.md` for estimands and `scores.json` for the 32 anonymous question means and canonical answer hashes. The answer hash uses UTF-8 JSON with sorted keys, no ASCII escaping, separators comma and colon. No private votes included.

| Answers | Judge3 Primary (P) | Excerpt (E) | Strict (S) | IR1 (I) |
|---|---:|---:|---:|---:|
| B0.2 | 78.94 | 63.39 | 55.35 | 20.23 |
| v2.1h H100 run 1 | 86.75 | 65.39 | 55.72 | 7.74 |
| v2.1h H100 run 2 | 94.66 | 88.98 | 78.42 | 11.53 |
| v2.1h H100 mean | 90.71 | 77.18 | 67.07 | 9.63 |
| v2.1h A100 A0 | 96.71 | 71.71 | 64.39 | 14.36 |

The 70.48-point mixed-system contrast is dominated by changing evaluation. Holding answers fixed, the Primary−IR1 shifts are +58.71 (old), +81.07 (H100) and +82.35 (A100). Holding the evaluation fixed, H100−old changes sign: +11.77 under Primary (paired question bootstrap 95% interval −1.90 to +26.31), −10.60 under IR1 (−24.28 to +0.60). Symmetric decomposition: +69.89 and +0.58 points, respectively. These are descriptive shifts, not causal shares or proof of equivalence. Neither evaluator is a validated competition proxy.

Across the 64 H100 answer–target pairs, 29 passed both Primary readers and neither IR1 reader; zero showed the reverse; 25 passed both on both systems; six failed both on both; four showed disagreement. In H100 run 2, W14_EXT_01 IR1 credited all four targets and both readers found the claims supported, but neither awarded precision credit. For A0 W16_EXT_03, both Judge3 readers credited all four targets despite placebo being absent from the answer body. W17_EXT_02 is a real improvement from B0.2 to A0 under either rubric. Check both generation and judging.

Caveats: the historical B0.2 exports start 0/20 excerpts with titles vs 62/62 for all v2 exports combined, contrary to Judge3's title-first assumption. Scores are for untouched answers in native adapters. Judge3 historical and new stages lack per-vote attestation of served model identity. IR1 hides the reference during evidence verification, but a reader previously saw it at matching. Eight development questions, not the official suite, reused validation set, or newer v2.1m. No generated answers or throughput tests were run here.

**Decision for this branch:** Preserve both historical metrics. Do not select a new default from higher scores, or resume generator tuning solely to suppress these penalties. Next independent calibration should separate same-result supported extras and identity presentation from missing conditions, arm swaps, follow-up substitution and ungrounded scope. Require discriminating negative controls, preserved positive controls and a new-question replication before changing evaluation; report any metric change separately from pipeline improvements.

Recompute with `python3 -IBS check.py`. Results are per-reader F1 averaged by question; H100 repeats have equal weights within a question. Proposed gate for future version comparisons: one common calibrated reader procedure and an unseen question set. Private evidence report: https://artifacts.internalmeta.com/a/1877264047739554
