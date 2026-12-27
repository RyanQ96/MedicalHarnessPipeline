# S59 · Per-result coverage through Study Map

`result_coverage.project(events, spans)` projects one ordered State history into
a detached JSON-safe dict. It uses the standard library, reads no files, makes
no calls and changes no inputs. It does not invoke or change the Writer. 00
owns sanitization, verification of the supplied history, run pairing and any
application beyond fictional fixtures.

```python
from research.observation_store26.result_coverage import project

spans = {"A1": {"id": "A1", "key": "A", "view": "abstract"}}
events = [
    {"stage": "report_read", "key": "A", "sources": ["A1"]},
    {"stage": "study_map", "key": "A", "sources": ["A1"], "edges": {},
     "findings": [{"result": ["A1"], "context": []}]},
    {"stage": "study_pick", "selected": []},
]
audit = project(events, spans)
assert audit["ok"] and audit["options"]["P1R1"]["selected"] is False
assert "scope_pool" in audit["missing"]
```

## Input to retain

Use plain JSON types. `events` is a list in original order. Each dict needs
`stage`. Replace irrelevant events with `{"stage":"skip"}` to preserve indexes,
especially for L repairs. Unrecognized stages are ignored. Remove usage, model
replies, reasons, question, document contents and other irrelevant fields.
Preserve failures via `error` as a boolean (also accepts the native string or
null, omitted means no error). Keep `accepted`, `repair`, `submitted` and
`fallback` as actual booleans. Only the event numbers of errors leave the
projection, with an additional error bit on checks.

`spans` is the State dict keyed by unique anonymized address. Each value needs
matching `id`, report `key`, and `view` in `title`, `abstract`, `fulltext`.
Native `key#t` and `key#aN` addresses must agree with key and view. IDs are
nonempty ASCII letters, digits or characters from `_#.:/-`. Use stable opaque
IDs, never prose or identifying material. Every referenced address must exist.
All ID lists below are ordered, duplicate-free lists. A row is
`{"spans": [sid, ...]}` with a nonempty path. Rows and map findings may also
carry `text` as a consistent nonblank opaque equality token for the original
string. Replace equal strings identically and different strings distinctly
within a run, without normalization. Omitting all such tokens is supported
and leaves downstream result roles unresolved. Tokens are never returned.

| Stage in native order | Structural fields |
| --- | --- |
| `result_memory` (may repeat) | `key`, nonempty `sources`, `results` list of objects with `span` and optionally the same `key`. Repeated observations on one span are allowed. |
| `report_read` | `key`, nonempty `sources`. Keep all reads including supplements, errors and the late batch. |
| `report_check` | Immediately within its read, `key`, nonempty `result_ids`, `candidate` row, `accepted`. Optional `context_ids` must equal the remaining path. Optional `flags` list may use opaque placeholders. |
| `study_map` | One per read, in read order with identical `key`, `sources`, and a `findings` list, even when empty. Each finding needs nonempty `result` and disjoint `context` (possibly empty). Optional node `edges` and finding `bindings` map role names to address lists. |
| `study_pick` | `selected` in original order, including an empty list. Native selection omits the event when there are no options. |
| `study_check` | Same check fields as above plus `candidate_id`, `repair`. Keep every failure and success. |
| `study_repair` | If retained, `key`, `candidate_id`, `submitted` before any corresponding repair check. |
| `scope_selection` | `papers` in full order. Retain this boundary even when the initial map has no proposals. Late reads, checks, maps, pick and checks follow. |
| `scope_review`, `scope_pick`, `scope_revision`, `scope_appeal` | Keep stage and error only when available. Review precedes the pool. Pick, revision and appeal follow it. |
| `scope_pool` | Complete ordered `new_reports` including old papers and skipped slots, `candidates` mapping C IDs (C1, C2, …) to rows, and `eligible` C IDs. |
| `scope_merge` | `selected` C IDs, `fallback`, actual `answer` rows. Normal order is selected rows then at most one comparison row, optionally logged separately as `relation`. A fallback has empty selection and may retain rows. |
| `full_writer` | Summary with `original`, `candidate`, `admitted` row lists and `fallback`. Keep `first_draft` rows and 1-based `final_indices` when present. Per-call events are unnecessary. |

## Timeline and invariants

* Following `study_binding.bind`, P uses **1-based node and finding**
  positions in the initial map batch before its pick. Empty and failed nodes
  occupy positions. Later maps cannot shift P. Without `scope_selection`,
  the first pick is taken as P and a subsequent read or second pick starts
  the late batch. Supply the boundary for U-only histories. The slate must
  agree with `scope_pool.new_reports` when both are supplied.
* Following `scope_synthesis.prepare`, prior means read before the late
  batch. Represented means at least one accepted report or study check by
  the instant before U, including initial repairs and fresh report checks.
  U uses **0-based indexes into the full slate and node findings**. A
  mapped paper is offered if new **or** unrepresented. An old represented
  paper is suppressed even if its other findings have never been checked.
  A skipped slot has no map. U acceptances cannot change this snapshot.
* First study checks must follow the original selected IDs in order and
  match the node key, ordered results, original context prefix and any
  comparable text tokens. A check path starts with its own result IDs.
  Everything after that is attached context, including automatically
  appended lines. Repairs may narrow or reorder the original result set and
  change context within the same window. They require a failed, error-free
  parent. `L<i>` refers to the report check at original **zero-based** event
  index i. P repairs keep the original alias. No U repairs occur in this
  layout. An accepted check cannot have errors or nonempty flags. A rejected
  reader proposal may contain a title as a proposed result.
* Node hints (`identity`, `population`, `intervention`, `comparator`,
  `conditions`) stay separate from result/context paths. When both are
  supplied, bindings must match the node edges on the finding's own path.
  Missing edges differ from an explicitly empty map. No role upgrades a
  cited address to a result.

## Reading the output

On success `ok` is true. All event references and answer positions are
**1-based**. Numeric object keys are decimal strings. `stages` indexes
observed events. Inspect `missing` and `errors` before comparing anything.
A valid prefix may be incomplete. A missing pick with options is marked
`P_pick` or `U_pick`. A pick error leaves selection unknown. A selected
option without a check at the end of a prefix has no `first` and reports
missing `study_check`. A check with `accepted=false` is an observed failure.
A stage with no events has no entry in `stages`. Some stages are conditional.

* `reports[key]` records read/map positions, window, prior status,
  `roles_logged`, optional edges and finding IDs. Slate entries also have
  `slot`, `accepted_before_u` event numbers and `suppressed`. `new_reports`
  and `represented` record the U snapshot. `memory` indexes extraction
  windows. Failed extractions contribute no observations.
* `addresses[sid]` exists for each observed memory result, mapped result
  or proposed check result. `memory` repeats event numbers for multiple
  observations. `mapped` and `suppressed` reference `findings[M<event>R<j>]`
  with 1-based j. `reported`, `checks`, `report_accepted` and `study_accepted`
  reference individual `checks` by event. Only that check's result IDs
  receive these links. `P` and `U` reference `options`, each with one finding
  ID, optional `selected` bit and optional `first` check. `picks` preserves
  selection order. `repairs` indexes attempts and rechecks by alias.
  Follow these links for complete result lists, context and bindings.
  Two outcomes sharing one address can have different checks and paths.
* `paths` indexes `pool` and `eligible` by C ID, then `retained`, `original`,
  `first_draft`, `candidate`, `delivered` by position. Each row contains
  ordered `spans`. `path_checks` lists accepted checks matching the entire
  ordered path, including context. `row_checks` additionally requires equal
  supplied text tokens. Only a nonempty unanimous row split sets
  `roles_known` and exposes `result` and `context`. An address's `occurs`
  gives exact membership by stage, including context. `as_result` restricts
  this to resolved result roles. No substring, set overlap, paper identity
  or position alone establishes support.
* `eligible`, `selected`, `scope_fallback`, `writer_fallback` and optional
  `final_indices` preserve decisions. Retained means the actual merge answer.
  Writer original can differ after reconsideration. Delivered means original
  on fallback and admitted otherwise. Admission must follow candidate order,
  using final indices if supplied. The native empty candidate initializer is
  marked missing. An absent first draft stays unavailable.
* `counts` gives address, finding, check and accepted-check totals plus
  distinct address occurrences per observed downstream stage. `changes`
  lists `lost` and `added` address IDs under the destination stage for
  adjacent observed stages in the order above. No delta bridges a missing
  stage. These are citation changes, including fallback and context. For
  example, an eligible address absent at merge might have been vetoed or
  simply unselected. The sanitized history cannot identify the reason.

Malformed input returns only `{"ok":false,"code":...,"event":n}` with a
fixed code and the detection position (0 for input). Check `map_order`
or `map_window` against all reader windows, `unknown_selection` and
`check_selection_order` against the unsorted slate and pick, `alias_result`
or `check_path` against the original proposal, and `repair_parent` against
the unfiltered event indexes. `missing_u_slate` needs the pool to authenticate
a late pick. `missing_check_before_pool` or `missing_map_before_pool` needs
the omitted history. `suffix_order` or `late_batch` can indicate multiple
runs or an unsupported policy. `merge_selection`, `writer_delivery` and
`admission_path` require the actual summary rows and fallback bits. Never
treat a closed failure as an empty run.

## V1 and comparisons across prefixes

V1 conditions the mapping pass on the question. The event layout alone
cannot identify that configuration or distinguish it from a document-only
map. Later local wording and registration hints can change the paths or
roles. Optional registration carry can change a Writer path after the first
draft. S59 uses each run's recorded paths throughout. Unlike a V1 map-only
inventory or a report-level representation count, this view tracks late
options, failed and repaired checks, scope and delivery independently.

Run once per actual control. Join only on stable (report key, address) pairs
within the same input, inspect the contributing proposals and compare observed
windows before calling a difference a loss. P, U, C, event and position IDs are
local to a run. An address absent from the result universe may never have been
read. A shared line does not prove the same outcome was retained. No evidence
text, verification, question relevance, causal attribution, truth, export
validation or score is reconstructed. Layouts with additional policy checks
after the pool, repeated passes or multiple Writer summaries are unsupported.

## Offline tests from checkout root

```bash
umask 077
export CUDA_VISIBLE_DEVICES='' HIP_VISIBLE_DEVICES='' ROCR_VISIBLE_DEVICES=''
export GIT_OPTIONAL_LOCKS=0 GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL=''
export HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
python3 -IBS -c 'import os, sys, unittest; sys.path.insert(0, os.getcwd()); unittest.main(module=None)' -v research.observation_store26.test_result_coverage
```
