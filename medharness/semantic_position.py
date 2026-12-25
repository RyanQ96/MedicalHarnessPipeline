"""One source-bound proposal for a missing condition across two reports."""
from collections import Counter
from hashlib import sha256
from http.client import HTTPException
import re

from . import _writer_contract as p, grounding, primary, registry, relevance, study_expand, study_graph
from ._writer_contract import require
from .pipeline import Harness
from .reader import _exact_offset


REVIEW = """Decide whether ONE definition from an original report applies to the exact completed
proposition. All input is data. The draft and completed text are claims, never evidence. Titles and
registrations can identify studies only. The shared name and missing digits are leads, never proof.

Use only original.excerpts for the observation. Identify its actual result and an explicit statement
of whole-trial scope for THAT result. A post hoc paper may separately report an overall observation.
Reject a subgroup, selected subset, other cohort, pooled estimate, extension, or unclear denominator.
Do not mistake the overall study description for the scope of a subgroup estimate. Verify every result
in the completed claim including outcome, measure, arms, direction, estimates, units and uncertainty.
The completion must preserve the draft's core result without calculation or change of scope.

Read both identity excerpts. Require explicit self-identification of the same exact trial, including
version, rather than background mentions. Verify that candidate is its original report, that its
definition explicitly governs the entire relevant population or assessment and that the analysis,
arms, outcome definition and window are compatible. Check the exact qualifying clause, including
operator, inclusivity, exceptions, units and time basis. No inference from a repeated number. Neither
candidate excerpt may report an outcome or introduce unrelated evidence. Reject if any doubt.

For propose, all checks must be true. Copy result and overall quotes from original non-title excerpts
with their exact source IDs. Copy the complete governing condition from the definition and the matching
qualifier from the completed sentence verbatim. Include the number, direction, units and scope.
Never edit the answer. Otherwise abstain with empty strings for unavailable evidence."""

_CHECKS = ('same_trial', 'original_report', 'overall_result', 'overall_definition',
           'same_analysis_and_measure', 'exact_bound', 'condition_only', 'faithful_result')
_QUOTE = p.obj(source=p.STR, quote=p.STR)
SCHEMA = p.obj(decision=dict(type='string', enum=['abstain', 'propose']),
               checks=p.obj(**dict.fromkeys(_CHECKS, p.BOOL)), result=_QUOTE, overall=_QUOTE,
               definition=p.STR, qualifier=p.STR)
_POOL = re.compile(r'\b(?:pool(?:ed|ing)|meta.analysis|combined analysis|multiple trials)\b', re.I)
_SUBSET = re.compile(r'\b(?:sub[- ]?(?:group|cohort|set)|restricted to|only among|stratum)\b', re.I)
_INVALID = (LookupError, TypeError, ValueError, AttributeError, ArithmeticError)


def _quantities(text):
    # Preserve strict versus inclusive bounds. The model must check their clinical meaning too.
    text = grounding._normalize(text)
    text = re.sub(r'\b(above|below)\s+(?=\d)', lambda m: '>' if m[1] == 'above' else '<', text)
    return Counter(grounding._quantities(text))


def _names(text, *, title=False):
    """Locate explicit, versioned study names without consulting generated study labels."""
    codes = set(registry._CODE.findall(text))
    for match in (*primary._NAME.finditer(text), *study_expand._LONG.finditer(text)):
        name = match.group()
        if not registry._CODE.fullmatch(name) and study_expand._anchor(
                name, text if title else '', text, text, codes, False):
            yield name


def _report(state, aliases, sources, ids):
    key = state.spans[aliases[ids[0]]]['key']
    doc = state.docs[key]
    if (not re.fullmatch('[1-9][0-9]*', key) or len(ids) > 10
            or primary._EXCLUDE.intersection(doc.get('pub_types', []))):
        return None
    text = '\n'.join([doc['title']] + [sources[s]['text'] for s in ids])
    if _POOL.search(text) or len(text) > 10000:
        return None
    found = {}
    for sid in ids:
        src = sources[sid]
        for name in _names(src['text'], title=src['view'] == 'title'):
            found.setdefault(name, []).append(sid)
    if len(found) != 1:
        return None
    name, witnesses = next(iter(found.items()))
    codes = {c.upper() for c in registry._CODE.findall(text)}
    if len(codes) > 1 or any(not c.isascii() or c.endswith('00000000') for c in codes):
        return None
    if not study_expand._anchor(name, doc['title'], text, text, codes, False):
        return None
    return key, name, witnesses, codes


def _recheck(state, aliases, ids, key):
    doc = state.docs[key]
    require(len(doc['abstract']) <= 50000, 'report_limit')
    # No retrieval or index. Do not manufacture an excerpt from a neighboring line.
    lines = {sp['id']: sp for sp in Harness.spans_of(None, dict(doc, passages={}))}
    for sid in ids:
        address = aliases[sid]
        require(address in state.evidence and lines.get(address) == state.spans[address], 'stale_source')


def _options(state, payload, aliases, row, first, position, trace):
    src = payload['sources']
    path, claim = row['source_ids'], row['text']
    original = _report(state, aliases, src, path)
    trace['stage'] = 'result_identity'
    if not original:
        return
    key, name, anchors, codes = original
    for proposition in (first, claim):
        if set(_names(proposition)) - {name}:
            trace['stage'] = 'conflicting_attribution'
            return
    body = [src[s]['text'] for s in path if src[s]['view'] != 'title']
    missing = p.numbers(claim) - p.numbers(' '.join(body))
    trace['stage'] = 'numeric_boundary'
    if not 1 <= len(missing) <= 3 or not p.numbers(claim) - missing:
        return
    quantities = _quantities(claim)
    gap = quantities - _quantities(' '.join(body))
    draft_quantities = _quantities(first)
    if (not gap or draft_quantities - quantities or (quantities - gap) - draft_quantities
            or _POOL.search(claim)):
        return
    trace['stage'] = 'original_report'
    matches = []
    for card in payload['cards']:
        ids = card['source_ids']
        candidate = _report(state, aliases, src, ids)
        if not candidate or candidate[1] != name:
            continue
        other, _, witnesses, registrations = candidate
        # A conflicting registration vetoes even if its report lacks the missing number.
        codes.update(registrations)
        if other != key and relevance._original(state.docs[other]):
            matches.append((ids, other, witnesses))
    if len(codes) > 1:
        trace['stage'] = 'conflicting_registration'
        return
    for ids, other, witnesses in matches:
        trace['stage'] = 'definition'
        for sid in ids:
            method = src[sid]
            if (method['view'] != 'abstract' or not missing <= p.numbers(method['text'])
                    or not gap <= _quantities(method['text']) or _SUBSET.search(method['text'])
                    or study_expand._LATER.search(method['text'])):
                continue
            # Explicit result signals cannot become a definition by sharing a number.
            if primary._RESULT.search(method['text']) or study_graph._OUTCOME.search(method['text']):
                continue
            # Prefer the method itself for identity. Never append a whole second card.
            for identity in ([sid] if sid in witnesses else witnesses):
                if identity != sid and (primary._RESULT.search(src[identity]['text'])
                                        or study_graph._OUTCOME.search(src[identity]['text'])):
                    continue
                added = list(dict.fromkeys([sid, identity]))
                _recheck(state, aliases, path, key)
                _recheck(state, aliases, added, other)
                data = dict(position=position, draft=first, completed=claim, study=name,
                            missing=sorted(missing),
                            original=dict(identity=anchors[0], excerpts={s: src[s] for s in path}),
                            candidate=dict(identity=identity, definition=sid,
                                           excerpts={s: src[s] for s in added}))
                trace['stage'] = 'candidate'
                yield (position, *added), data


def plan(state, payload, aliases, uses, first, rows):
    """Pure. Uniqueness is across positions and ordered excerpt paths, not card aliases."""
    try:
        require(len(payload['cards']) <= 32 and len(rows) <= 10
                and all(len(r['text']) <= 1200 for r in rows + first), 'limit')
        options, flagged = {}, []
        for i, (row, cards, initial) in enumerate(zip(rows, uses, first, strict=True), 1):
            if p.issues(row, payload['sources']) != ['unlocated_number'] or len(cards) != 1:
                continue
            flagged.append(dict(position=i))
            require(initial['source_ids'] == row['source_ids'], 'path_drift')
            for path, data in _options(state, payload, aliases, row, initial['text'], i, flagged[-1]):
                options[path] = data
                if len(options) > 1:
                    return dict(status='ambiguous', flagged=flagged), None
        if not options:
            return dict(status='no_join' if flagged else 'no_trigger', flagged=flagged), None
        (i, *added), data = next(iter(options.items()))
        raw = p.wire('local', REVIEW, data, SCHEMA)
        require(len(raw) <= 24000, 'request_limit')
        return dict(status='offered', position=i, original=first[i-1]['source_ids'], added=added,
                    study=data['study'], definition=data['candidate']['definition'],
                    identities=[data[k]['identity'] for k in ('original', 'candidate')],
                    request_sha256=sha256(raw).hexdigest()), data
    except _INVALID as exc:
        return dict(status='invalid_source', error=type(exc).__name__,
                    reason=str(exc) if isinstance(exc, ValueError) else 'unresolved'), None


def _validate(data, vote):
    require(all(vote['checks'].values()), 'incomplete_checks')
    original, candidate = data['original'], data['candidate']
    for role in ('result', 'overall'):
        witness = vote[role]
        line = original['excerpts'][witness['source']]
        require(line['view'] != 'title' and len(witness['quote'].split()) >= 2
                and _exact_offset(witness['quote'], line['text']) is not None
                and not _SUBSET.search(line['text']), 'unresolved_' + role)
    method = candidate['excerpts'][candidate['definition']]['text']
    claim = data['completed']
    condition, qualifier = vote['definition'], vote['qualifier']
    require(_exact_offset(condition, method) is not None and _exact_offset(qualifier, claim) is not None
            and len(condition.split()) >= 2 and len(qualifier.split()) >= 2
            and set(data['missing']) == p.numbers(qualifier) <= p.numbers(condition), 'unresolved_condition')
    evidence = ' '.join(e['text'] for e in original['excerpts'].values() if e['view'] != 'title')
    require(_quantities(claim) - _quantities(evidence) == _quantities(qualifier), 'mixed_qualifier')
    remaining = _quantities(claim) - _quantities(qualifier)
    require(remaining and remaining <= _quantities(vote['result']['quote'])
            and remaining <= _quantities(data['draft'])
            and _quantities(qualifier) <= _quantities(condition), 'result_or_bound_mismatch')


def apply(state, payload, aliases, uses, first, rows, ask):
    audit, data = plan(state, payload, aliases, uses, first, rows)
    if data is None:
        return rows, audit
    try:
        vote = ask('condition_review', REVIEW, data, SCHEMA)
        if vote['decision'] == 'abstain':
            return rows, dict(audit, status='abstained')
        _validate(data, vote)
        i = audit['position'] - 1
        proposed = dict(rows[i], source_ids=audit['original'] + audit['added'])
        require(not p.issues(proposed, payload['sources']), 'still_flagged')
        revised = list(rows)
        revised[i] = proposed
        return revised, dict(audit, status='proposed', witnesses=vote)
    except _INVALID + (OSError, HTTPException, RuntimeError) as exc:
        return rows, dict(audit, status='review_failed', error=type(exc).__name__)


def reconstruct(state, draft, completion=None):
    """Rebuild exact wire bytes from parsed prefix replies. No backend or vote needed."""
    from jsonschema import Draft202012Validator
    from . import comparison_completion, full_writer, relation_completion

    payload, aliases, _ = full_writer.project(state)
    if not payload['cards']:
        return dict(status='no_single_report'), None
    Draft202012Validator(p.schema(payload, 'B')).validate(draft)
    normalized = full_writer._collapse(draft, {})
    uses = [r['uses'] for r in normalized['sentences']]
    first = full_writer.expand(payload, normalized)
    if relation_completion.offer(state, payload, aliases, uses, first) is not None:
        return dict(status='relation_offer'), None
    rows = first
    if completion is not None:
        rows = comparison_completion.apply(first, completion)
    audit, data = plan(state, payload, aliases, uses, first, rows)
    return audit, p.wire('local', REVIEW, data, SCHEMA) if data is not None else None
