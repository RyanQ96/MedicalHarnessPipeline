# Guarded position in plain P1

Frozen before implementation on `105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d`.

**Hypothesis.** A checked result can vanish at static admission after Writer
or completion expands a condition without carrying its definition. If the
only difference from a checked core is an exact expansion of a term already
in its result, attaching just the selected definition should let both
verifiers assess that same sentence in place. A synthetic positive must
reach export after two positive votes. A changed result, scope mismatch,
unresolved join or verifier veto reaching the exported Writer position
falsifies the design. No estimate of opportunity frequency or quality.

**One intervention.** Enable only with `full_writer.guarded_position = true`
in enabled uses_first / preserve_explicit / relation_completion=true /
outcome_map=off. After normal address collapse and completion, before
unchanged admission, consider one isolated unlocated_number, one normalized
card, one missing number, one definition, one position per answer. No
relation offer, new call, prompt edit, reordering, retry or prose change.
Keep first draft and uses historical. Record trigger, original path,
decision and added source separately from final admission.

* Limit to two selected cards for that report with clean pre-pool atomic
  checks and distinct result lines. Reconstruct their abstract addresses
  from the stored document. Require one mapped, literally anchored named
  and registered study. Demand the same exact study reference in the
  original result and definition. Reject ambiguous aliases, role conflicts,
  pooled or subgroup/post hoc scope and competing definitions.
* Require a full condition-only sentence in the second card's context,
  also mapped as population or timing. Accept only an explicit age bound
  on the same eligible population or the exact time of a named visit.
  Match the literal expansion at that term in the checked core. Keep
  operator, units and all other text intact. Require result numbers on
  the original result line. No inferred applicability from a shared
  number, article, question, study label alone or nearby observation.
* Append the one existing S address. Never append the donor result or
  synthesize an excerpt. Rerun grounding and static checks. Abstain on
  missing proof, extra edits, malformed or oversized input. No fallback
  to a weaker join. Native Local and Whole ballots, index checks, residual
  safety and pre-Writer fallback remain authoritative.

**Controls.** Use fictional warehouse States and scripted replies through
deliver and render on CPU. Compare actual pinned requests and export bytes
for off and nontriggers, including invalid paths and verifier failures.
Inspect both verifier payloads, positions after filtering and exact exported
excerpts. Challenge repeated numbers across studies, conflicting identities,
conditions, inequalities, time, analysis, outcomes and votes. The older
evidence_rebind requires an intact same-result superset and a second ballot
sequence. It cannot import this different-result card safely. This proposal
does not change that experiment or any other trial. Lexical coverage is
deliberately narrow. Accepted upstream roles and both semantic checks can
still be wrong. Adding a case can change other downstream votes.

## Implementation and offline handoff to 00

Use only in the independent worktree. All shipped configurations stay
unchanged. The opt-in settings for the existing Writer are

```toml
[full_writer]
enabled = true
order = "uses_first"
revision = "preserve_explicit"
relation_completion = true
outcome_map = "off"
guarded_position = true
```

The position guard runs after completion, including normal duplicate
collapse in the first draft. It skips a relation offer and requires a
single static failure across the answer. The normal ten-position limit
still applies. Additional abstention limits are 32 cards, 2,048 State
events, 800 characters per completed sentence and 20,000 characters for
the report title plus newline plus abstract. There is no search outside
selected cards for a usable excerpt. The stored report and pre-pool
history can invalidate the join.

This is intentionally a small subset. Both selected paths must cite the
same mapped abstract registration line linking a literal uppercase name
to one NCT or ISRCTN identifier. The original path consists of one result
and that anchor. The other consists of a different result, that anchor
and one mapped definition. Revalidate addresses, accepted result/context
splits and prior reads. Require the original card to reproduce its result
line. Both that line and the definition begin with the same explicit
“In the NAME trial,” or “In the NAME study,” attribution. The first draft
must equal the original core or the expanded sentence.

For example, a fictional result ends in “7% of eligible workers.” A
separate method says “In the ASH trial, eligible workers were aged above
50 years.” Only the exact expansion to “7% of eligible workers aged above
50 years.” qualifies. A named visit can likewise carry its explicit
parenthesized time. The program checks this correspondence without
editing the prose. A paraphrase, implicit population, unstated visit,
other registration format, extra context, title-only identity, changed
inequality, mixed method/result sentence or unknown provenance abstains.
This strict grammar may have very few live opportunities.

Read `full_writer.guarded_position` for the trigger, original position,
path, abstention reason or proposed source and check events. A proposal
can still fail. Inspect `flags`, `kept`, `final_indices`, `status`,
`fallback` and the actual render. A failed ballot can restore the whole
pre-Writer answer, which may independently contain the other card.
Omit the flag or set it false to restore baseline behavior.

### Reproduce on devvm45448

From the worktree root, with local Git objects only, run

```bash
GIT_ALLOW_PROTOCOL='' GIT_NO_LAZY_FETCH=1 git show 105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d:medharness/full_writer.py |
  python3 -I -S -B tests/clinical_guarded_position_cpu.py
```

The standalone test adapts the isolation setup from `aa69973`. It verifies
the pinned module digest, blocks sockets and child processes via seccomp,
hides accelerators, leaves the retrieval import empty and extracts installed
dependencies temporarily inside the worktree. Fictional warehouse examples
exercise actual span reconstruction, study graphs and checks, Writer wire,
completion, admission, State update, render and export audit. Model responses
are scripted. No reference data, service, live model or benchmark is involved.

All 14 tests passed locally. The pinned positive control dropped position 2
before Local and exported positions 1 and 3. With the flag and positive
votes, Local saw 3, 2, 1 and Whole saw 1, 2, 3. The new citation kept the
result and registration and added only the definition. Either veto removed
position 2. Invalid ballots and unsafe residuals retained native fallback.
Disabled, missing-flag and nontrigger controls matched pinned request and
export bytes, including a real relation offer with a scripted keep decision.
A negative test initially exposed a substring match inside “ineligible”.
The guard now requires a separate term ending at punctuation. Repeated
numbers, competing conditions, mismatched outcomes and post hoc scope remain
negative controls. This establishes control flow only. It cannot establish
clinical applicability, model judgment, net quality or throughput.
