# D1 — same-article definition export, offline check

**What changed:** the synthetic reference previously said only `The ABC route carried packages.`
The answer already named `Automatic Bin Control`. The opt-in export appends the original
same-article sentence `Automatic Bin Control (ABC) is a warehouse routing system.` after ` ... `.
The definition is now visible **in that reference**. No result or numerical support follows from it.
No real example, live request, corpus record, model, ranking, evaluation or other candidate was used.

## Contract

Design commit `e01f7b5be1edffcfea0cd39fb55d0c7ae0e3f7d4`, parent `6b5c4c1`. Nothing imports or
enables this component by default. In an isolated offline comparison, starting from an externally
trusted, unmodified original final State:

```python
from medharness import export
from medharness.definition_export import render_definition
base = export.render(state, team_id, submission_id, citation_field)
row, ledger = render_definition(state, team_id, submission_id, citation_field)
# Pass actual original and proposed UTF-8 JSONL bytes to the independent J1 audit.
# Only row has submission shape. Never attach the ledger to it.
```

`citation_field` defaults to `record_id`; `citation` is also supported. The ledger's `positions`
are all one-based answer positions referencing the article. `links` are the narrower matching
(position, source_sid) pairs. `sid` and `[start,end)` locate the additional sentence (original
abstract split index and Unicode code-point offsets). `token_count` counts distinct eligible
uppercase tokens; `parenthetical_count` counts tokens with an exact parenthesized occurrence,
not successful definitions. `candidate_count` counts safe links grouped by term; anything but one
leaves the article alone. Hashes use original-order compact UTF-8 JSON or verbatim UTF-8 strings.
Invalid original citation paths are errors, not opportunities for repair. A conflicting cached
new address blocks the candidate. No new State spans are installed.

This is intentionally narrower than general acronym resolution. Require 3–10 standalone ASCII
capitals in a non-title cited sentence; the candidate uses exactly one alphabetic word (at least
two letters) per initial, single spaces, literal ` (SHORT)`, and a limited introductory or
methods syntax. The contiguous spelling must occur in the **same bound answer sentence** with
whole-word edges, ignoring ASCII case only. Do not skip connecting words. Normalization is
veto-only. The full phrase must not already be printed in this article's excerpts or bibliography.
The candidate is an intact sentence, not a trimmed phrase, with ≤415 code points plus the
5-character separator per reference. No truncation, no candidate ranking.

**Negative controls:** a different answer position, a different article, a question or plan,
a matching number, a partial word, ambiguous or reversed expansion, disclosure, result cues,
wrong physical address, cached text conflict, overlength, or multiple eligible definitions cannot
supply a new link. Two articles cited in one sentence are checked separately; one qualifying
side does not unlock the other. A reference shared by several sentences still receives at most
one append. Generic lexical checks cannot rule out every implicit second sense or covert result;
valid definitions can be missed as well. The counterexample with an unsupported inventory rate
still gets the correct definition: this is **not** support for that rate or the sentence. A member
of the same answer sentence can be the wrong semantic referent. `semantic_verified=False` always.

## Independent reconstruction

Run in the new checkout. Only the previously pinned J1 audit source is read from Git, not a
producer, ledger, or data directory. After import the test process forbids further file opens,
network and subprocesses. The observer runs **after** the candidate has decided and compares
both raw JSONL bytes through `audit` and every shared receipt field. The original J1 audit does
not certify an abbreviation's sense or source relevance.

```sh
set -eo pipefail
export GIT_NO_LAZY_FETCH=1 CUDA_VISIBLE_DEVICES='' HF_HUB_OFFLINE=1 TRANSFORMERS_OFFLINE=1
git show 493020da36fbc09a732607e70d81a8adb55801b8:scripts/full_export_audit_04.py | python3 -IBS -c '
from pathlib import Path
import sys, unittest, hashlib
sys.path[:0] = [str(Path.cwd()), str(Path.cwd()/"tests")]
import test_full_definition_04 as t
src = sys.stdin.buffer.read()
assert hashlib.sha256(src).hexdigest() == "a6d05a2bf79abee5e20202d096e94cebbd64f365d8cca7b087a9bda0d2c74d1b"
mod = {}
exec(compile(src,"J1_audit","exec"),mod)
real, changes = t.render_definition, []
def checked(*a,**k):
    base = t.export.render(*a,**k)
    row, log = real(*a,**k)
    v = mod["audit"](a[0], t.wire(base), t.wire(row))
    assert all(log[x]==v[x] for x in ("changed","added_chars","base_sha256","row_sha256"))
    for x,y in zip(log["references"],v["references"],strict=True):
        assert all(x[k]==val for k,val in y.items())
    changes.append(log["changed"])
    return row,log
t.render_definition = checked
def guard(event,args):
    if event.startswith(("socket.","subprocess.","fcntl.")) or event in ("open","os.system","os.listdir","os.scandir"):
        raise PermissionError(event)
sys.addaudithook(guard)
r = unittest.TextTestRunner().run(unittest.defaultTestLoader.loadTestsFromModule(t))
assert r.wasSuccessful() and r.testsRun==17
print(len(changes),sum(n>0 for n in changes),sum(changes))
'
```

Observed **17 tests passed**; 106 successful fixture render calls externally audited, 17 changed
rows / 18 appended references, 89 no-ops. Invalid-State tests that stop before rendering are
separate. These are deliberately constructed test cases, not a prevalence or effectiveness estimate.
