# S38 | Source-first result neighborhoods

`result_neighborhood.project(state, candidates, eligible, selected, retained, recites)`
is an opt-in projection for the first native Writer request (W1). It returns
`(data, aliases, excluded, companions, repairs, audit)`. Use only `data` as
the Writer payload. Keep the other five values with the coordinator.

## What changes

If any neighborhoods qualify, `data.result_neighborhoods` contains one
`guide` and an ordered `rows` array. Each row names an existing S alias in
`result_source_id`. Each path names one `card` and splits its entire ordered
`source_ids` into `result_source_ids` and `context_source_ids`. The original
source excerpts remain in `data.sources`. The index contains no estimates,
claims, new citations or proposed sentences.

The private audit has one entry per row in the same order. It records
`result_source_id`, the original `sid`, and the original candidate IDs in
`cids`, aligned with the row's paths. No audit is serialized into W1.
With no qualifying rows, the new field is absent, the audit is empty and
the original S37 request bytes are unchanged. Otherwise, removing just this
field restores those bytes. The projection leaves the system, schema, cards,
aliases, source menu, citation expansion, answer and fallback untouched.

## How a row qualifies

1. Start with S37. Replay S36 on the same inputs to check the final aliases,
   exclusions and companion audit, including any source renumbering. Match
   retained singles by exact text and ordered original addresses. Check S37's
   replacements on the detached replay and exclude those U slots. Bind each
   validated companion to its own candidate. Mapping or path corruption raises
   `ValueError` before a view is returned.
2. Use `scope_records._roles` on each eligible card's own original finding.
   A missing, ambiguous, rejected or modified check supplies no path. Mixed
   findings, other visible extras, graph nominations and matching excerpt text
   supply no authority. An unselected candidate can participate only through
   an actual S36 companion with its own certified prefix.
3. Visit cards in Writer order and each result prefix in its original order.
   Group by exact original result SID. Keep a group only if at least two
   cards have different ordered source paths. Include all its certified
   paths in U order. A context occurrence never joins that SID's group.
   If a card has two result IDs, their neighborhoods remain independent.

## Limits and checks

An excerpt can report multiple populations, times, endpoints or paired
estimates. Shared addresses establish no equivalence or independence. The
guide asks the Writer to check the original observations and their conditions
using the selected paths. It cannot enforce interpretation, infer missing
links or establish agreement or differences. Replaying S36 costs an extra
local projection, and qualifying rows add prompt text.

The synthetic tests use invented glider and boat reports. They compare W1
bytes, exercise simultaneous S36 additions and S37 repairs, corrupt mappings,
and check that mutating a view cannot change its inputs or another row.
They measure neither clinical quality nor model behavior.
