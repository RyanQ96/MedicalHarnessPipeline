# ES2 public contract

From this directory `from verifier import verify; result = verify(state)` or pass one JSON object to `verifier.py` on stdin. No keys, labels or IDs except local citation keys. The public input is a well-formed object:

```json
{
  "requests": ["For Elm/blue at week 3, did sleep increase in pts?"],
  "sources": {"p": "Elm/blue week 3: sleep change -1 pts.\nElm/blue week 6: sleep change +2 pts."},
  "known": [],
  "actions": [{"cite":"p", "text":"At week 3 in Elm/blue, sleep changed by -1 pts."}]
}
```

Output is `{"actions":[{"reward":1,"why":"new in-scope observation","evidence":[["p",1]]}],"stop":{"reward":-1,"why":"a certified addition exists","evidence":[]}}`. Each evidence pair is `[source, one-based line]`. `reward` is 1, -1, or null = needs review, **not zero**. `known` has the same item schema as `actions`. STOP concerns the offered set, not absolute completeness. Inputs describe signed changes, not event rates, significance or quantitative comparisons across trials. Trial, arm, endpoint and unit are case-sensitive ASCII tokens `[A-Za-z][A-Za-z0-9-]*`, weeks positive integers, values signed or unsigned decimals. One line per fact. Supported exact spellings:

```text
For Elm/blue at week 3, report sleep change in pts.
For Elm/blue at week 3, did sleep increase in pts?
For Elm/blue at week 3, report only a sleep increase in pts.

Elm/blue week 3: sleep change -1 pts.
At week 3 in Elm/blue, sleep changed by -1 pts.
Elm/blue week 3: sleep will be measured in pts.
```

These are controlled expressions, not a restriction on diagnostic attacks. Natural paraphrases, split evidence, external corrections or aliases may break the verifier. No source ranking, answer generation or policy is involved.
