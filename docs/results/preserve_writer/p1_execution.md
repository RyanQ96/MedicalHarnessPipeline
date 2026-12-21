# P1 execution contract

Use scripts.preserve_runner with the separate p1.sha256 code digest and an unused data/p1_writer directory. The precommitted witnesses and evaluation criteria are unchanged. P in this runner denotes P1, revision preserve_explicit. In the earlier tree it denotes preserve_comparisons. Compare the version fields of plan.json, item records, output.json and results.lock before joining cohorts. The original Writer remains the default outside this experiment.

* devB uses dev mode and one first draft. The two edits differ only in the system message. Local and whole calls remain independent.
* devA requires dev mode, --previous and --previous-lock. All original first drafts and control receipts are checked, copied exclusively into the new audit ledger, and replayed in their original slots. Historical P is excluded. Only P.complete, P.local and P.whole can use the sender. O, B0 and B2 must reproduce the old exports and the control outcomes. No second draft is permitted. Never overwrite older assessments. The same slots in a new blind evaluation are separate observations.
* Release mode uses O and the P1 slot. Only this release pair requires a new first draft on the confirmation set. No reference IDs, labels or prior evaluation input enters generation.

Physical spend is the fresh ledger only. Each item lists fresh labels. The logical_with_reuse figure counts all attempts represented in the replay including the original controls once. The full calls map and generation.lock include archived receipts. Verify whole shard or --only by replay with the same arguments and plan SHA. Any runtime exception preserves the partial ledger. There is no retry mode.

CPU tests cover transport invariants, not a guarantee that generated text will comply with the prompt. Use the original offline virtual environment from the upstream protocol. No scheduled operation or push is installed.
