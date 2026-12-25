# Clinical governed 25 · locked design

Base 6b5c4c1033c2378a0538d5bef91f7c047e24b73f. The original design assumed
plain P1. The corrected frozen B0 includes relation_completion=true.
Keep it enabled in both arms. Intervene once at write, only when the final
input has no multi-report row. Leave an incoming relationship on B0. No reference,
extra retrieval, upstream relation verdict, added call or change to admission.

**Hypothesis.** Asking Writer to align each requested endpoint and condition
across attributed observations before composing, and giving it sentence-local
result addresses, will increase complete, supported comparisons in the final
export. A two-report comparison can carry the results itself. A three-report
overview must retain its separately attributable atomic evidence. Where the
question or excerpts do not warrant a link, prefer the supported observations.
Keep ten positions and the existing token ceilings.

**Mechanism.** Use projected card and excerpt pairs even without a study map.
Use known identity overlaps as vetoes only. Require distinct reports for
cross-report synthesis and carry selected card paths through unchanged B0
completion and both checks. Structural binding cannot certify a result,
independence or agreement. Local checks assess cited clauses. Whole checks
assess context and the safe remainder. Neither checks completeness.

**Stop criteria.** Block on off-arm byte drift, lost bindings, a bypass of
rejection or fallback, or a changed call budget. Exercise fictional warehouse
cases offline. In a later blinded pair, hold inputs, model settings and all
other stages fixed. Compare final exports by requested endpoint, condition,
attribution and support. Count omitted pairs separately from unsupported
claims and track first loss at draft, completion, local, whole or fallback.
Do not advance without a net increase in complete grounded comparisons, or
with lost supported atomic coverage, new unsupported generalizations,
duplicate trials, tangents, repeated estimates or increased fallback.
Record truncations, usage and elapsed cost. Scripted outputs test plumbing only.

## Implementation and reproduction

For the blinded pair leave upstream settings, endpoints, sampling and
completion untouched. Omit the last key for frozen B0. Add only that key
for treatment. Legacy relation_witnesses, rewrite and evidence variants
remain incompatible with the treatment.

```json
{"full_writer":{"enabled":true,"order":"uses_first","revision":"preserve_explicit","outcome_map":"off","relation_completion":true,"clinical_governed":true}}
```

A multi-report input is conservatively treated as an incoming relationship.
Otherwise the Writer gets the same cards and sources plus eligible U:S
addresses when there is a distinct pair. Known report, registration and
study-name overlaps veto links. No identity match does not prove independence.
Titles, known context-only lines and cards with non-verbatim spans cannot
nominate a side. With no map, methods can still appear in the menu. Writer
must read the evidence and both existing checks remain authoritative.

Each link binds the entire selected card paths, including context. Three
sides also require single-report entries for all three cards in the draft.
In the full_writer event compare clinical_governed.positions, first_draft,
candidate, flags, kept, final_indices and fallback against rendered sentences.
The export groups excerpts by article, so inspect per-sentence spans too.
A safe residual can lose an estimate or a whole requested comparison. Do
not reinstate rejected material or credit fallback as a candidate success.
A missing side in the prose, wrong direction, or a third report mentioned
with only two addresses can require semantic rejection. No lexical rule
decides these. Check cost, constrained decoding and actual behavior in the
future blinded pair.

### Frozen B0 counterexample and invariants

At 1332d89 the two true flags caused conflicting_relation_modes before
write. Disabling completion would also lose a real control behavior.
In the warehouse fixture U4 copies the three-site overview but cites only
Ash. All four cards are single-report. The other three draft positions
are separately attributed results from distinct registered warehouse
tests. B0 offers a binding for the copied overview. A consistent vote
appends only the Elm and Oak result lines, retaining both Ash spans.
Keep, incomplete votes and conflicting directions add nothing.

The candidate now always runs the original offer on the full validated
draft when B0 completion is enabled. With unchanged valid rows, uses,
sources and replies, complete, local and whole requests match B0 byte
for byte, including that offer. With incoming multi-report evidence the
write bytes match too. A newly bound multi-report position makes the
original offer decline the whole draft. Never drop that position to
manufacture a subset offer. Ordinary completion keeps each original
path. Changed drafts can therefore change which completion path runs.
A copied overview elsewhere in a mixed draft gets no special repair.
Malformed bindings fail before completion. Neither fallback nor a
surviving subset certifies complete coverage.

### Offline check on devvm45448

Run this Bash block from the recovery worktree. Python 3.14 and libseccomp
are installed here. Extract only the offline Python dependencies from a
local ZIP application without executing it. The runner checks the two
baseline module hashes, installs seccomp before package imports and uses an
empty tantivy import placeholder because retrieval is out of scope. A
scripted backend supplies hypothetical Writer and verifier replies. The
actual wire, validation, expansion, completion application, admission,
State update and export are exercised. No service, model or evaluator runs.

```bash
(
set -eu
cd /home/qiurui96/MedHarnessRecovery/clinical-governed-25
export GIT_ALLOW_PROTOCOL='' GIT_NO_LAZY_FETCH=1
deps=$(mktemp -d -p . .writer-deps.XXXXXXXX)
cleanup_writer_deps() {
    python3 -I -S -B - "$deps" <<'PY'
import pathlib, shutil, sys
path = pathlib.Path(sys.argv[1])
if path.parent == pathlib.Path(".") and path.name.startswith(".writer-deps."):
    shutil.rmtree(path)
PY
}
trap cleanup_writer_deps EXIT
python3 -I -S -B - "$deps" <<'PY'
import sys, zipfile
with zipfile.ZipFile('/usr/local/bin/bento-watchdog') as z:
    print(z.read('jsonschema.egg-info/PKG-INFO').decode().splitlines()[:3])
    for path in z.namelist():
        if path.split('/')[0] in {'attr','attrs','jsonschema','jsonschema_specifications',
                                'referencing','rpds','typing_extensions.py'}:
            z.extract(path, sys.argv[1])
PY
base=6b5c4c1033c2378a0538d5bef91f7c047e24b73f
mkdir "$deps/pinned"
for name in full_writer relation_witnesses; do
    git show "$base:medharness/$name.py" > "$deps/pinned/$name.py"
done
python3 -I -S -B tests/clinical_governed_cpu.py "$deps"
)
```

Expect 22 tests. FrozenB0Test compares native two-call (no valid input),
three-call (all vetoed locally) and four-call paths with pinned B0.
In the three-report example the overview cites 1, 2 and
3 with all six context and result spans. Its three result sentences cite
one report each. A local veto excludes that position before whole review.
An unsafe remainder restores the pre-Writer answer. An omitted report can
pass both checks with no rejection. The off controls compare raw byte
strings and final exports to the pinned modules, including filtering and
truncation. None of these assertions measures model quality.
