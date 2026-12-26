# S42 · Result-level identity proposals

`result_identity.propose(node, spans, result_ids, context_ids, text)` is a pure,
standard-library helper for one fallible Study Map finding. It returns a fresh
JSON-safe list containing zero or one edge. An empty list means abstention.

## Inputs and addresses

- `node["key"]` identifies one report. Only its ordered `node["sources"]` list
  defines the search space. The question, report metadata, graph name, role
  hints, registrations and other findings play no part in matching.
- `spans` is the existing physical SID to span dictionary. Every source must
  resolve, including unused lines. Each span needs a matching `id` and `key`,
  nonblank original `text`, and a `view` of `abstract`, `fulltext` or `title`.
  Keys and SIDs are nonempty printable strings without whitespace. For native
  `key#t` and `key#aN` addresses the report and view must also match the SID.
  Other IDs are opaque. The helper cannot authenticate a consistently relabeled index.
- Sources, results and context must each be lists of distinct SIDs. Results
  must be nonempty and disjoint from context. Both lists must be contained in
  sources. A bad address invalidates the whole request. There is no positional
  lookup, partial recovery or search of other entries in `spans`.
- `text` is the original nonblank finding string. No claim SID is supplied.

## Reading an edge

For the fictional claim “Copper Lantern Study counted stars.” and result
“CLS counted stars.”, a separate line “Copper Lantern Study (CLS) counted
91 folds.” can supply an identity proposal. Its count stays out of the edge.

```json
{
  "kind": "identity_proposal_only",
  "key": "paper",
  "claim_name": {"sid": null, "start": 0, "end": 20, "text": "Copper Lantern Study"},
  "result_alias": {"sid": "r", "start": 0, "end": 3, "text": "CLS"},
  "definition": {
    "role": "additional",
    "name": {"sid": "d", "start": 0, "end": 20, "text": "Copper Lantern Study"},
    "alias": {"sid": "d", "start": 22, "end": 25, "text": "CLS"}
  }
}
```

Each fragment satisfies `original[start:end] == text` using zero-based,
half-open Python Unicode string indices. The claim uses the input string
and a null SID. All other fragments use `spans[sid]["text"]`.
`definition.role` gives the original membership of the definition SID,
one of `result`, `context` or `additional`. Even when the definition and
result share a line, the proposal addresses identity alone. No source is
attached, finding rewritten, direction inferred or verification performed.

## Matching and tradeoffs

1. Read explicit `Long Name (SHORT)` and `SHORT (Long Name)` pairs within
   single indexed lines. Require a unique pair in both directions. Even a
   repeated definition or a competing non-study expansion can veto a match.
   Indexed titles can veto through collisions. They can never supply a
   result or establish a definition.
2. Require a multiword, title-like study name with a study, trial, cohort,
   substudy or extension cue. Some leading and trailing study cues are
   supported. Match the name literally in the claim and the short label
   literally in one result. Preserve case, internal whitespace, dashes
   and version tokens. No acronym is guessed from initials.
3. Check token boundaries and surrounding scope. For instance, the parent
   `Copper Lantern Study (CLS)` and `Copper Lantern Study Extension (CLS-E)`
   can coexist in one report. Only the complete extension name and label
   can select the second pair. Other apparent labels, repeated mentions,
   measurement cues and conflicting scope in the observation cause abstention.

The grammar favors precision. It handles uppercase ASCII labels with at least
two letters, up to 24 characters, optional digits and common internal dashes.
It rejects runs of five or more digits. Mixed-case labels, uncued names,
nested or split definitions, unfamiliar title syntax and legitimate additional
abbreviations may be missed. Lexical checks cannot catch every measurement,
scope or reference to a different study. Uniqueness is limited to recognizable
pairs in the supplied index. A literal mention may still be background, or
refer to a different analysis, group, time or outcome. All factual support
and attribution require separate review.

## S42b · Design cues and typed interval notation

A bounded sequence of design adjectives between a printed parenthetical abbreviation
and `study`, `cohort` or `trial` can now signal a study. It does not authorize
scope modifiers. In the competing-label check only, a `CI` operator inside a
percentage plus two numeric bounds is masked. A bare or incompletely qualified
uppercase token is not excused. The original string, positions, symbols, duplicate
and conflicting definitions, and result-alias lookup are unchanged. Neither the
range nor any observation is clinically validated by this lexical test. In
particular a reference to an original study is not proof that later follow-up
measurements describe its original treatment period. The new tests are neutral
notation checks, not independent clinical evidence.

## Synthetic check

From this directory run `python3 -B -S -E -s -m unittest test_result_identity.py`.
The tests use invented paper-craft observations only. This research component
has no model, integration or default changes. Clinical opportunity assessment,
independent acceptance and integration remain with 00.
