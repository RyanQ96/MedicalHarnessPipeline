# Common-inventory scorer for a later paired pilot

This is an offline reader workflow. No model is invoked by the scorer. Use only
new, authorized, frozen exports and explicit matching reference JSONL. Keep all
pilot material private and separate from this calibration. Use a fresh directory
per system and family. Pair systems on the exact same question set and reference
file, keep twins in different sessions and hide system/rubric names, mapping,
other outputs and all prior judgments. Capture the environment, reader model,
export/reference digests and assignments before review.

From the repository root, with Python 3.11+ and a private output directory:

```sh
umask 077
python3 -BS -m spark2.e1 inventory --answers "$ANSWERS" --out "$SHEET"
# Have an independent target-blind inventor fill the sheet, then freeze it.
LOCK=$(python3 -BS -m spark2.e1 prepare --answers "$ANSWERS" --gold "$GOLD" \
  --inventory "$SHEET" --title-first --rubric e1 --out "$RUN")
# Preserve LOCK separately. Two fresh readers each get ONLY their own rN.txt.
# Have each save one JSON object per line as rN.jsonl, following the packet.
python3 -BS -m spark2.e1 check --packet "$RUN/r1.txt" --votes "$RUN/r1.jsonl"
python3 -BS -m spark2.e1 check --packet "$RUN/r2.txt" --votes "$RUN/r2.jsonl"
python3 -BS -m spark2.e1 score --run "$RUN" --lock "$LOCK" > "$SUMMARY"
```

* The inventory sheet contains only the question and ordered sentences per ID.
  Supply `units` as `[[1,"unique exact focus"],[2,"another focus"]]` in
  sentence order. Use one focus per distinct predicate with its conditions
  resolved from answer prose. Include tangents, interpretations and explicit
  conflicts. Keep the estimate, linked uncertainty, design and population
  together. Split different studies, outcomes, strata and time points.
  Focuses are pointers. Never strip qualifiers or negation from the assertion.
  Mark each remaining sentence in `skips` as `[number,reason]` only for a
  nonclaim or an exact semantic repeat. Use the earliest occurrence for a
  repeat. The scorer checks locations and completeness, not the inventor's
  semantics. Shared inventory deliberately removes decomposition differences.
  Support is local to the focus sentence even when prose binds earlier terms.
* Set `--title-first` only for batches where each excerpt starts with the
  paper title followed by the literal separator ` ... `. Use `--body-only`
  only for exports known to contain no title pieces. Split mixed batches by
  documented provenance before review. The native adapter requires a numbered
  bibliography, matching IDs and inline citations, at least one unit and
  reference fact, all references used, and exactly matched answer and gold
  IDs. It rejects unsupported layouts. Facts use nugget text and key elements.
  Neither official answer files nor hidden trace metadata enter evaluation.
* Repeat prepare with `--rubric ir1` or `--rubric judge3` using the same
  immutable files and fresh readers. Compare manifest input hashes and
  question keys before contrasting results. Each `score` reports per-reader
  counts and fractions, question means, disagreement counts, F1 spread and
  question macro means. `SNP` and `SNR` are semantic. `E` is the supported
  fraction of all units. `GNP` requires P and E. `GNR` requires at least one
  complete supported R proof. Compute GNF1 within reader and question first.
  Conflict counts remain separate, without an invented competition weight.
* Submit both readings even in disagreement. Reject missing/malformed data,
  duplicate IDs, stale inventories, empty or redundant proof groups, cross-
  sentence or nonliteral witnesses and modified packets.
  The lock binds inputs and packet bytes. Vote hashes are reproducibility
  receipts, not attestations of model identity or session independence.
  `check` validates syntax and links, never gives accuracy feedback. Only
  the assigned reader may correct formatting before submission.

### Optional paired comparison

For paired pilots, have each assigned reader seal their own files **before**
handoff, retaining the printed digest with the assignment. This is a
prospective safeguard added after calibration. The base scorer verifies
inputs and returns vote hashes. By itself it cannot detect an IR1/E1 response
swap on the same item IDs. The paired tool additionally checks the original
packet plus vote binding. This detects accidental file mix-ups after sealing
but cannot attest which reader created a response or detect a pre-seal swap.

```sh
# Run in each reader's own context, replacing r1 with r2 for the second.
python3 -BS -m scripts.e1_pair seal --packet "$RUN/r1.txt" \
  --votes "$RUN/r1.jsonl" --out "$RUN/r1.seal"
```

After both runs have complete votes and receipts, run the comparison.
It checks the two manifests, packets and receipts. Use `evaluation` to compare **different
rules on identical exports and inventories**, or `generation` for one fixed
rule on two exports. Both require the same questions, gold digest and title
policy. The two pilot arms should be prepared from identically ordered files.
All metrics are fractions. The output reports each question and the mean
right-minus-left delta. This helper does not elect a rubric.

```sh
python3 -BS -m scripts.e1_pair evaluation \
  --left "$LEFT" --left-lock "$LEFT_LOCK" \
  --right "$RIGHT" --right-lock "$RIGHT_LOCK"
```
