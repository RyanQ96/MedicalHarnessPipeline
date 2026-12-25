# Clinical measure preservation · lane 45448

**Current version is revision 2.** See the source reading pointer design
and synthetic results at the end. The control, switch, reconstruction
entry point and standalone verification commands apply to both versions.

## Revision 1 design before implementation

Parent and control are `105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d`.
A pair starts from two independent copies of the **same exact pre-Writer state**.
Use `full_writer` with `enabled=true`, `order="uses_first"`,
`revision="preserve_explicit"`, `relation_completion=true` and
`outcome_map="off"`. Only the treatment sets `clinical_measure=true`.
No shared write or other treatment. Reject invalid opt-ins before asking.
Leave configuration files and every other experiment alone.

Hypothesis: when results are compressed into prose, giving the Writer a
small index of the source's own measurement words may preserve the meaning
of an estimate. A correct number can still describe the wrong quantity.
Test one intervention at the existing first write only.

* Start with the ordinary single-report projection. For a card U inspect
  only its attached excerpts S. Use the card as a locator, never as evidence.
  Require a uniquely matching local result with the same ordered point
  value(s) and shared endpoint wording. Skip titles, methods, ambiguous
  matches, competing clauses and unsupported formats. Interval limits,
  confidence levels and person-time scales cannot supply the point match.
  Ignore the question, metadata as evidence, other cards, unused spans,
  study maps and any later events.
* Supply a short, optional `measure_checks` index in the **user data**
  keyed by U:S, with only literal measurement cues in source order. No
  synthesized facts, inferred event definitions, calculations or arm
  assignments. Keep the original cards and sources intact. In the same
  request add one fixed instruction to check those words in context only
  for results already being used. Preserve the unit of observation (first
  or recurrent events versus people with any event), statistic (mean,
  median or count), denominator and time basis (person-time versus
  cumulative risk), and each arm's point estimate versus its interval.
  Prohibit borrowing from the question or any other result or report.
  This is a reading aid. Lexical agreement cannot certify entailment.
* Use at most eight addresses, at most 1,024 additional serialized UTF-8
  bytes and at most 30,720 total serialized bytes when injecting. Abstain
  without truncating evidence if over budget or no safe address survives.
  Bytes are a conservative offline screen. The real 32,768-token check
  with the original 2,048-token Writer reserve remains authoritative.
  Disabled and abstaining requests must match the ancestor byte for byte.
* Use the same pure request builder for delivery and offline reconstruction
  by 00. Reconstruct both arms from untouched inputs, compare raw bytes and
  SHA-256 against the write event. Do not use the post-delivery answer.
  No extra calls, schema or output changes, binding edits or later changes.
  Preserve duplicate-ID collapse, relation offer/application, the ordinary
  completion path, static checks, Local and Whole vetoes and fallback.

## Falsification and scope

Use fresh fictional human clinical examples only, in an isolated CPU test
with seccomp, temporary local dependencies and a scripted backend. Contrast
matched and mismatched endpoints, numbers, interval-only matches, unrelated
sources, ambiguous results, different summaries and question-only cues.
Exercise real deliver through export. For identical replies compare all
later wires and delivered citations, including duplicate collapse, both
completion paths and admission failures. Check the entire request envelope,
byte limits and reported usage boundaries.

For a future independent paired evaluation, count abstentions and fallbacks
in the assigned arm. Compare supported endpoint/statistic retention and
losses, wrong-arm transfers, changed estimands and interval errors on each
side, along with admission and coverage. Do not select winners per item.
This implementation task stops at deterministic request and plumbing tests.
No inference, service contact, real data, quality estimate or promotion.

## Offline reconstruction for 00

From the treatment checkout, pass the exact untouched pre-Writer State
(or `SimpleNamespace(**snapshot)` for its in-memory dictionary form).
The projection reads `question`, ordered `answer` including each ordered
`spans` path, `spans` and `docs`. It recomputes the original aliases.
Call only for the plain pair specified above.

```python
from hashlib import sha256
from medharness.clinical_measure import reconstruct

control = reconstruct(pre_writer, enabled=False)
treatment = reconstruct(pre_writer, enabled=True)
if control is not None:
    injected = treatment != control
    delta_bytes = len(treatment) - len(control)
    hashes = [sha256(raw).hexdigest() for raw in (control, treatment)]
```

Compare each digest to that arm's `full_writer_write.request_sha256` without
reserializing. No eligible single-report cards yields `None` for both.
Invalid projection inputs raise. The switch selects the measure aid only.
The function makes no request, loads no state and needs no model or validator.

The revision 1 matcher removes recognized parenthesized CI and IQR ranges for location
only. It requires the remaining words, units, arm order and literal values
to agree after removing recognized measure words and minor grammar.
Card cues must be present in the source. A complete card can also trigger
because compression can occur during writing itself. The index contains
only source substrings. Original excerpt text, including intervals, stays
intact. The heuristic can miss paraphrases, multi-result sentences, complex
time windows, differently formatted values and definitions in other spans.
Even exact text overlap can be ambiguous. No cue authorizes a claim.

## Reproduce the synthetic checks on this host

Run from the worktree in Bash. The standalone test installs a Linux seccomp
filter before third-party and project imports, extracts only installed
validator dependencies into a private temporary directory and disables the
index implementation. It uses the real validator, projection, delivery,
completion, admission, rendering, verbatim check and export audit with
scripted replies. The optional second invocation also compares against
the SHA-256-pinned ancestor Writer supplied on stdin.

```bash
set -o pipefail
/usr/local/fbcode/platform010/bin/python3.14 -I -S -B tests/clinical_measure_cpu.py
GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL=file git show 105d398ffe2c18dac0290cf3cfcc5dfe2735fe2d:medharness/full_writer.py | /usr/local/fbcode/platform010/bin/python3.14 -I -S -B tests/clinical_measure_cpu.py --ancestor
```

In the revision 1 synthetic two-arm example, the source reports mean numbers of
recurrent admissions with separate confidence intervals. The abbreviated
card retains both arm values. The index is
`{"U1:S1":["Mean","number of","recurrent"]}`. The serialized write grows
from 3,226 to 3,854 bytes. With the same abbreviated wording in the source,
both requests are identical at 3,164 bytes. Tests cover both byte cutoffs,
including exact admission at 30,720 bytes, and mock the original token
usage checks at and beyond each limit. Actual token counts are unknown.

## Revision 2 design before code · source reading pointers

The preceding design and measurements describe revision 1 at
`7fbcf70b5f3ab408e033b4903c6f23f7d300446d`. Independent feedback found
that the whole-sentence alignment requirement prevented activation on
complex clinical statements. This revision replaces that selector. It
keeps the original control, switch, reconstruction API and single W1 hook.
No additional treatment or later-stage change is planned.

* Work from the same single-report projection. Walk existing card source
  paths in order and visit each S ID once. Never inspect card prose,
  question content, titles, other spans or study maps to select pointers.
  Keep abstract/full-text and methods, protocol, background, planned-result
  and non-result safeguards. A digit in a measurement phrase alone is
  insufficient. Drop the arm, value and clause alignment grammar.
* In the W1 user data, key `measure_checks` by S ID alone. Each list
  consists of short literal source phrases in occurrence order. These
  are locations to reread. They assert no link to any card, number, arm
  or outcome. Multiple results can share a source. No generated labels,
  values to copy, inferred event roles or new evidence.
* One fixed instruction asks the Writer to reread the exact attached S
  and verify clause structure and shared wording for each chosen result
  before retaining its measurement basis. It must keep people, events,
  summaries, time bases, point estimates and intervals in scope and
  never transfer a qualifier between clauses, endpoints or reports.
* Keep at most eight unique source pointers. Fit whole pointer entries
  within the same 1,024 additional and 30,720 total wire bytes, in binding
  order, without truncating evidence. With nothing eligible or fitting,
  preserve the original wire. Off always uses the untouched control.
* Test fictional parallel arms joined by semicolons, counts with
  percentages and hazard ratios with confidence intervals, and people
  with at least one event versus total events. Vary the questions,
  reported numbers and lead wording. Recheck excluded and unbound
  sources, methods, question-only cues, budget edges, both completion
  routes, vetoes, fallback and delivery through export. For mismatched
  card prose the new negative control is an invariant source-only pointer
  with no card or value assignment. It is no longer a demand for a
  card-to-result match. No inference or real inputs in this worktree.

### Revision 2 implementation and synthetic checks

The selector reads only the existing S paths, source view, section and
text. It looks for literal measurement phrases in numeric excerpts.
It preserves up to six occurrences per S in source order, including
repeated interval labels. It stops before the first whole entry that
would exceed either byte limit. Question and card text contribute to
overall wire size but cannot supply a phrase or select an endpoint.

Use the same `reconstruct(pre_writer, enabled=False)` and
`reconstruct(pre_writer, enabled=True)` calls above. For an injected
request inspect only the user message's `measure_checks` for the pointers.
For example, `{"S1":["first relapse","HR","95% CI"]}` locates three literal
phrases without attaching them to any arm, estimate or card. No card ID
or point value is added to the pointer. The original S text remains the
only source of meaning.

| Fictional adult result | Revision 1 byte change | Revision 2 byte change |
|---|---:|---:|
| Three arms sharing a mean across semicolons | 0 | +538 |
| Event counts, percentages, hazard ratio and interval | 0 | +535 |
| People with at least one episode and total events | 0 | +562 |
| No explicit measurement phrase | 0 | 0 |

The standalone and `--ancestor` commands above still apply. The following
additional invocation checks the three complex cases against the pinned
revision 1 selector, both with abbreviated leads and with each source
copied verbatim into its lead.

```bash
set -o pipefail
GIT_NO_LAZY_FETCH=1 GIT_ALLOW_PROTOCOL=file git show 7fbcf70b5f3ab408e033b4903c6f23f7d300446d:medharness/clinical_measure.py | /usr/local/fbcode/platform010/bin/python3.14 -I -S -B tests/clinical_measure_cpu.py --previous
```

All 15 synthetic tests passed in each mode. A pointer may highlight a
different outcome in the same source or a phrase that has another meaning.
The Writer must check scope in the original text. The lexical filter can
also miss genuine results. These checks establish a request difference
and exercise delivery with identical scripted replies. They cannot
establish real activation rates, model behavior or answer quality.
