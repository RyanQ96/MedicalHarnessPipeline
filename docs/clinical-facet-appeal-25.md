# Independent scope appeal • frozen design and falsifiers

Base `105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d`. Stage: Verification, between
`scope_revision` and `scope_merge`, before Writer. Hypothesis: an appeal that
independently separates the requests and sees the selected finding's own
sources can distinguish a missing parallel comparison from evidence of an
actual scope conflict. Repeating a metadata-only view may reproduce the
same mistaken premise twice. The intersection tests IDs only.

## Single intervention

Only literal boolean true at `scope_synthesis.facet_appeal` selects a new
system message and user data for the existing independent appeal, inside
the existing nonempty challenge branch. Default is off. Use the question
and exactly the originally challenged selected IDs in selection order,
including challenged fills. Keep the same verifier, schema, 1600 output
tokens and call sites. Preserve every earlier request, the two vetoes,
guarded fills, fallback, downstream gates, candidate wording and citations.

For each ID check all applicable subquestions independently. Keep joint
constraints together, including any shared across studies. A finding may
answer one independent part. Absence of another part or a detail, uncertainty,
a null result or disagreement alone cannot demonstrate exclusion. Require
a concrete conflict with every applicable part. Affirmative evidence for a
different population, trial, comparison, endpoint, analysis or time window
still matters even under a familiar acronym. No automatic exceptions.

Use the exact selected pool row and its own ordered spans. Show literal
source text per report, with joined bibliographic year separate from dates
and values in excerpts. Optional identity, registration and methods context
must be traceable to current same-report source lines in the original map.
Treat pointers as locators only. No predicted labels or generated facets as
evidence, inferred name expansion, question-derived identity, estimate search,
prior decision or reason. Distinguish optional report context from original
evidence. Withhold enrichment on stale, mixed, unresolved or unsupported
bindings. Keep ambiguity visible. Bound additional source text, prioritize
intact original evidence, and signal omissions. Never add spans to an answer.
No matching heuristic can establish the semantics of an individual result.

Reconstruct both requests in memory from state ending at revision, existing
pool/nodes and the original facets and sentence limit. Replay the original
selection and challenge membership only. Never run an upstream stage, read
a later decision, require a real reply or write to state.

## Rejection criteria fixed before implementation

Use CPU-only invented reports and scripted transport. Reject the change if:

* Off, absent or non-boolean flags alter the baseline request or merge.
  No-challenge paths, earlier calls, schema, budget, count for the same
  scripted replies, or any other stage differ. Reconstructed requests must
  agree with the actual calls, including order, errors and empty challenges.
* A real `scope_synthesis.finish` cannot carry an explicitly picked, singly
  challenged witness of one independent part to merge under an empty second
  objection. A repeated nonblank veto must still exclude it, including in
  the all-blocked case. Guarded fills must still be withheld. Unrequested
  IDs, blank reasons and errors must retain their original semantics.
* A wrong subgroup or different study sharing an acronym becomes immune to
  a real veto. A mixed report, stale span/map, multiple registrations,
  year, dose, estimate or shared numeric token can supply an invented
  binding. Missing or unsupported context may never become positive proof.
* Changing only prior reasons, unrelated predictions or unselected evidence
  changes treatment text. Any crossed evidence, ungrounded added excerpt,
  change to the selected rows or extra citation fails the control.

Scripted checks demonstrate request content and control flow only. They
cannot establish model decisions, clinical correctness, quality or speed.
No live data, generation, evaluation, services or external dependencies.

## Reproduction for 00 (added after the freeze)

On devvm45448, from the independent worktree, run the following with no
index, client, installed Python packages or local data.

```bash
cd ~/MedHarnessRecovery/clinical-facet-appeal-25
export GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL='' GIT_OPTIONAL_LOCKS=0 CUDA_VISIBLE_DEVICES=''
base=105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d
python3 -ISB tests/clinical_facet_appeal_cpu.py -v
git show "$base":medharness/scope_synthesis.py | python3 -ISB tests/clinical_facet_appeal_cpu.py --check-base
python3 -ISB tests/clinical_facet_appeal_cpu.py --requests
git diff --check "$base" HEAD
```

The 22 tests include a real `finish` with scripted `chat` calls. The second
command checks the digest of the original source before loading it in memory.
It compares 768 parameter combinations including repeats where no appeal
occurs. With fixed replies it checks state apart from event timing, request
count, earlier calls, schemas and token limits. Only the two message bodies
for an enabled appeal may differ. No replies are generated by the model.
The third command prints just the two requests on a synthetic prefix. The
only switch is `cfg["scope_synthesis"]["facet_appeal"] = True` on an already
enabled scope path. Omit it to use the baseline. No config file is needed.

For an in-memory prefix use the original ordered eligible pool, study nodes,
and sentence limit from that pass. The state must contain the question,
docs and spans as of revision. End events at `scope_pool`, `scope_pick`,
`scope_revision` in order. If only the last two events are available, pass
the original `facets=facets` from the same `prepare` tuple. Selection and
nonblank objections determine membership only. No later event is needed.

```python
import json
from medharness.scope_synthesis import reconstruct_appeals

requests = reconstruct_appeals(
    pre_appeal_state, pool, nodes, max_sentences=cfg["focus"]["max_sentences"]
)
if requests is not None:
    for arm, request in requests.items():
        print(arm, request["system"], json.dumps(request["data"], ensure_ascii=False))
        print(request["schema"], request["limit"])
```

`None` means there is no appeal. An inconsistent prefix or mismatched
logged pool raises an error. The helper does no I/O, preparation or model
work. Do not substitute a later state or rerank candidates.

### Limits of interpretation

The candidates keep their exact text. The optional view uses verbatim
sentences checked at their original addresses and keeps report groups
separate. There are at most 12,000 source characters shared equally across
IDs, capped at 3,000 per ID. Whole original lines come first. Missing or
over-budget original evidence is marked incomplete. A joined title and
up to three additional mapped lines of at most 480 characters each are
optional. Unavailable enrichment cannot trigger any automatic decision.

Direct source checks protect against stale joins. Conservative cues for
methods, registration and multiple studies can miss unusual wording or an
implicit mixture. A registration or general method on the same report
does not establish applicability to a particular subgroup. The verifier
still has to judge that link and distinguish separate from shared constraints.
Both vetoes can still repeat the same mistake. Scripted results establish
only the interface and the conditional merge behavior.
