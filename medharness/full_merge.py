"""Opt-in comparison suffix on a trusted, fully admitted ordinary full Writer State.

No transport or harness hook. The caller owns authorization, pre-send tokenization,
receipt provenance and the abort boundary. step always works on a private copy.
"""
from copy import deepcopy
from dataclasses import replace
from hashlib import sha256
import time

from jsonschema import Draft202012Validator

from . import _merge_review as review, _writer_contract as p, export, full_writer as fw
from ._merge_bound import ceiling as eligibility


STAGES = ('merge_propose', 'merge_loss', 'merge_local', 'merge_whole')
ROLES = dict(zip(STAGES, ('write', 'local', 'local', 'whole'), strict=True))


class _Failure(Exception):
    """Unusable receipt or broken invariant. Stop, never retry."""


class _Veto(Exception):
    """The comparison cannot be accepted. The original remains intact."""


def _require(condition, code):
    if not condition:
        raise _Failure(code)


def _validate(tag, data, schema, value):
    _require(Draft202012Validator(schema).is_valid(value), 'invalid_schema')
    if tag == 'merge_propose':
        _require((value['decision'] == 'keep' and value['text'] == '') or
                 (value['decision'] == 'merge' and value['text'].strip()), 'decision_text')
    if tag == 'merge_local':
        indices = [x['index'] for x in value['sentences']]
        _require(all(type(i) is int for i in indices)
                 and sorted(indices) == sorted(c['index'] for c in data['cases']), 'local_indices')
    if tag == 'merge_whole':
        ids = value['reject']
        _require(all(type(i) is int for i in ids) and len(set(ids)) == len(ids)
                 and set(ids) <= {a['index'] for a in data['answer']}, 'whole_indices')


def _call(state, audit, backend, tag, system, data, schema):
    n = len(audit['calls'])
    _require(n < len(STAGES) and tag == STAGES[n], 'unexpected_stage')
    role = ROLES[tag]
    model = p.QWEN if role == 'write' else p.GPT
    cap = p.CAP[role]
    raw = p.wire(role, system, data, schema)
    call = dict(tag=tag, role=role, model=model, cap=cap, request_sha256=sha256(raw).hexdigest(),
                status='failed', valid=False)
    audit['calls'].append(call)
    start = time.time()
    usage = None
    try:
        reply = backend(tag, raw)
        _require(isinstance(reply, dict), 'receipt_type')
        prompt, completion = reply.get('prompt'), reply.get('completion')
        _require(type(prompt) is int and prompt > 0 and type(completion) is int
                 and completion >= 0, 'invalid_usage')
        usage = dict(model=model, prompt=prompt, completion=completion,
                     seconds=round(time.time() - start, 3))
        call.update(prompt=prompt, completion=completion)
        finish = reply.get('finish')
        call['finish'] = finish if finish in ('stop', 'length') else 'other'
        _require(finish == 'stop', 'unfinished')
        _require(0 < completion <= cap and prompt + cap <= 32768, 'budget')
        value = reply.get('value')
        _validate(tag, data, schema, value)
        public = p.line(value)
        _require(not any(t in public.lower() for t in ('<think>', '</think>', '<¦channel¦>')),
                 'nonpublic')
        audit[tag.removeprefix('merge_')] = deepcopy(value)
        call.update(status='valid', valid=True, value_sha256=sha256(public.encode()).hexdigest())
        return value
    except _Failure as exc:
        call['reason'] = str(exc)
        raise
    except Exception as exc:
        # A backend failure can happen after a send. Never silently continue or retry.
        call.update(error=type(exc).__name__, reason='backend_or_decode')
        raise _Failure('backend_or_decode') from None
    finally:
        state.log(tag, start, usage, **call)


def _projection(state, pairs):
    log = state.events[-1]
    payload, aliases, _ = fw.project(replace(state, answer=log['original']))
    labels = {sid: key for key, sid in aliases.items()}

    def positions(rows):
        return [dict(index=i, text=row['text'], source_ids=[labels[s] for s in row['spans']])
                for i, row in enumerate(rows, 1)]

    before = positions(log['first_draft'])
    completed = positions(state.answer)
    # Disclose only actually bound excerpts, once. Never send old model judgments.
    sources = {s: payload['sources'][s] for row in completed for s in row['source_ids']}
    sides = [dict(anchor=i, tail=j, source_ids=completed[i - 1]['source_ids'])
             for i, j in pairs]
    return dict(question=state.question, draft=before, completed=completed,
                pairs=sides, sources=sources), aliases


def _export_check(old, new, cut, pairs):
    _require(new.answer[:cut] == old.answer[:cut] and len(new.answer) == cut + 1
             and new.evidence == old.evidence and not export.verbatim_issues(new), 'state_drift')
    a, b = (export.render(s, '', '') for s in (old, new))
    _require(a['metadata'] == b['metadata'] and a['references'] == b['references']
             and a['sentences'][:cut] == b['sentences'][:cut], 'reference_drift')
    old_body, _, old_refs = a['response_str'].rpartition('\nReferences\n')
    new_body, _, new_refs = b['response_str'].rpartition('\nReferences\n')
    prefix = export.render(replace(old, answer=old.answer[:cut]), '', '')
    block = prefix['response_str'].rpartition('\nReferences\n')[0] + ' '
    _require(old_refs == new_refs and old_body.startswith(block)
             and new_body.startswith(block), 'render_drift')
    links = [n for i, _ in pairs
             for n in a['sentences'][i - 1][f'sentence{i}']['supported_citations']]
    _require(len(set(links)) == len(pairs) == len(links)
             and b['sentences'][-1][f'sentence{cut+1}']['supported_citations'] == links,
             'summary_citations')


def _attempt(state, audit, backend):
    pairs = audit['pairs']
    cut = pairs[0][1] - 1
    data, aliases = _projection(state, pairs)

    def ask(tag, system, body, schema):
        return _call(state, audit, backend, tag, system, body, schema)

    proposal = ask('merge_propose', review.PROPOSE, data, review.PROPOSAL)
    if proposal['decision'] == 'keep':
        return 'abstained', 'keep'
    text = proposal['text']
    if text.strip() != text or not text.endswith('.') or any(text == a['text'] for a in state.answer):
        raise _Veto('not_new_sentence')
    ids = [sid for side in data['pairs'] for sid in side['source_ids']]
    rows = data['completed'][:cut] + [dict(index=cut+1, text=text, source_ids=ids)]
    answer = state.answer[:cut] + [dict(text=text, spans=[aliases[s] for s in ids])]
    audit['proposed'] = deepcopy(answer)
    comparison = dict(data, proposed=rows)
    vote = ask('merge_loss', review.LOSS, comparison, review.loss_schema(data['pairs']))
    veto = review.veto(comparison, vote)
    if veto:
        raise _Veto(veto)

    src = data['sources']
    audit['flags'] = [p.issues(row, src) for row in rows]
    if any(audit['flags']):
        raise _Veto('static')
    expected = list(range(1, len(rows) + 1))

    def unanimous(tag, system, body, schema):
        # Stop before Whole if Local would remove anything. Never review a residual.
        if tag == 'whole':
            _require([x['index'] for x in body['answer']] == expected, 'filtered_whole')
        value = ask('merge_' + tag, system, body, schema)
        if tag == 'local':
            kept, _ = p.local_keep(body['cases'], value)
            if kept != expected or any(x['defect'].strip() for x in value['sentences']):
                raise _Veto('local')
        return value

    checks = p.admit(src, rows, state.question, unanimous)
    audit['checks'] = checks
    if (checks['status'] != 'global_checked' or checks['kept'] != expected
            or checks['final_indices'] != expected or audit['whole']['defect'].strip()):
        raise _Veto('whole')
    _export_check(state, replace(state, answer=answer), cut, pairs)
    state.answer = deepcopy(answer)
    return 'accepted', 'all_rows'


def step(state, backend):
    """Return a new State. Only accepted can change answer. A failed event is a hard stop.

    backend(tag, raw_bytes) -> {finish, value, prompt, completion} as for full_writer.deliver.
    Enforce prompt + reserve <= 32768 before sending, in the caller's metered backend.
    """
    if not callable(backend):
        raise TypeError('explicit backend required')
    out = deepcopy(state)
    start = time.time()
    option = eligibility(out)
    audit = dict(pairs=option['pairs'], calls=[])
    status, reason = 'skipped', option['status']
    if option['status'] == 'structural_only':
        try:
            status, reason = _attempt(out, audit, backend)
        except _Veto as exc:
            status, reason = 'rejected', str(exc)
        except _Failure as exc:
            status, reason = 'failed', str(exc)
        except Exception as exc:
            status, reason = 'failed', 'invariant'
            audit['error'] = type(exc).__name__
    out.log('full_merge', time.time(), status=status, reason=reason, fallback=status != 'accepted',
            attempts=len(audit['calls']), reserved=sum(c['cap'] for c in audit['calls']),
            elapsed=round(time.time() - start, 3), **audit)
    return out
