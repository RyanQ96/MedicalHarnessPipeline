# V1 demand map with complete question segments

This optional variant changes question planning before W1. In S28 a global
abstention can hide the whole ask, and a legal word interval can point only
to an opener. Here the model can express doubt locally. It cannot select the
extent of a segment. The hypothesis for 00 to audit is that retaining all
parts with explicit requirements helps the writer answer compound questions
without importing locator facts or unrelated statistics.

## Contract and example

`demand_facets.offer(question)` returns one detached `adapter.Review` or
`None`. Its native local GPT low-effort request contains only the exact
question and its ordered `segments` object as user data. Each key from
`s01` onward is required by name in `votes`. The singleton `menu` enum is the
first 16 hex digits of the question's UTF-8 SHA-256. No free text, positions,
answers, evidence choices or global decision are available in the reply.

The following is the complete five-part fictional fixture. The 2042 label
locates a report. Tick 7 is supplied timing. Neither number requests a
statistic. The ambiguous fourth part remains in the plan.

```python
from research.observation_store26 import demand_facets as df

q = ("  Use the 2042 prism report.\n"
     "Keep only polished panels in both series. "
     "How did gloss and tilt change per arm at tick 7?\t"
     "Δ or λ? "
     "Do the directions agree across reports?  ")
review = df.offer(q)
sent = review.wire
reply = {
    "menu": "f046ff0ebd92ead1",
    "votes": {
        "s01": {"roles": ["locator"], "requested": []},
        "s02": {"roles": ["shared"], "requested": []},
        "s03": {"roles": ["multiple_results"], "requested": ["change", "per_arm"]},
        "s04": {"roles": ["unknown"], "requested": []},
        "s05": {"roles": ["across", "result"], "requested": ["direction"]},
    },
}
audit = df.validate(q, sent, reply)
assert audit["status"] == "proposed"
assert "".join(s["text"] for s in audit["plan"]["segments"]) == q
assert audit["plan"]["segments"][3] == {
    "text": "Δ or λ? ", "roles": ["unknown"], "requested": []
}
assert df.validate(q, sent, None) == dict(status="no_op", reason="invalid_reply", plan=None)
```

- Each vote requires both arrays. Use 1–4 distinct roles. Choose `result`
  for one output or `multiple_results` for several outcomes or contrasts.
  Add `across` for cross-report interpretation, `shared` for common
  conditions, and `locator` for supplied identity clues as appropriate.
  `context` and `unknown` each stand alone. Interpretation alone can use
  `across` with an empty array of requests.
- Only a result role takes a nonempty `requested` array. Use 1–12 distinct
  facets for that segment, taking the union over outcomes. At least one
  substantial result segment needs a `change`, `estimate`, `per_arm`,
  `direction`, `comparison`, `decision`, `uncertainty`, `denominator`,
  `statistic` or `significance` request. Additional requests can include
  `eligibility`, `analysis`, `time`, `measure`, `reference`, `design` and
  `threshold`. These latter tags alone cannot activate a plan.
  For example, `{"roles":["result","locator"],"requested":["estimate","uncertainty"]}`
  can cover a result and an identifying clue in the same sentence.
- The caller retains the actual sent bytes and checks completion and
  duplicate object keys before decoding, e.g. with
  `json.loads(text, object_pairs_hook=full_writer._unique)`. Pass `None`
  for missing, incomplete or undecodable replies. Duplicate keys already
  collapsed by a decoder cannot be detected here.
- `validate(question, sent, reply)` replays the entire offer byte for byte.
  It rejects a stale menu, missing or extra keys, wrong types, unknown tags,
  duplicates and incompatible roles atomically. No partial repair. A valid
  plan has `status="proposed"`, `reason="unverified"` and ordered `segments`
  with exact question text and canonical tag order. Each rejection returns
  exactly `status="no_op"`, a reason and `plan=None`.
- `render(state, native, selection_wire, selection, sent, reply)` starts
  with the original S24e.1 `choices.render` call and revalidates against
  its question. Only `data["demand"]` and a fixed system suffix can be
  added. No review IDs reach W1. Cards, sources, anchors, question, aliases
  and output schema stay intact. An absent baseline stays absent. Failure
  or oversized augmentation returns the original request byte for byte.
  Check for `demand` on the returned request to confirm actual inclusion.

## Limits and residual risks

- The scanner preserves boundary whitespace on the left. It groups nested
  brackets and common quotes, favors merging ambiguous punctuation, and
  leaves a mismatched closing delimiter and the remaining text together.
  Question and exclamation marks outside groups generally end segments.
  ASCII periods split only after a plain lowercase word of at least five
  characters before whitespace and a capital, with a guard for list markers.
  This protects common decimals, initials, short and dotted abbreviations,
  unit strings, numeric ranges and enumerations. Short sentence endings can
  merge. Long lowercase abbreviations, unconventional quotes, malformed
  groups and unusual punctuation can still yield misleading boundaries.
  No vocabulary or domain templates determine roles.
- To exclude trivial anchors, a substantial segment needs three alphanumeric
  runs, at least two containing letters. This can exclude terse valid asks
  and scripts without spaces. A long grammatical fragment can still pass.
  Reject unavailable UTF-8, over 8,192 characters, over 12 segments, or
  no substantial segment. Never truncate or drop segments to fit.
- The longest distinct-tag compact reply is bounded above by 2,821 ASCII
  bytes even allowing incompatible combinations. The native cap is 3,072
  tokens. The bound excludes whitespace and hidden reasoning. Completion
  remains a caller check. The existing 32,768-byte fit rule reserves the
  output allowance and 1,024 more, leaving 28,672 bytes for local input and
  29,696 for W1. A successful review cannot guarantee W1 fit.
- Structural checks cannot detect a plausible but incorrect role, missing
  facet, or a locator misread as an outcome. The union loses explicit
  facet-to-outcome and subset bindings. The writer must resolve them from
  the full question. Repeated question text includes any hostile strings
  already present. It carries no evidentiary authority. The guide cannot
  guarantee injection resistance, factual accuracy, coverage or correct
  cross-report interpretation. The short menu digest detects accidental
  mismatch and cannot authenticate a reply.

## Offline evidence

From the pinned base `bc7e6ab9f1ad54127e9d9f8e486f689192b0ec9f` with only
these three additions, run the CPU controls from the worktree root.

```sh
python3 -B -S -m unittest research.observation_store26.test_demand_facets research.observation_store26.test_demand_map research.observation_store26.test_choices
```

All 18 new controls, 16 S28 controls and 12 S24e.1 controls passed.
`test_demand_facets.neutral_reply(question)` gives a valid dummy response
for offered questions and `None` otherwise. Use only for plumbing tests.
It makes no semantic assessment and is never a runtime fallback.

The two-report `test_demand_facets.Writer.setUp` fixture has two cards and
four anchors. The hashes below cover serialized wires and the compact
`wc.line(reply).encode()` for the example above.

| Input | Bytes | SHA-256 |
| --- | ---: | --- |
| Local review | 4955 | `8c77954b286e96c1b957ded35c012409636c501d8846e31054764197d0053e32` |
| Hand-built reply | 297 | `72e27bc599d49597c5e80ee480c3464b558060fff6bedcefde9d89807a1d97e6` |
| Original W1 | 4693 | `babb78131e129dc7a2e09a919cbcfa65341ebf14054a2051f4a2f4201a81bf19` |
| W1 with demand | 6094 | `3d6ca3fa0d19fc8905fbd3ffc45e4df8c651c8c72da4bbece24501b43f0d824b` |
| Missing reply fallback | 4693 | `babb78131e129dc7a2e09a919cbcfa65341ebf14054a2051f4a2f4201a81bf19` |

These checks use imaginary nonliving materials and decoded fixtures only.
There was no inference, clinical replay, retrieval, quality measurement,
deployment or change to defaults. The opportunity audit and inference
remain with 00.
