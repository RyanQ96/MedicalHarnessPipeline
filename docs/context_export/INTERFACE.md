# J1 export-only interface

```python
from medharness import export
from medharness.context_export import render_context

base = export.render(state, team_id, submission_id)
row, ledger = render_context(state, team_id, submission_id)
```

Call on a fully settled State. The original renderer and pipeline do not import J1.
No re-admission, inferred study identity, new answer link, extra model request or
retrieval is performed. Keep ledger separate. Submit neither ledger nor any of its
fields inside the row. Official acceptance of multiple excerpts and the maximum
length remain open in this checkout's rules.

Each article can acquire one literal ` ... ` plus one unchanged sentence, at most
420 Unicode code points together. Each such sentence is uniquely located in that
article's stored abstract and split by the original corpus.sentences. It need not be
materialized in state.spans. If present, that exact address must agree. Original
bindings other than canonical abstract lines and titles cause abstention on that
article. A multi-reference sentence is never used to trigger a change. No condition
depends on the ordering or contents of other reports.

## Ledger

* version J1, base_sha256, row_sha256, changed (count of references), added_chars
  (sum of per-reference differences), references (same order and length).
* Each entry keeps reference_id, record_id, key, positions (all citing sentences,
  1-based), status, reason, candidate_count (different lines before exclusion checks),
  old_sha256, new_sha256 and added_chars. For a change, position is the single-report
  sentence providing the match, phrase is a verbatim locator in the new line, sid is
  key#a followed by the zero-based sentence number, and [start,end) uses Unicode
  code points in docs[key].abstract. Those five fields are null without a change.
* Hash strings as their own UTF-8 bytes. Serialize objects in insertion order as UTF-8
  with ensure_ascii=False, allow_nan=False and separators=(',', ':'). No newline.

## Decision boundary

An explicit description or definition needs an identifying expression missing from
the old article excerpt and printed bibliography. A second distinguishing term must
agree with the same answer sentence and its own cited abstract material. A unique
line is necessary. Multiple plausible lines, unmatched names, unexplained qualifiers
and uncertainty about the section or span make the article ineligible. A veto on one
reference has no effect on another. Generic terms and digits cannot establish a match.

Only lexical location is tested. Namesakes, implicit shifts in analysis and uncommon
syntax can defeat this heuristic. The conservative filters also miss abbreviations,
multi-line definitions and many long descriptions. Neither the source topic nor the
answer is semantically rechecked. The synthetic unsupported-quantity case deliberately
keeps a correct location next to a statement whose number is absent. That number
remains unsupported. Measure reach and misattribution separately before considering use.

## CPU-only regression

```sh
/home/qiurui96/MedicalHarness/.venv/bin/python -IB - <<'PY'
import os, sys, unittest
sys.path.insert(0, os.getcwd())
def offline(event, args):
    if event.startswith('socket.') or event == 'subprocess.Popen':
        raise AssertionError(event)
sys.addaudithook(offline)
suite = unittest.defaultTestLoader.discover('tests', pattern='test_context_export.py')
result = unittest.TextTestRunner().run(suite)
sys.exit(not result.wasSuccessful())
PY
```
