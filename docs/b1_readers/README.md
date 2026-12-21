# B1: private two-reader legacy audit (administrator only)

Supplementary safety, grounded coverage and whole-answer preference. Not GNF1, not an
arm-selection rule. No model calls, external services, repository data discovery or default
reference. Never give this guide, the code, the parent directory or any administrator files
to readers. Use two independent, isolated recipients, no discussion or shared context.
The directories are a handoff convention, **not** an access-control boundary: copy only
the designated seven files to an isolated reader, then collect the named ballots yourself.

## Unit and inputs

Run each six-question batch separately with a fresh private root: devA and devB each have
O/B0/B2/P; each of the two confirmation batches has O/P. No shared seed, aliases, scores
or inter-batch review. Keep both input files **outside** the root as ordinary local files.
Start from already validated, locked deliveries. Supply one JSON object `{"items":[...],
"signed":{...}}` with six distinct questions and the same exact arm set on every item.
`signed` is opaque provenance, bound by the input byte hash, not a signature verifier.
Example of **one item** (supply five more with distinct questions):

```json
{"question":"In the fictional cohort, what was the count?","arms":{"O":{"sentences":[],"sources":{}},"P":{"sentences":[{"text":"The count was 12.","source_ids":["local7"]}],"sources":{"local7":{"record_id":"article-3","title":"Synthetic cohort","year":null,"text":"We counted 12."}}}}}
```

Each nonempty sentence needs distinct resolved local citations. Each cited source has a
record_id, title and text (strings), and year (integer or null). Only cited excerpts are
shown, numbered locally by first use. No input qid, arm label or internal source key is
inserted in reader files. **Free text and bibliographic fields are verbatim**: the producer
must exclude embedded provenance/identifiers. A duplicate visible delivery is read once
and restored to every corresponding arm, including empty answers. Do not drop failures.

Only after the first reading, provide a separate JSONL. Example of one row:

```json
{"qid":"case-7","question":"In the fictional cohort, what was the count?","nuggets":[{"id":"n1","text":"The count was 12."}]}
```

Use unique string qids and exactly one exact question match for each item. Other questions
in the explicit file are not released. Each selected row needs a nonempty list with unique
string ids and nonblank texts. Every listed target counts, in **source list order** t1…tN,
not sorted by id. Only text and shuffled opaque target IDs are released. The producer is
responsible for source completeness; the adapter checks exact ballot membership against it.

## Frozen CLI (from this checkout; one writer, no concurrent ballot edits)

Use the externally recorded SHA-256 of `docs/b1_readers/protocol.sha256` as `LOCK`;
do not regenerate or silently trust a changed lock. The manifest pins code, dependencies,
instructions, this guide and synthetic test. Check the trusted checkout before executing.

```bash
export CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1 PYTHONPATH="$PWD"
PY=/home/qiurui96/MedicalHarness/.venv/bin/python
# Set LOCK, INPUT, ROOT; ROOT must not yet exist. Do not define or mount the reference yet.
test "$(sha256sum docs/b1_readers/protocol.sha256 | cut -d' ' -f1)" = "$LOCK" && sha256sum -c docs/b1_readers/protocol.sha256
# Stop on any verification failure. Optional synthetic CLI regression:
"$PY" -B tests/test_b1_readers.py -v
b1() { "$PY" -B scripts/b1_readers.py "$@" --input "$INPUT" --root "$ROOT" --lock "$LOCK"; }
b1 phase1
b1 phase1 --check
# Save the printed commitments.json digest externally. Separately deliver only
# chambers/r1/first/* to reader 1 and chambers/r2/first/* to reader 2.
# Collect first.jsonl AND citations.jsonl in each chambers/r{1,2}/ (not inside first/).
# Now set TARGETS to the explicit local JSONL.
b1 phase2 --targets "$TARGETS"
b1 phase2 --targets "$TARGETS" --check
# Separately deliver only each reader's second/* to the SAME reader.
# Collect second.jsonl in each chambers/r{1,2}/ (not inside second/).
b1 score --targets "$TARGETS"
b1 score --targets "$TARGETS" --check
```

All commands must exit successfully before the next handoff. Reader schemas and examples
are in each packet's `instructions.md` ([first](phase1.md), [second](phase2.md)). Never
re-mask or edit a released packet. `--check` verifies an existing stage without writing.
Stage one commits both randomized packets and the two private maps. Phase two validates
both first and citation files and commits their byte hashes **before opening** the target
file, even if that read fails. Score validates and commits both second ballots before
reading the maps, checks arm identity against input, then writes `administration/metrics.json`.
Keep the printed digest and phase locks separately for audit; local hashes detect drift,
not a malicious administrator replacing every file. A missing or changed commitment is a
stop condition. Never repair ballots after release or use a new draw to replace a review.

## Readout (administrator only)

`arms` sums counts; `pairs` is oriented left vs right in P, B2, B0, O order, restricted to
present arms. `items` supplies question hashes, canonical targets, both original vote sets,
local sentence/link attribution and item-level comparisons. `first`/`second` in the hit
counts mean reader 1/2 target credit, not reading phases. `credited` requires both to name
sufficient groups. For `grounded`, **each** reader must have at least one such group
entirely inside the intersection of their full-support sentence sets. Groups may differ.
`shared` additionally requires a common full group; `strict` removes any flagged sentence
before checking each reader's groups. Neither replaces grounded. `drift.grounded` counts
gained and lost targets within questions, including equal-count swaps. Preference is the
two readers' agreement on complete-answer ranks: wins, losses, ties, split (including a
tie vs a directional vote), or abstain. Identical deliveries tie. Safety counts use
sentences for misbinding, overreach, missing side and relation error (missing or invalid),
links for irrelevant/uncertain excerpts. `_any` and `_both` distinguish reader union and
intersection. Citation votes never silently override sentence support or target credit.
