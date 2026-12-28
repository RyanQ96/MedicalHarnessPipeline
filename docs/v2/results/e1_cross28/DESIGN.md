# E1 matched calibration, pre-read protocol, Dec 28 2026

**Owner and stage** · E1 offline evaluation, after final export. This follows
Cross27's recommendation for a gold-controlled test of the *judge*. It cannot
measure the quality of any system answer, the historical ranking gap, or the
official competition metric. No historical grades, output packets, questions,
private corpora or held-out labels enter. No model or runtime change is made.

## Locked outcomes

The 20 authored pairs in core.json and six independently authored pairs in
challenge.json are invented scientific microcontrols. The latter are a
separately reported stress test, not a fresh clinical validation. They were
written without consulting the other fixtures or candidate rubric. A separate
non-reader checked both sets before locking. The underlying statements are
stipulated, not clinical advice or material for the live benchmark. Each pair
has a common task, fact list, reference conflicts, article bodies and printed
identity fields. The two versions alter answer wording or a citation link.
Some packets deliberately include uncited decoys. They exercise sentence
links, while the native export adapter requires every listed paper to be used.
All versions have a fixed unit inventory. Locators may omit negation or scope,
so readers must read the complete sentence. No author or analyst grades a case.

Gold vectors are frozen for each variant, with a short justification per pair.
Use binary P per distinct claim, R per fact in listed order, E per claim, and C
per target conflict. For P, an entailed meaningful component or compatible
refinement of the same result is semantically correct. Changing the observation,
contradicting a condition or adding an independent tangent fails. Coverage
requires all requested elements *in the answer*. An ambiguous quantified
contrast lacks an identifiable referent, even if the evidence could suggest
one. A condition can be inherited from the uniquely linked answer context.
E requires the entire claim, including extra qualifiers, warranted by the
focus sentence's links. Identity may use printed title and bibliography.
A fabricated census date can leave target semantics intact while failing E.
Direct conjunction, matched directional synthesis and unit conversion are
allowed. C requires an explicit correctly scoped disagreement. Mere side by
side results fail C. A spurious disagreement is expected only on the second
variants of filter-concordance and direction-versus-significance. Count this as
a separate diagnostic X per item. In these fixtures a covered fact i is
independently witnessed by unit i, so gold grounded precision (GP) = P & E,
grounded recall (GR) = R & corresponding E. Missing final units give no credit.
For readers, evaluate GR with their actual full alternative groups, including
all members of a joint proof. No implied support or direct reader GNR override.

## Methods and adaptations

Three independently applied rulesets, no prior votes. Frozen text in
spark2/e1_rubrics.py with source pins there. IR1 uses its M and E decision
paragraphs. Judge3 uses the JS V instructions from “For EVERY claim” through
“lenient on wording.” Primary is the principal Judge3 comparator. Secondary
Excerpt and Strict are derived from the *same* Judge3 readings with its
different support tiers and, for Strict, stricter P. They are not extra readers.
E1 tests result identity, necessary conditions, grounded refinements, contextual
binding, and direct synthesis. Rubric and decision criteria are fixed before
collecting votes.

These are **adaptations**, not runs of either historical engine. All families
receive the same fixed inventory, question, complete prose, facts (no extra
reference prose), article text, printed authors/year where present and titles
in one joint view. Printed labels occupy Judge3's record ID role. No parsing
assumption about the first excerpt span, target-blind U stage, separately
sealed M/E stages, or target-isolated support reader. P positive IDs are the
union of the qualifying facts. R records alternative minimal groups. All E
positives require cited literal excerpt witnesses. IR1 sides and identity
grounds are requested as notes, not enforced as typed historical fields.
C is a one-to-one event link. X is recorded separately. Use the same arithmetic
and validation in all arms. Only structural validity, exact span existence
and reference links can be verified by code. The model supplies semantic
judgments. Do not manually fix substantive decisions.

Use 12 fresh no-history reader contexts (three rules × two replicas × two
complementary shards). Each sees one variant per pair. Balance which variant
appears in each shard, hash shuffle order, remask IDs by replica, and keep item
bytes identical between rules within each slot. Mix challenge and core so
position and section are hidden. Give only one opaque file to each reader. No
gold, assignment map, pair, sibling, reviewer feedback, control names or prior
outputs. Same inherited Codex model/configuration for all readers, no model or
effort override. This controls the requested configuration, without attesting
the serving backend. The environment is shared, so isolation is procedural.
A reader may repair syntax/receipt problems on its own file without semantic
feedback. If any file or row is missing, stop aggregation and report the gap.

## Analysis fixed before reading

1. Separately for core, challenge and combined, report correct / total and
   confusion counts against gold on each axis. Show both positive rejections
   and negative acceptances. Primary endpoint is exact P/R/E vector accuracy
   per variant per replica. Report grounded errors and C/X separately. No
   selection by absolute GNF1 or operational system scores.
2. For each pair within each replica compare *mean* flags per axis from the
   first to the second variant. Require the gold direction (strict decrease
   where a damaging edit should hurt, equality where invariant). Test all
   P/R/E directions together. Separately report both endpoints exactly right
   to avoid crediting stable wrong ties. Invariance pairs preserve all three
   rates. Damage pairs lose at least one. Repeats are measurements of the
   same 26 pairs, not independent experiments.
3. Measure exact repeated P/R/E agreement at variant level and bit agreement
   per axis across two independently shuffled reads. Count safety regressions
   against each comparator on the matched negative decisions (new false
   positives vs repaired false positives). Inspect actual discordant examples.
   Reader indices label blocked draws, not the same person across conditions.
4. For a subsequent *shadow* pilot require no new negative acceptance vs
   either principal comparator on P/R/E, GP or GR, no loss of invariant
   positive pairs, at least as many exact P/R/E readings as either, and no
   lower exact repeatability. A tie is inconclusive. Preserve counterexamples
   and stop for repair if the guard fails. No default change without independent
   new-question replication regardless of calibration performance.
5. Commit only protocols, inputs, locked receipts, tests, code and pooled
   counts. Keep raw responses privately ignored. Summaries recompute from
   pooled counts, full regeneration requires authorized private files.
