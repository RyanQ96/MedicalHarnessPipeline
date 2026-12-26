"""Fixed W1/W2 measurement for the question-conditioned registration carry at 5bbfd79."""
from copy import deepcopy
from dataclasses import fields, replace
from hashlib import sha256

from medharness import _writer_contract as p
from medharness import comparison_completion, export, full_writer, registration_carry, relation_completion
from medharness._writer_contract import require
from medharness.pipeline import Harness, State


def _sha(raw):
    return sha256(raw).hexdigest()


def _digest(value):
    return _sha(p.line(value).encode())


def _match(expected, actual, name):
    require(type(expected) is str and expected == actual, name + ' digest mismatch')


def _validate(value, schema):
    """Only the closed, fully required schema subset used by the four native requests."""
    kind = schema['type']
    types = dict(object=dict, array=list, integer=int, boolean=bool, string=str)
    require(type(value) is types[kind], 'wrong JSON type')
    if kind == 'object':
        props = schema['properties']
        require(value.keys() == props.keys(), 'wrong JSON fields')
        for key in props:
            _validate(value[key], props[key])
    elif kind == 'array':
        require(schema.get('minItems', 0) <= len(value) <= schema.get('maxItems', len(value)),
                'wrong array length')
        for item in value:
            _validate(item, schema['items'])
    elif kind == 'string':
        require(len(value) >= schema.get('minLength', 0)
                and ('enum' not in schema or value in schema['enum']), 'invalid string')
        value.encode()


def _ids(ids, allowed):
    require(type(ids) is list and ids and all(type(x) is str and x in allowed for x in ids)
            and len(set(ids)) == len(ids), 'invalid or repeated ID')


def _answer(rows, allowed):
    require(type(rows) is list and rows, 'empty answer')
    for row in rows:
        require(type(row) is dict and row.keys() == {'text', 'spans'}
                and type(row['text']) is str and row['text'].strip(), 'invalid row')
        _ids(row['spans'], allowed)


# The public State retains these upstream witnesses in original event order.
# study_check.response.supported is needed only by the native suffix provenance test.
_EVENTS = {
    'report_read': {'key', 'sources', 'error'},
    'study_map': {'key', 'sources', 'error', 'name', 'edges', 'registrations', 'findings'},
    'study_check': {'key', 'candidate_id', 'candidate', 'result_ids', 'flags', 'error',
                    'accepted', 'repair', 'response'},
    'scope_pool': set(),
}
_DOC = {'key', 'pmid', 'pmcid', 'doi', 'title', 'abstract', 'year', 'journal', 'authors',
        'pub_types', 'rrf', 'rounds', 'passages'}


def _check_map(node):
    window = set(node['sources'])
    for paths in (node['edges'], node['registrations']):
        for ids in paths.values():
            _ids(ids, window)
    for f in node['findings']:
        require(f.keys() == {'text', 'result', 'context', 'bindings'}
                and type(f['text']) is str and f['text'].strip()
                and type(f['context']) is list, 'invalid map finding')
        _ids(f['result'], window)
        _ids(f['result'] + f['context'], window)
        for role, ids in f['bindings'].items():
            _ids(ids, node['edges'][role])


def _check_state(s):
    require(type(s) is State and vars(s).keys() == {f.name for f in fields(State)}
            and not s.plan and not s.rounds and not s.done, 'expected public pre-Writer State')
    require(all(type(x) is str and x.strip() for x in (s.qid, s.question))
            and type(s.events) is list and type(s.docs) is dict and type(s.spans) is dict,
            'invalid State')
    _ids(s.evidence, s.spans)
    _answer(s.answer, set(s.evidence))
    require(all(type(doc) is dict and doc.keys() <= _DOC for doc in s.docs.values()),
            'non-public document fields')
    required = set(s.evidence)
    for event in s.events:
        require(type(event) is dict and event.get('stage') in _EVENTS
                and event.keys() - {'stage'} <= _EVENTS[event['stage']], 'non-public or terminal event')
        stage = event['stage']
        require(_EVENTS[stage] - {'candidate_id'} <= event.keys(), 'incomplete provenance')
        if stage == 'scope_pool':
            continue
        if stage == 'study_check':
            _answer([event['candidate']], s.spans)
            ids = event['candidate']['spans']
            _ids(event['result_ids'], ids)
            response = event['response']
            require(ids[:len(event['result_ids'])] == event['result_ids']
                    and type(event['repair']) is bool and type(event['accepted']) is bool
                    and type(event['flags']) is list
                    and type(response) is dict and response.keys() <= {'supported'}
                    and all(type(v) is bool for v in response.values()), 'invalid study proof')
        else:
            ids = event['sources']
            _ids(ids, s.spans)
            if stage == 'study_map':
                _check_map(event)
        require(all(s.spans[i]['key'] == event['key'] for i in ids), 'mixed report')
        required.update(ids)
    keys = {s.spans[i]['key'] for i in required}
    for key in keys:
        require(s.docs[key]['key'] == key, 'wrong document')
        for line in Harness.spans_of(None, s.docs[key]):
            sid = line['id']
            if sid in required:
                require(s.spans[sid] == line, 'stale excerpt')
                required.remove(sid)
    require(not required, 'missing excerpt')


def _bound(rows, aliases):
    return [dict(text=r['text'], spans=[aliases[a] for a in r['source_ids']]) for r in rows]


class _AtLocal(Exception):
    """Interrupt admission before any verdict exists."""


def _local(sources, rows, question):
    def capture(tag, system, data, schema):
        require(tag == 'local', 'expected Local first')
        raise _AtLocal(p.wire(tag, system, data, schema), [c['index'] for c in data['cases']])

    try:
        p.admit(sources, rows, question, capture)
    except _AtLocal as stop:
        return stop.args
    raise ValueError('no control Local request to authenticate')


def _build(state, uses, first_draft, candidate, w1_sha256, w2_sha256, old_local_sha256,
           question_conditioned):
    require(question_conditioned is True, 'question-conditioned source required')
    _check_state(state)
    s = deepcopy(state)
    payload, aliases, excluded = full_writer.project(s)
    sources = payload['sources']
    options = dict(order='uses_first', revision='preserve_explicit', relation_completion=True,
                   relation_witnesses=False, outcome_map='off', carry_registration=False)
    schema = p.schema(payload, 'B')
    w1 = p.wire('write', full_writer.instruction(options), payload, schema)
    _match(w1_sha256, _sha(w1), 'W1')
    allowed = set(aliases.values())
    _answer(first_draft, allowed)
    _answer(candidate, allowed)
    require(type(uses) is list and len(uses) == len(first_draft) == len(candidate), 'position count')
    draft = dict(sentences=[dict(uses=u, text=r['text']) for u, r in zip(uses, first_draft)])
    _validate(draft, schema)
    first = full_writer.expand(payload, draft)
    require(_bound(first, aliases) == first_draft, 'W1 binding drift')
    require(relation_completion.offer(s, payload, aliases, uses, first) is None, 'relation offered')

    completion = comparison_completion.request(s.question, sources, first, explicit=True)
    _match(w2_sha256, _sha(p.wire('write', *completion)), 'W2')
    revision = {f'sentence{i}': r['text'] for i, r in enumerate(candidate, 1)}
    _validate(revision, completion[2])
    rows = comparison_completion.apply(first, revision)
    require(_bound(rows, aliases) == candidate, 'W2 binding drift')
    old, before = _local(sources, rows, s.question)
    _match(old_local_sha256, _sha(old), 'control Local')

    treated, delta = registration_carry.apply(s, payload, aliases, uses, rows)
    proposed = _bound(treated, aliases)
    _answer(proposed, allowed)
    expected = deepcopy(candidate)
    for change in delta:
        row = expected[change['position'] - 1]
        sid = change['added']
        require(row['spans'] == change['original'] and sid in s.evidence
                and all(s.spans[x]['key'] == s.spans[sid]['key'] for x in row['spans']),
                'invalid carry')
        row['spans'].append(sid)
    require(proposed == expected, 'unexpected change outside carry')
    raw, after = _local(sources, treated, s.question)
    positions = [d['position'] for d in delta]
    require(after == sorted(before + positions, reverse=True) and bool(delta) == (raw != old),
            'unexpected Local exposure')
    inputs = dict(state=_digest(vars(s)), uses=_digest(uses), first_draft=_digest(first_draft),
                  candidate=_digest(candidate))
    plan = dict(input_sha256=inputs, w1_sha256=w1_sha256, w2_sha256=w2_sha256,
                old_local_sha256=old_local_sha256, treatment_sha256=_sha(raw),
                aliases=aliases, excluded_positions=excluded, control_positions=before,
                treatment_positions=after, delta=delta, no_op=not delta)
    plan['closure_sha256'] = _digest(dict(plan=plan, options=options, question_conditioned=True,
                                          aliases=list(aliases.items()), proposed=proposed))
    return plan, s, sources, treated, proposed, raw


def prepare(state, uses, first_draft, candidate, *, w1_sha256, w2_sha256, old_local_sha256,
            question_conditioned):
    """Authenticate the control and seal the proposed intervention without any transport."""
    return _build(state, uses, first_draft, candidate, w1_sha256, w2_sha256, old_local_sha256,
                  question_conditioned)[0]


def _render(s):
    _answer(s.answer, set(s.evidence))
    require(not export.verbatim_issues(s), 'non-verbatim citation')
    row = export.render(s, 'measurement', 'fixed-prefix')
    require(not export.audit([row])['warnings'] and row['references']
            and [entry[f'sentence{i}']['text'] for i, entry in enumerate(row['sentences'], 1)]
            == [a['text'] for a in s.answer], 'invalid export')
    return row


def run(state, uses, first_draft, candidate, *, w1_sha256, w2_sha256, old_local_sha256,
        question_conditioned, treatment_sha256, closure_sha256, transport):
    """Replay one sealed prefix. Errors propagate. A valid veto follows native fallback."""
    plan, s, sources, rows, proposed, local = _build(
        state, uses, first_draft, candidate, w1_sha256, w2_sha256, old_local_sha256,
        question_conditioned)
    _match(treatment_sha256, plan['treatment_sha256'], 'treatment Local')
    _match(closure_sha256, plan['closure_sha256'], 'closure')
    sent = {}
    if plan['no_op']:
        return dict(plan, requests=sent, outcome='no_op')

    def ask(tag, system, data, schema):
        raw = p.wire(tag, system, data, schema)
        require((tag == 'local' and not sent and raw == local)
                or (tag == 'whole' and list(sent) == ['local']), 'unexpected request')
        sent[tag] = _sha(raw)
        reply = transport(tag, raw)
        _validate(reply, schema)
        if tag == 'local':
            indices = [r['index'] for r in reply['sentences']]
            require(sorted(indices) == sorted(plan['treatment_positions']), 'invalid Local coverage')
        else:
            reject = reply['reject']
            require(len(set(reject)) == len(reject)
                    and set(reject) <= {r['index'] for r in data['answer']}, 'invalid Whole indices')
        return reply

    checks = p.admit(sources, rows, s.question, ask)
    final = checks['final_indices']
    retained = [d['position'] for d in plan['delta'] if d['position'] in final]
    if final:
        answer = [proposed[i - 1] for i in final]
        evidence = list(dict.fromkeys(s.evidence + [x for r in answer for x in r['spans']]))
        s = replace(s, answer=answer, evidence=evidence)
    outcome = 'fallback' if not final else 'retained' if retained else 'veto'
    return dict(plan, requests=sent, outcome=outcome, fallback=not final, retained=retained,
                answer=s.answer, evidence=s.evidence, export=_render(s), **checks)
