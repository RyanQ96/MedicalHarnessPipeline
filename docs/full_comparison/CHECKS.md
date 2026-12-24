# Structural ceiling and warehouse counterexamples

Run from this checkout using the existing Python environment, with no network, services or data.

```sh
/home/qiurui96/MedicalHarness/.venv/bin/python -IB -c 'import sys,runpy; sys.path.insert(0,"."); runpy.run_path("tests/test_full_comparison.py",run_name="__main__")' -v
```

`docs.full_comparison.bound.ceiling(state)` reads a terminal in-memory State and returns only
`status` and `pairs`. For the fixtures the positive shape is
`{"status":"structural_only","pairs":[[1,3],[2,4]]}`.
Numbers are 1-based [retained anchor, potential repeat] positions. Other statuses have empty
pairs. There is no I/O, real-answer loader, selection, generation, vote or score in this function.
It assumes a trusted parent State, not authentication of an arbitrary JSON object. It checks
bindings and terminal structure, not whether the cited rows actually report the claimed results.

## What could fit

In the fixtures D1 and D2 report week-one damage with sleeves versus boxes.
Atlas reports 5% versus 9%, significant. Birch reports 6% versus 8%, not significant.
D3 and D4 restate the directions separately. Ordinary Complete can repeat the values.
The same four-row graph can lead to all of the following cases.

| Fictional case | P permits folding? | I permits folding? | Reason for the stricter decision |
|---|---|---|---|
| Both depots are named in the retained rows | Yes | Yes | No required attribution is lost |
| Only D3/D4 place Atlas in the north and Birch in the south | No | Yes, if J binds both explicitly | A generic “both depots” fails |
| Bulk crates are the entire Atlas analysis, labelled only in D3 | No | Yes, if J preserves this label | The whole report documents that identity |
| Bulk crates are a subgroup with no separate test, same D1–D4 words | No | No | The full-population test cannot move to the subgroup |
| D3 also reports increased returns for rush shipments | No | No | Different endpoint, population and counterexample |
| As above, but ordinary Complete already dropped the return finding | No | No | D1–D4 after completion are identical to the geography-only example |

These are logical possibilities given the stipulated facts and a correctly worded J. They are
not runtime decisions. In this constructed contrast P permits one of six shapes, I at most three.
The numbers have no interpretation as frequencies, model quality or expected yield. Source paths
alone distinguish none of the six. Both P and I require independent review of the **actual J**.

A possible J for the geography-only case is “For week-one damage with sleeves versus boxes,
Atlas at the northern depot and Birch at the southern depot both reported lower rates,
significant only in Atlas.” Reversing the two locations keeps exactly the same words and
article list. It invalidates the attribution. For the bulk-only case Atlas must also be
explicitly linked to bulk crates. The change from an entire population to a subset can only
be recognized by reading the report's identifying and result statements together.

## What the checks show

* Production `deliver` with a fictional backend selects ordinary Complete even with two
  registries and copied tails. A three-position reply to that four-position request is invalid.
* Production `render` on the three-position projection preserves D1/D2 and every reference
  record, excerpt and bibliography line. The last sentence now cites both articles. No
  new source entered. A wrongly attributed summary has the same reference invariants.
* Production `admit` can report global_checked on partial replies after a negative Local vote
  or a Whole deletion. Strict all-row acceptance rejects these paths. A missing Local vote,
  an unsafe residual and an unsupported number are also blocking.
* Simulated all-positive reviewers can let through swapped identities, an equality claim,
  an interaction inference, false significance and loss of the site mapping. The static
  number check has no way to veto these. This is an existence counterexample, not a measured
  false-positive rate. The independent loss review is specified, not built or validated.

Even two genuine same-direction observations are insufficient for pooling. If a depot changes
from 1/10 to 2/10 and another from 80/100 to 9/10, both rates rise while the combined rate
falls from 81/110 to 11/20. These illustrative counts are not a permitted calculation in J.

## Remaining decision

The proposed check can miss nonterminal repeats, reordered addresses and repeats supported
by another excerpt. Ambiguous earlier anchors stop. Missing information already lost from
a retained core cannot be repaired by this edit. A human or independent reviewer must still
distinguish label from restriction, assess novelty, full attribution, dependency, precision,
and whether all necessary opposing results are represented. Further work needs a genuine
semantic opportunity within this fixed bound and separate authorization. No pipeline change.
