# S23 · Relation review for fixed W2

Research only. Insert once after plain `comparison_completion.apply` and before
`_writer_contract.admit`. No Writer retry, model client, file I/O or state updates.

```python
from medharness import _writer_contract as p
from research.relation_slots26 import adapter

# state.answer still holds the original single-report card inputs.
# payload, aliases, _ = full_writer.project(state)
# uses = [sentence["uses"] for sentence in w1["sentences"]]
args = state, payload, aliases, uses, w2_rows
review = adapter.offer(*args)
sent = review.wire if review else None
value = independent_review(sent) if review else None
out = adapter.validate(*args, sent, value)
checks = p.admit(payload["sources"], out["rows"], payload["question"], native_ask)
```

The caller provides both callbacks. `review` exposes `system`, `data`, `schema` and
the exact `p.wire("local", ...)` bytes for a fresh GPT review (low, seed 0).
Pass the decoded JSON object from that request only. Enforce native transport,
model, finish, duplicate-key and token checks. Pass `None` on failure. Keep the
sent bytes for drift detection. No previous judgments enter either function.

`offer` returns `None` to skip the call. `validate` always returns a dict.
`no_op` returns the input rows and a reason. `proposed` appends only the chosen
missing IDs at one 1-based position. Text, order and original citations stay
fixed. Treat shared input rows as read-only. Always run fresh native static,
Local and Whole checks. Only native admission can decide what survives.

## How proposals work

- Replay native projection and W1 expansion. Use address edges from pre-scope
  `study_map` findings and sanitized `question_links` or `report_links`.
  A slot retains one observation's result and context IDs inside W1. A context
  line can live on another card. Report-wide hints alone cannot attach it.
  Titles, role hints and conflicting context lines cannot become results.
- Rank slots by explicit question links then word overlap with the question.
  Draft observations need no lexical match. Unused results require a native
  link to the question. Each eligible position must cover its original reports
  through original results or linked context and have a possible addition.
  Digit groups absent from its original excerpt text disable that position.
- The reviewer sees the whole draft and selects the exact studies, origins,
  result IDs and six role addresses or abstains. Only selected roles can add
  context. One report contributes at most one side. Shared DOI, PMCID, mapped
  study name or registration blocks pairing. Multiple registrations, duplicate
  maps and excluded publication types suppress a report. No registry is required.

## Limits

One relation, two to eight studies, up to four result lines per side. Supports
shared or opposite directions, descriptive significance contrasts and shared
nonsignificance. Single-arm findings, within-paper comparisons, pooling and
ambiguous independence call for abstention. Independent atomic rows can trigger
review. The reviewer must decline them. Software checks address provenance and
internal consistency. It cannot prove scope, scientific entailment, unreported
overlap or the truth of a confident selection. Missing or conflicting map links
can cost recall. Skip above 64 slots, 64 excerpts or 64,000 serialized data bytes
without truncating evidence. Byte limits do not guarantee token fit.

Run only the invented fixtures from the checkout root with
`python3 -B -S -m unittest -v research.relation_slots26.test_adapter`.

## S23b · Opt-in replay of fixed W1 origins

Use the separate `s23b` module at the same point after plain W2. The original
`adapter.py` and its default behavior are unchanged. Both entry points are pure.
The caller retains the original W1 triple, inputs and exact request bytes.

```python
from medharness import full_writer
from research.relation_slots26 import s23b

# Capture once with the original, pre-Writer state.
native = full_writer.project(state)  # (payload, aliases, excluded)
# Later, after comparison_completion.apply, with the original state still intact
args = state, native, uses, w2_rows
review = s23b.offer(*args)
sent = review.wire if review else None
# The caller supplies the decoded reply from that exact request, or None on failure.
out = s23b.validate(*args, sent, reply)
```

Keep the same transport, duplicate-key, token and fresh admission checks as S23.
The output contract is unchanged. A proposal adds only the missing selected IDs
to one position. It still requires native static, Local and Whole checks. This
module never calls a model, runs admission, reads a file or updates the state.

### Inputs and provenance

- Only `question`, `docs`, `spans`, `events` and the original `answer` are needed.
  Retain the actual ordered pre-scope event prefix and the scope slate required
  by [S22](../writer_lineage26/README.md), including the original graph and
  link events. Preserve event positions. Pass the normalized W1 card lists in
  `uses` and the complete fixed W2 rows. Both entry points recheck the native
  triple, including excluded positions, and the exact W1 expansion.
- On a possible match, `writer_lineage26.project(state, native=native)` replays
  the original text and ordered path. A direct `study_check` needs the actual
  prior pick, batch, graph row and native witness, including any automatically
  attached identity. A direct `report_check` replays the earlier reader proposal
  and context attachment. Missing, repaired, ambiguous or unsupported checks
  cannot supply a new path. S22's native reader import needs its usual index
  dependency. The fictional tests supply an import stub and open no index.
- A replayed slot has a single U card. Its origins are precisely the draft
  positions using that card. The same result on two checked cards stays in two
  different slots. Each preserves its own ordered context. No report-wide
  context or identity edge is added. A dual-role address can serve as a result
  only on its own replayed result path. Conflicting S23 alternatives are removed.
  An ordinary S23 slot can still pair with a replayed one when its unchanged
  path fits one used card unambiguously and its results avoid replayed paths.
  S23b adds no unused or question-only cards.
- Without an eligible checked used card, the module delegates to S23, including
  its exact request or abstention and validation rules. A stale triple or fixed
  binding fails closed. A possible check with unavailable native replay also
  fails closed. S23b accepts no supplied proof. It rebuilds on validation and
  binds the native triple and used proof records in the request's `case` digest.
  Event reasons, verdicts, proposal prose and audit records stay off the wire.
  The digest detects drift. It cannot authenticate consistently fabricated
  upstream inputs or establish that the caller sent the request.
- For audited loading, `s23b.py` uses ordinary absolute imports of
  `research.relation_slots26.adapter`, `research.writer_lineage26` and the
  native modules. The S23 helpers, including `_choices`, `_schema`, `_select`
  and `_valid`, are imported directly. No package initializer or registration
  of the extension itself is needed.

### Review contract and limits

Use the schema returned with **that** request. On the replay path, the reviewer
first accounts for every used card in `coverage`, including cards without a
selectable slot. The validator checks that inventory separately from `complete`
and the S23 side checks. It requires one side for each included card and the
whole ordered result group on each side. Missing, extra, duplicate and unknown
entries fail. A context-only original must contribute a selected role.

| Claim scope | Evidence required |
| --- | --- |
| `all` | Every observation is `required`, with a result pointer. No study exclusions. |
| `scoped` | The literal `restriction` in the target must occur on each included side's cited non-title `matches_scope` source. Each exclusion needs a different population, arms, endpoint, time or analysis, with the conflicting detail quoted from that card. |
| `named` | Each `named_here` study must be explicit in the target and on its selected study line. An `outside_named` exclusion requires its own distinguishing identity quote. A distinctive unexplained word shared by the target and an excluded card vetoes the exclusion. |
| `unclear` | Abstain with empty `restriction`, `coverage` and `sides`, position `none` and all three S23 flags false. |

For each side, copy `identity` from its study source. Registration is optional.
For recruitment, also quote the surrounding explicit recruitment clause from
that same non-title source in `recruitment`. An original population or other
role can supply this if it explicitly distinguishes recruitment. Otherwise leave
`recruitment` empty. Generic assignment, study order and differing numbers are
insufficient. Existing publication, overlap, title, role, direction, statistical
inference, numeric provenance and budget checks still apply.

The inventory and sides are separate checks within one review. They do not
constitute two independent reviewers. There is no sentence template classifier.
The reviewer must judge the actual claim, recruitment, eligibility, direction
and contrary evidence. Incorrect but mutually consistent judgments can pass.
Literal anchors, mixed explicit and implicit names, an unselectable required
card, multiple qualifying observations from one report or a result group that
would need splitting can force abstention. Completeness covers the fixed
used cards only. These tests measure structural behavior on invented reports,
without clinical coverage, physical integration, cost or admission claims.

```bash
umask 077
export CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES='' GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL='' GIT_OPTIONAL_LOCKS=0 HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
python3 -B -S -m unittest -v research.relation_slots26.test_adapter research.relation_slots26.test_s23b research.writer_lineage26.test_lineage
```

To check an isolated loader against this version, hash `review.wire` directly
with SHA-256. With the fictional helpers from `test_s23b`, the request from
`s23b.offer(*fixed(studies()))` is 10,180 bytes and hashes to
`29a1337da99b404813e9a9c0336c2c2fe36f10ba7a95be91edd79653ebb08453`.
The original `test_adapter` fixture `adapter.offer(*native(studies()))` and its
no-proof S23b replay both produce 6,698 bytes and hash to
`97b237f38758f736f08a4cf03a92297ce17a4705c427b705b4dae55f1aa3b26b`.
